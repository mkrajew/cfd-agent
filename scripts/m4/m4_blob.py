"""VM-side helper of the M4 blind route: blob transfer, status records and result packing.

Run by ``/opt/m4-runner/bin/m4_compute.sh`` with the host Python (``/opt/cfdagent-host/bin/python``,
which has the Azure SDK). Blob access uses the VM's managed identity and only the container
``m4-blind``; the account URL comes from ``CFDAGENT_STORAGE_ACCOUNT_URL``. Commands:

    m4_blob.py download <blob> <file>      download one blob of an attempt
    m4_blob.py upload <file> <blob>        upload (overwrite) one blob of an attempt
    m4_blob.py exists <blob>               exit 0 if the blob exists, 1 if not, 3 if unknown
    m4_blob.py set-status <file> KEY=VALUE...
                                           create or update a status.json record
    m4_blob.py sha256 <file>               print the SHA-256, or "null" for a missing file
    m4_blob.py pack <out_dir> <tarball> [--failed]
                                           pack <out_dir>/work as work/..., without processor*
                                           directories; with --failed, keep the latest time
                                           directory of each processor* directory

A blob name is always ``<task>/attempt-<n>/<file>`` with one of the four files of the route, so
this helper cannot read or write anything else. Exit status 0 on success, 1 on a failure (with a
one-line reason on stderr), 2 for a usage error.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tarfile
import time
from collections.abc import Sequence
from pathlib import Path

CONTAINER = "m4-blind"
ACCOUNT_URL_ENV = "CFDAGENT_STORAGE_ACCOUNT_URL"
BLOB_NAME = re.compile(
    r"[a-z0-9][a-z0-9-]{0,39}/attempt-[1-3]/(fixture\.tar\.gz|status\.json|report\.txt|result\.tar\.gz)"
)
STATUS_KEYS: tuple[str, ...] = (
    "state",
    "started_utc",
    "finished_utc",
    "exit_code",
    "wall_seconds",
    "packed_bytes",
    "fixture_sha256",
    "quantities_sha256",
)
STATES = ("started", "finished", "too_large")
INT_KEYS = frozenset({"exit_code", "wall_seconds", "packed_bytes"})
SHA_RE = re.compile(r"[0-9a-f]{64}")
UTC_RE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
PROCESSOR_RE = re.compile(r"processor\d+")
CHUNK = 1 << 20


class UsageError(Exception):
    """A bad argument (exit status 2)."""


def check_blob_name(name: str) -> str:
    if not BLOB_NAME.fullmatch(name):
        raise UsageError(f"not a blob name of the M4 route: {name!r}")
    return name


def utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_status_value(key: str, text: str) -> object:
    """Turn ``KEY=VALUE`` text into the JSON value of that record field."""
    if text == "null":
        return None
    if key == "state":
        if text not in STATES:
            raise UsageError(f"state must be one of {', '.join(STATES)}")
        return text
    if key in INT_KEYS:
        if not re.fullmatch(r"-?\d{1,12}", text):
            raise UsageError(f"{key} must be an integer")
        return int(text)
    if key.endswith("_utc"):
        value = utc_now() if text == "now" else text
        if not UTC_RE.fullmatch(value):
            raise UsageError(f"{key} must be YYYY-MM-DDTHH:MM:SSZ or 'now'")
        return value
    if not SHA_RE.fullmatch(text):
        raise UsageError(f"{key} must be a SHA-256 hex digest or null")
    return text


def set_status(path: Path, assignments: Sequence[str]) -> dict[str, object]:
    """Create or update the status record at ``path``; every key of the record is present."""
    record: dict[str, object] = dict.fromkeys(STATUS_KEYS)
    if path.is_file():
        old = json.loads(path.read_text(encoding="utf-8"))
        record.update({key: old.get(key) for key in STATUS_KEYS})
    for item in assignments:
        key, sep, value = item.partition("=")
        if not sep or key not in STATUS_KEYS:
            raise UsageError(f"expected KEY=VALUE with KEY one of {', '.join(STATUS_KEYS)}")
        record[key] = parse_status_value(key, value)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    return record


def _latest_time(processor_dir: Path) -> Path | None:
    times = []
    for child in processor_dir.iterdir():
        if child.is_dir() and not child.is_symlink():
            try:
                times.append((float(child.name), child))
            except ValueError:
                continue
    return max(times)[1] if times else None


def pack(out_dir: Path, tarball: Path, *, failed: bool) -> int:
    """Pack ``out_dir/work`` into ``tarball``; return its size in bytes."""
    root = out_dir / "work"
    if not root.is_dir():
        raise FileNotFoundError(f"{root} does not exist")
    members: list[Path] = []
    for current, dirs, files in os.walk(root):
        here = Path(current)
        kept = []
        for name in sorted(dirs):
            if PROCESSOR_RE.fullmatch(name):
                latest = _latest_time(here / name) if failed else None
                if latest is not None:
                    members.append(latest)
                continue
            kept.append(name)
        dirs[:] = kept
        members.extend(here / name for name in sorted(files))
    with tarfile.open(tarball, "w:gz") as archive:
        archive.add(root, arcname="work", recursive=False)
        for path in members:
            archive.add(path, arcname=str(Path("work") / path.relative_to(root)))
    return tarball.stat().st_size


def container_client():  # pragma: no cover - needs Azure
    from azure.identity import ManagedIdentityCredential
    from azure.storage.blob import ContainerClient

    url = os.environ.get(ACCOUNT_URL_ENV, "")
    if not url.startswith("https://"):
        raise UsageError(f"{ACCOUNT_URL_ENV} is not set to an https URL")
    return ContainerClient(url, CONTAINER, credential=ManagedIdentityCredential())


def download(blob: str, file: Path) -> None:  # pragma: no cover - needs Azure
    client = container_client().get_blob_client(check_blob_name(blob))
    tmp = file.with_name(file.name + ".part")
    with tmp.open("wb") as handle:
        client.download_blob(max_concurrency=4).readinto(handle)
    tmp.replace(file)


def upload(file: Path, blob: str) -> None:  # pragma: no cover - needs Azure
    client = container_client().get_blob_client(check_blob_name(blob))
    with file.open("rb") as handle:
        client.upload_blob(handle, overwrite=True, max_concurrency=4)


def exists(blob: str) -> bool:  # pragma: no cover - needs Azure
    return bool(container_client().get_blob_client(check_blob_name(blob)).exists())


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("download")
    p.add_argument("blob")
    p.add_argument("file", type=Path)
    p = commands.add_parser("upload")
    p.add_argument("file", type=Path)
    p.add_argument("blob")
    p = commands.add_parser("exists")
    p.add_argument("blob")
    p = commands.add_parser("set-status")
    p.add_argument("file", type=Path)
    p.add_argument("assignments", nargs="+", metavar="KEY=VALUE")
    p = commands.add_parser("sha256")
    p.add_argument("file", type=Path)
    p = commands.add_parser("pack")
    p.add_argument("out_dir", type=Path)
    p.add_argument("tarball", type=Path)
    p.add_argument("--failed", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "set-status":
            set_status(args.file, args.assignments)
        elif args.command == "sha256":
            print(sha256(args.file) or "null")
        elif args.command == "pack":
            print(pack(args.out_dir, args.tarball, failed=args.failed))
        elif args.command == "exists":
            try:
                return 0 if exists(args.blob) else 1
            except UsageError:
                raise
            except Exception as exc:  # noqa: BLE001 - "unknown" must differ from "missing"
                print(f"m4_blob: exists failed: {type(exc).__name__}: {exc}", file=sys.stderr)
                return 3
        elif args.command == "download":
            download(args.blob, args.file)
        else:
            upload(args.file, args.blob)
    except UsageError as exc:
        print(f"m4_blob: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - one line for the shell caller, no traceback
        print(f"m4_blob: {args.command} failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
