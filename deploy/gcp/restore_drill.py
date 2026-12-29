"""Verify a backup archive and restore it into isolated temporary targets only."""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import subprocess
import tarfile
import tempfile
from pathlib import Path

from backup import PROJECT, sha256_file

PRODUCTION_DB = "philoagents"


class DrillError(RuntimeError):
    pass


def verify_sidecar(archive: Path) -> None:
    sidecar = archive.with_suffix(archive.suffix + ".sha256")
    if not sidecar.is_file():
        raise DrillError(f"missing checksum sidecar: {sidecar}")
    expected = sidecar.read_text(encoding="utf-8").split()[0]
    actual = sha256_file(archive)
    if actual != expected:
        raise DrillError("archive SHA256 mismatch")


def verify_inner_checksums(extracted: Path) -> dict:
    sums = extracted / "SHA256SUMS"
    if not sums.is_file():
        raise DrillError("SHA256SUMS missing from archive")
    for line in sums.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, name = line.split(None, 1)
        path = extracted / name
        if not path.is_file():
            raise DrillError(f"listed file missing: {name}")
        if sha256_file(path) != digest:
            raise DrillError(f"checksum mismatch: {name}")
    return json.loads((extracted / "manifest.json").read_text(encoding="utf-8"))


def extract_archive(archive: Path, work: Path) -> Path:
    with tarfile.open(archive, "r:gz") as tar:
        try:
            tar.extractall(work, filter="data")
        except TypeError:
            tar.extractall(work)
    children = [path for path in work.iterdir() if path.is_dir()]
    if len(children) != 1:
        raise DrillError("archive must contain one backup directory")
    return children[0]


def restore_sqlite(source: Path, destination: Path, production_ledger: Path | None) -> dict:
    if production_ledger and destination.resolve() == production_ledger.resolve():
        raise DrillError("refusing to overwrite the production SQLite ledger")
    destination.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    try:
        dst = sqlite3.connect(destination)
        try:
            src.backup(dst)
            tables = {
                row[0]
                for row in dst.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            if "daily" not in tables:
                raise DrillError("restored ledger is missing the daily table")
            count = dst.execute("SELECT COUNT(*) FROM daily").fetchone()[0]
            dst.execute("SELECT day, used FROM daily LIMIT 1").fetchall()
        finally:
            dst.close()
    finally:
        src.close()
    return {"tables": sorted(tables), "daily_rows": int(count)}


def _compose(compose_dir: Path, *args: str) -> list[str]:
    return [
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


def restore_mongo_stream(archive: Path, compose_dir: Path, drill_db: str) -> dict:
    if drill_db == PRODUCTION_DB or not drill_db.startswith("philoagents_drill_"):
        raise DrillError("refusing to restore into the production MongoDB database")
    command = _compose(
        compose_dir,
        "sh",
        "-ec",
        'mongorestore --username admin --password "$MONGO_INITDB_ROOT_PASSWORD" '
        "--authenticationDatabase admin --gzip --archive "
        f'--nsFrom="philoagents.*" --nsTo="{drill_db}.*" --drop',
    )
    with archive.open("rb") as handle:
        subprocess.run(command, check=True, stdin=handle, stdout=subprocess.DEVNULL)
    inspect = _compose(
        compose_dir,
        "sh",
        "-ec",
        'mongosh --quiet --username admin --password "$MONGO_INITDB_ROOT_PASSWORD" '
        "--authenticationDatabase admin --eval "
        f'\'JSON.stringify(db.getSiblingDB("{drill_db}").getCollectionNames().sort()'
        f'.map(n => [n, db.getSiblingDB("{drill_db}").getCollection(n).countDocuments()]))\'',
    )
    listed = subprocess.run(inspect, check=True, stdout=subprocess.PIPE)
    pairs = json.loads(listed.stdout.decode() or "[]")
    drop = _compose(
        compose_dir,
        "sh",
        "-ec",
        'mongosh --quiet --username admin --password "$MONGO_INITDB_ROOT_PASSWORD" '
        f'--authenticationDatabase admin --eval \'db.getSiblingDB("{drill_db}").dropDatabase()\'',
    )
    subprocess.run(drop, check=True, stdout=subprocess.DEVNULL)
    collections = {name: int(count) for name, count in pairs}
    if not collections:
        raise DrillError("drill database restored no collections")
    return collections


def run_drill(
    archive: Path,
    *,
    workdir: Path | None = None,
    production_ledger: Path | None = None,
    compose_dir: Path | None = None,
    mongo_restore=None,
    skip_mongo: bool = False,
) -> dict:
    verify_sidecar(archive)
    cleanup = None
    if workdir is None:
        cleanup = tempfile.TemporaryDirectory(prefix="philo-drill-")
        workdir = Path(cleanup.name)
    workdir.mkdir(parents=True, exist_ok=True)
    try:
        extracted = extract_archive(archive, workdir)
        manifest = verify_inner_checksums(extracted)
        sqlite_info = restore_sqlite(
            extracted / "daily.sqlite",
            workdir / "drill-ledger.sqlite",
            production_ledger,
        )
        expected_rows = manifest.get("sqlite", {}).get("tables", {}).get("daily")
        if expected_rows is not None and sqlite_info["daily_rows"] != expected_rows:
            raise DrillError("SQLite row count does not match the manifest")
        mongo_info: dict = {"skipped": True}
        if not skip_mongo:
            mongo_archive = extracted / "mongo.archive.gz"
            if not mongo_archive.is_file() or mongo_archive.stat().st_size == 0:
                raise DrillError("MongoDB archive missing or empty")
            drill_db = "philoagents_drill_" + hashlib.sha256(archive.name.encode()).hexdigest()[:12]
            if mongo_restore is not None:
                mongo_info = mongo_restore(mongo_archive, drill_db)
            elif compose_dir is not None:
                mongo_info = restore_mongo_stream(mongo_archive, compose_dir, drill_db)
            else:
                with mongo_archive.open("rb") as handle:
                    magic = handle.read(2)
                if magic != b"\x1f\x8b":
                    raise DrillError("MongoDB archive is not gzip")
                mongo_info = {"gzip": True, "bytes": mongo_archive.stat().st_size}
            expected = manifest.get("mongo", {}).get("collections") or {}
            if expected and isinstance(mongo_info, dict) and "chat_history" in expected:
                if mongo_info.get("chat_history") != expected["chat_history"]:
                    raise DrillError("MongoDB chat_history count does not match the manifest")
        return {"sqlite": sqlite_info, "mongo": mongo_info, "manifest": manifest}
    finally:
        if cleanup:
            cleanup.cleanup()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Restore drill that never touches production data")
    parser.add_argument("archive", type=Path)
    parser.add_argument("--workdir", type=Path)
    parser.add_argument(
        "--production-ledger",
        type=Path,
        default=Path("/opt/philoagents/ledger/daily.sqlite"),
    )
    parser.add_argument("--compose-dir", type=Path, default=Path("/opt/philoagents"))
    parser.add_argument("--skip-mongo", action="store_true")
    args = parser.parse_args(argv)
    result = run_drill(
        args.archive,
        workdir=args.workdir,
        production_ledger=args.production_ledger,
        compose_dir=None if args.skip_mongo else args.compose_dir,
        skip_mongo=args.skip_mongo,
    )
    print(json.dumps({"sqlite": result["sqlite"], "mongo": result["mongo"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
