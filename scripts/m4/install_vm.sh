#!/bin/sh
# Install the M4 blind route on the VM (ADR-0011): the VM runner and /opt/m4-runner/bin/.
#
# Usage, as root on the VM (through `az vm run-command invoke --scripts @<file>`, which may run the
# body with dash: POSIX sh only):
#
#   install_vm.sh <commit>          or      M4_COMMIT=<commit> install_vm.sh
#
# 1. Fetches the VM checkout (/opt/cfdagent-src is at v0.3.0, the runner commit is newer) and
#    resolves <commit>.
# 2. Refuses a commit whose src/ differs from the frozen release 0c6b2e8: the route computes with
#    the frozen pipeline code only.
# 3. Exports scripts/calibration_steps.py and src/ of that commit to /opt/m4-runner/<commit>/ (the
#    VM runner; no scoring code, no benchmark data). The blind session never reads the VM.
# 4. Installs m4_compute.sh and m4_blob.py of that commit to /opt/m4-runner/bin/ and writes
#    /opt/m4-runner/bin/m4.conf (RUNNER_DIR, IMAGE). Everything is root-owned and read-only to others.
# 5. Creates /var/lib/m4 (attempt work areas), pulls the frozen image if it is missing and checks
#    that the host Python has the Azure SDK.
# Prints "M4_INSTALLED runner=<dir> image=<image>" on success.
set -eu

COMMIT="${1:-${M4_COMMIT:-}}"
SRC_DIR="${M4_SRC_DIR:-/opt/cfdagent-src}"
M4_HOME="${M4_HOME:-/opt/m4-runner}"
DATA="${M4_DATA:-/var/lib/m4}"
PY="${M4_PYTHON:-/opt/cfdagent-host/bin/python}"
FROZEN=0c6b2e8
IMAGE="ghcr.io/mkrajew/cfd-agent:sha-0c6b2e8"

fail() {
    echo "M4_INSTALL_FAILED $*"
    exit 1
}

case "${COMMIT}" in
    '' | *[!0-9a-f]*)
        echo "usage: install_vm.sh <commit (7 to 40 hex characters)>"
        exit 2
        ;;
esac
if [ "${#COMMIT}" -lt 7 ] || [ "${#COMMIT}" -gt 40 ]; then
    echo "usage: install_vm.sh <commit (7 to 40 hex characters)>"
    exit 2
fi
[ "$(id -u)" -eq 0 ] || fail "run as root"
[ -d "${SRC_DIR}/.git" ] || fail "no checkout at ${SRC_DIR}"

git -C "${SRC_DIR}" fetch --quiet origin || fail "git fetch failed"
full="$(git -C "${SRC_DIR}" rev-parse --verify --quiet "${COMMIT}^{commit}")" ||
    fail "unknown commit ${COMMIT}"
git -C "${SRC_DIR}" diff --quiet "${FROZEN}" "${full}" -- src ||
    fail "src/ of ${full} differs from the frozen release ${FROZEN}"

umask 022
mkdir -p "${M4_HOME}/bin"
runner="${M4_HOME}/${full}"
tmp="$(mktemp -d "${M4_HOME}/.install.XXXXXX")"
git -C "${SRC_DIR}" archive "${full}" scripts/calibration_steps.py src | tar -x -C "${tmp}" ||
    fail "git archive failed"
rm -rf "${runner}"
mv "${tmp}" "${runner}"
chmod 0755 "${runner}"

for name in m4_compute.sh m4_blob.py; do
    git -C "${SRC_DIR}" show "${full}:scripts/m4/${name}" >"${M4_HOME}/bin/.${name}.new" ||
        fail "scripts/m4/${name} missing at ${full}"
    mv -f "${M4_HOME}/bin/.${name}.new" "${M4_HOME}/bin/${name}"
done
chmod 0755 "${M4_HOME}/bin/m4_compute.sh"
chmod 0644 "${M4_HOME}/bin/m4_blob.py"
printf 'RUNNER_DIR=%s\nIMAGE=%s\n' "${runner}" "${IMAGE}" >"${M4_HOME}/bin/m4.conf"
chmod 0644 "${M4_HOME}/bin/m4.conf"
chown -R root:root "${M4_HOME}"
chmod 0755 "${M4_HOME}" "${M4_HOME}/bin"

mkdir -p "${DATA}"
chmod 0755 "${DATA}"

if ! docker image inspect "${IMAGE}" >/dev/null 2>&1; then
    docker pull --quiet "${IMAGE}" >/dev/null || fail "cannot pull ${IMAGE}"
fi
"${PY}" -c "import azure.identity, azure.storage.blob" ||
    fail "the host Python at ${PY} lacks the Azure SDK"

echo "M4_INSTALLED runner=${runner} image=${IMAGE}"
