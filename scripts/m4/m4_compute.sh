#!/bin/sh
# M4 blind route, VM side: start one computation of a fixture, and watch it to the end.
#
# Installed by install_vm.sh as /opt/m4-runner/bin/m4_compute.sh and called as root through
# `az vm run-command invoke` (RunShellScript, which may run the body with dash: POSIX sh only).
#
#   m4_compute.sh <task> <attempt 1-3> <n-procs 1-4>
#       Downloads <task>/attempt-<n>/fixture.tar.gz from the blob container m4-blind, checks it,
#       creates a container of the frozen image (no network, runner and fixture read-only), records
#       status.json (state "started") in the blob container, starts the container and a detached
#       watcher, and prints "M4_STARTED fixture_sha256=<hex>". The attempt counts from the moment
#       status.json is uploaded. When nothing was started it prints "M4_REFUSED <reason>" or
#       "M4_FAILED <reason>" and exits 1 (2 for bad arguments).
#   m4_compute.sh --watch <task> <attempt>
#       Run by the watcher unit: waits for the container (hard cap $M4_CONTAINER_CAP seconds),
#       saves its output as report.txt, packs the kept work directory (result.tar.gz, without
#       processor* directories; for a failed run with the latest time of each), uploads
#       result.tar.gz, report.txt and then status.json ("finished", or "too_large" above 2 GiB
#       packed, when the output stays on the VM until the next computation).
#
# While a computation runs, the active-run marker of the daily shutdown is held, so the daily
# timer defers; the idle shutdown sees the running container of the project image.
# Test hooks (environment): M4_HOME, M4_DATA, M4_STATE_DIR, M4_ENV_FILE, M4_PYTHON,
# M4_CONTAINER_CAP, M4_MAX_PACKED, M4_RETRY_SLEEP.
set -eu

M4_HOME="${M4_HOME:-/opt/m4-runner}"
DATA="${M4_DATA:-/var/lib/m4}"
STATE_DIR="${M4_STATE_DIR:-/var/lib/cfdagent}"
ENV_FILE="${M4_ENV_FILE:-/etc/cfdagent/env}"
PY="${M4_PYTHON:-/opt/cfdagent-host/bin/python}"
CAP_SECONDS="${M4_CONTAINER_CAP:-6000}"
MAX_PACKED="${M4_MAX_PACKED:-2147483648}"
RETRY_SLEEP="${M4_RETRY_SLEEP:-10}"
BLOB="${M4_HOME}/bin/m4_blob.py"
CONF="${M4_HOME}/bin/m4.conf"
NAME=m4-compute
MARKER="${STATE_DIR}/active-run"

usage() {
    echo "M4_FAILED usage: m4_compute.sh <task> <attempt 1-3> <n-procs 1-4> | --watch <task> <attempt>"
    exit 2
}
refuse() {
    echo "M4_REFUSED $*"
    exit 1
}
fail() {
    echo "M4_FAILED $*"
    exit 1
}

check_task() {
    case "$1" in
        '' | -* | *[!a-z0-9-]*) usage ;;
    esac
    [ "${#1}" -le 40 ] || usage
}
check_attempt() {
    case "$1" in
        1 | 2 | 3) ;;
        *) usage ;;
    esac
}

blob() { "${PY}" "${BLOB}" "$@"; }

upload_retry() {
    tries=0
    while [ "${tries}" -lt 3 ]; do
        if blob upload "$1" "$2"; then
            return 0
        fi
        tries=$((tries + 1))
        sleep "${RETRY_SLEEP}"
    done
    return 1
}

load_config() {
    [ -f "${CONF}" ] || fail "the M4 runner is not installed (${CONF} missing)"
    RUNNER_DIR=
    IMAGE=
    # shellcheck disable=SC1090  # written by install_vm.sh, root-owned
    . "${CONF}"
    [ -n "${RUNNER_DIR}" ] && [ -d "${RUNNER_DIR}" ] || fail "runner directory missing"
    [ -n "${IMAGE}" ] || fail "no image in ${CONF}"
    url="$(sed -n 's/^CFDAGENT_STORAGE_ACCOUNT_URL=//p' "${ENV_FILE}" 2>/dev/null | head -n 1)"
    [ -n "${url}" ] || fail "no storage account URL in ${ENV_FILE}"
    CFDAGENT_STORAGE_ACCOUNT_URL="${url}"
    export CFDAGENT_STORAGE_ACCOUNT_URL
}

start() {
    task=$1
    attempt=$2
    nprocs=$3
    prefix="${task}/attempt-${attempt}"
    dir="${DATA}/${prefix}"
    load_config

    running="$(docker inspect -f '{{.State.Running}}' "${NAME}" 2>/dev/null || true)"
    if [ "${running}" = "true" ]; then
        refuse "another computation is running"
    fi
    # A watcher still packing or uploading, or a pipeline run, holds the active-run marker.
    if [ -e "${MARKER}" ]; then
        age=$(($(date +%s) - $(stat -c %Y "${MARKER}")))
        if [ "${age}" -lt 7200 ]; then
            refuse "another computation is running (its result is still being uploaded)"
        fi
    fi
    if [ -n "${running}" ]; then
        docker rm -f "${NAME}" >/dev/null 2>&1 || true
    fi
    [ ! -e "${dir}/status.json" ] || refuse "attempt ${attempt} of ${task} already started"
    set +e
    blob exists "${prefix}/status.json"
    rc=$?
    set -e
    [ "${rc}" -ne 0 ] || refuse "attempt ${attempt} of ${task} already started (status.json exists)"
    [ "${rc}" -eq 1 ] || fail "cannot read the blob container (m4_blob exists returned ${rc})"

    # Free the disk: outputs kept from earlier computations go now.
    rm -rf "${DATA}"/*/attempt-*/out "${DATA}"/*/attempt-*/in
    mkdir -p "${dir}/in" "${dir}/out"
    rm -f "${dir}/fixture.tar.gz" "${dir}/result.tar.gz" "${dir}/report.txt"

    blob download "${prefix}/fixture.tar.gz" "${dir}/fixture.tar.gz" || fail "fixture download failed"
    tar -tzf "${dir}/fixture.tar.gz" >"${dir}/members" 2>/dev/null || fail "fixture.tar.gz is not a gzip tar"
    if grep -Ev '^fixture(/|$)' "${dir}/members" | grep -q . ||
        grep -Eq '(^|/)\.\.(/|$)' "${dir}/members"; then
        fail "fixture.tar.gz holds paths outside fixture/"
    fi
    tar -xzf "${dir}/fixture.tar.gz" -C "${dir}/in" --no-same-owner --no-same-permissions ||
        fail "fixture.tar.gz cannot be unpacked"
    if [ -n "$(find "${dir}/in" ! -type f ! -type d)" ]; then
        fail "fixture.tar.gz holds links or special files"
    fi
    [ -f "${dir}/in/fixture/fixture.json" ] || fail "fixture.tar.gz has no fixture/fixture.json"
    chmod -R a+rX "${dir}/in"
    chown 1000:1000 "${dir}/out"
    sha="$(blob sha256 "${dir}/fixture.tar.gz")"

    docker create --name "${NAME}" --network none --cap-drop ALL \
        --security-opt no-new-privileges --pids-limit 4096 --memory 14g --memory-swap 14g \
        --shm-size 1g --cpus 4 --init --pull never --ulimit core=0 --user 1000:1000 \
        -e PYTHONDONTWRITEBYTECODE=1 \
        -v "${RUNNER_DIR}:/work:ro" -v "${dir}/in/fixture:/fixture:ro" -v "${dir}/out:/out" \
        -w /out "${IMAGE}" \
        python /work/scripts/calibration_steps.py /fixture --keep /out/work --gate \
        --n-procs "${nprocs}" >/dev/null || fail "docker create failed"

    # From here the attempt counts: status.json first, then the container.
    blob set-status "${dir}/status.json" state=started started_utc=now "fixture_sha256=${sha}"
    date +%s >"${dir}/started_epoch"
    if ! blob upload "${dir}/status.json" "${prefix}/status.json"; then
        docker rm -f "${NAME}" >/dev/null 2>&1 || true
        rm -f "${dir}/status.json"
        fail "status.json upload failed; nothing was started and the attempt is not used"
    fi
    mkdir -p "${STATE_DIR}"
    touch "${MARKER}"
    if ! docker start "${NAME}" >/dev/null; then
        blob set-status "${dir}/status.json" state=finished finished_utc=now exit_code=125 \
            wall_seconds=0
        upload_retry "${dir}/status.json" "${prefix}/status.json" || true
        rm -f "${MARKER}"
        fail "docker start failed after status.json was recorded; the attempt counts"
    fi
    self="${M4_HOME}/bin/m4_compute.sh"
    if command -v systemd-run >/dev/null 2>&1; then
        if ! systemd-run --quiet --collect --unit "m4-watch-${task}-${attempt}" \
            /bin/sh "${self}" --watch "${task}" "${attempt}"; then
            # Without a watcher no result would ever come back: stop and record the computation.
            docker rm -f "${NAME}" >/dev/null 2>&1 || true
            blob set-status "${dir}/status.json" state=finished finished_utc=now exit_code=125 \
                wall_seconds=0
            upload_retry "${dir}/status.json" "${prefix}/status.json" || true
            rm -f "${MARKER}"
            fail "the watcher could not start; the container was stopped and the attempt counts"
        fi
    else
        nohup /bin/sh "${self}" --watch "${task}" "${attempt}" </dev/null >/dev/null 2>&1 &
    fi
    echo "M4_STARTED fixture_sha256=${sha}"
}

watch() {
    task=$1
    attempt=$2
    prefix="${task}/attempt-${attempt}"
    dir="${DATA}/${prefix}"
    load_config
    exec >>"${dir}/watcher.log" 2>&1
    echo "watcher start $(date -u +%Y-%m-%dT%H:%M:%SZ)"

    killed=0
    if ! code="$(timeout "${CAP_SECONDS}" docker wait "${NAME}")"; then
        killed=1
        docker kill "${NAME}" >/dev/null 2>&1 || true
        code="$(docker wait "${NAME}" 2>/dev/null || echo 137)"
    fi
    case "${code}" in
        '' | *[!0-9]*) code=137 ;;
    esac
    docker logs "${NAME}" >"${dir}/report.txt" 2>&1 || true
    if [ "${killed}" -eq 1 ]; then
        echo "m4: the container was killed after ${CAP_SECONDS} s" >>"${dir}/report.txt"
    fi
    docker rm "${NAME}" >/dev/null 2>&1 || true
    wall=$(($(date +%s) - $(cat "${dir}/started_epoch")))
    qsha="$(blob sha256 "${dir}/out/work/quantities.json")"

    mkdir -p "${dir}/out/work"
    failed_flag=
    [ "${code}" -eq 0 ] || failed_flag=--failed
    # shellcheck disable=SC2086  # an empty flag must vanish
    if ! packed="$(blob pack "${dir}/out" "${dir}/result.tar.gz" ${failed_flag})"; then
        packed=null
    fi
    state=finished
    uploaded=1
    if [ "${packed}" = null ]; then
        echo "packing failed; no result.tar.gz"
    elif [ "${packed}" -gt "${MAX_PACKED}" ]; then
        state=too_large
        rm -f "${dir}/result.tar.gz"
    elif ! upload_retry "${dir}/result.tar.gz" "${prefix}/result.tar.gz"; then
        uploaded=0
    fi
    upload_retry "${dir}/report.txt" "${prefix}/report.txt" || uploaded=0
    blob set-status "${dir}/status.json" "state=${state}" finished_utc=now "exit_code=${code}" \
        "wall_seconds=${wall}" "packed_bytes=${packed}" "quantities_sha256=${qsha}"
    if [ "${uploaded}" -eq 0 ]; then
        # status.json stays "started" in the blob container: the helper reports a stale start.
        rm -f "${MARKER}"
        echo "upload failed; the result stays in ${dir}"
        exit 1
    fi
    # The active-run marker (daily-shutdown deferral, one computation at a time) is held until
    # the final record is uploaded.
    if ! upload_retry "${dir}/status.json" "${prefix}/status.json"; then
        rm -f "${MARKER}"
        exit 1
    fi
    rm -f "${MARKER}"
    if [ "${state}" = finished ]; then
        rm -rf "${dir}/out" "${dir}/in" "${dir}/result.tar.gz"
    fi
    echo "watcher end ${state} exit_code=${code}"
}

if [ "${1:-}" = "--watch" ]; then
    [ "$#" -eq 3 ] || usage
    check_task "$2"
    check_attempt "$3"
    watch "$2" "$3"
else
    [ "$#" -eq 3 ] || usage
    check_task "$1"
    check_attempt "$2"
    case "$3" in
        1 | 2 | 3 | 4) ;;
        *) usage ;;
    esac
    start "$1" "$2" "$3"
fi
