"""Consistent online backup for the trial Compose stack. Does not stop MongoDB."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import tarfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT = "philoagents-prod"
STAMP = "%Y%m%dT%H%M%SZ"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_checksums(directory: Path) -> Path:
    lines = []
    for path in sorted(directory.rglob("*")):
        if path.is_file() and path.name != "SHA256SUMS":
            lines.append(f"{sha256_file(path)}  {path.relative_to(directory).as_posix()}")
    target = directory / "SHA256SUMS"
    target.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return target


def backup_sqlite(source: Path, destination: Path) -> int:
    if not source.is_file():
        raise FileNotFoundError(f"SQLite ledger missing: {source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    try:
        dst = sqlite3.connect(destination)
        try:
            src.backup(dst)
            rows = dst.execute("SELECT COUNT(*) FROM daily").fetchone()[0]
        finally:
            dst.close()
    finally:
        src.close()
    os.chmod(destination, 0o600)
    return int(rows)


def compose_exec(compose_dir: Path, *args: str, stdout=None) -> subprocess.CompletedProcess:
    command = [
        "docker",
        "compose",
        "-p",
        PROJECT,
        "--env-file",
        str(compose_dir / ".env"),
        "--project-directory",
        str(compose_dir),
        "-f",
        str(compose_dir / "compose.yaml"),
        "exec",
        "-T",
        "mongo",
        *args,
    ]
    return subprocess.run(command, check=True, stdout=stdout)


def dump_mongo(archive: Path, compose_dir: Path, runner=None) -> None:
    runner = runner or compose_exec
    archive.parent.mkdir(parents=True, exist_ok=True)
    with archive.open("wb") as handle:
        runner(
            compose_dir,
            "sh",
            "-ec",
            'mongodump --username game --password "$APP_DB_PASSWORD" '
            "--authenticationDatabase philoagents --db philoagents --gzip --archive",
            stdout=handle,
        )
    os.chmod(archive, 0o600)


def mongo_counts(compose_dir: Path, runner=None) -> dict:
    runner = runner or compose_exec
    result = runner(
        compose_dir,
        "sh",
        "-ec",
        'mongosh --quiet --username game --password "$APP_DB_PASSWORD" '
        "--authenticationDatabase philoagents philoagents --eval "
        '\'JSON.stringify(db.getCollectionNames().sort().map(n => [n, db.getCollection(n).countDocuments()]))\'',
        stdout=subprocess.PIPE,
    )
    payload = result.stdout.decode() if isinstance(result.stdout, (bytes, bytearray)) else result.stdout
    pairs = json.loads(payload or "[]")
    return {name: int(count) for name, count in pairs}


def pack_archive(source_dir: Path, archive: Path) -> Path:
    archive.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(source_dir, arcname=source_dir.name)
    os.chmod(archive, 0o600)
    sidecar = archive.with_suffix(archive.suffix + ".sha256")
    sidecar.write_text(f"{sha256_file(archive)}  {archive.name}\n", encoding="utf-8")
    os.chmod(sidecar, 0o600)
    return sidecar


def prune_backups(dest: Path, keep_count: int | None, keep_days: int | None, now=None) -> list[Path]:
    now = now or datetime.now(timezone.utc)
    archives = sorted(dest.glob("philoagents-backup-*.tar.gz"), reverse=True)
    removed = []
    for index, archive in enumerate(archives):
        stamp = archive.name.removeprefix("philoagents-backup-").removesuffix(".tar.gz")
        try:
            created = datetime.strptime(stamp, STAMP).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        too_many = keep_count is not None and index >= keep_count
        too_old = keep_days is not None and created < now - timedelta(days=keep_days)
        if too_many or too_old:
            archive.unlink(missing_ok=True)
            archive.with_suffix(archive.suffix + ".sha256").unlink(missing_ok=True)
            removed.append(archive)
    return removed


def run_offsite(archive: Path, offsite_dir: Path | None, hook: Path | None) -> None:
    if offsite_dir:
        offsite_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(offsite_dir, 0o700)
        shutil.copy2(archive, offsite_dir / archive.name)
        sidecar = archive.with_suffix(archive.suffix + ".sha256")
        if sidecar.exists():
            shutil.copy2(sidecar, offsite_dir / sidecar.name)
    if hook:
        subprocess.run([str(hook), str(archive)], check=True)


def create_backup(
    root: Path,
    dest: Path,
    *,
    keep_count: int | None = 14,
    keep_days: int | None = 14,
    offsite_dir: Path | None = None,
    hook: Path | None = None,
    mongo_dump=dump_mongo,
    mongo_count=mongo_counts,
    now=None,
) -> Path:
    now = now or datetime.now(timezone.utc)
    dest.mkdir(parents=True, exist_ok=True)
    os.chmod(dest, 0o700)
    stamp = now.strftime(STAMP)
    work = dest / f"philoagents-backup-{stamp}"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(mode=0o700)
    sqlite_rows = backup_sqlite(root / "ledger" / "daily.sqlite", work / "daily.sqlite")
    mongo_dump(work / "mongo.archive.gz", root)
    try:
        collections = mongo_count(root)
    except Exception:
        collections = {}
    manifest = {
        "created_at": now.isoformat(),
        "mongo": {"db": "philoagents", "archive": "mongo.archive.gz", "collections": collections},
        "sqlite": {"file": "daily.sqlite", "tables": {"daily": sqlite_rows}},
    }
    (work / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    write_checksums(work)
    archive = dest / f"{work.name}.tar.gz"
    pack_archive(work, archive)
    shutil.rmtree(work)
    prune_backups(dest, keep_count, keep_days, now=now)
    run_offsite(archive, offsite_dir, hook)
    return archive


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Online backup of MongoDB and the trial ledger")
    parser.add_argument("--root", type=Path, default=Path("/opt/philoagents"))
    parser.add_argument("--dest", type=Path, default=Path("/var/backups/philoagents"))
    parser.add_argument("--keep-count", type=int, default=14)
    parser.add_argument("--keep-days", type=int, default=14)
    parser.add_argument("--offsite-dir", type=Path)
    parser.add_argument("--offsite-hook", type=Path)
    args = parser.parse_args(argv)
    archive = create_backup(
        args.root,
        args.dest,
        keep_count=args.keep_count,
        keep_days=args.keep_days,
        offsite_dir=args.offsite_dir,
        hook=args.offsite_hook,
    )
    print(archive)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
