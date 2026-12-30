"""Isolated local Compose check with dummy credentials. No host ports or cloud calls."""

import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch
from uuid import uuid4

import release

HERE = Path(__file__).resolve().parent


def test_cutover(root, project, image, call, get):
    # Synthetic one-row index per speaker, no API credentials or real documents.
    call(
        "exec",
        "-T",
        "api",
        "python",
        "-c",
        """
from philoagents.domain.cast import PORTRAITS
from philoagents.infrastructure.mongo.database import get_database
db = get_database()
for speaker in PORTRAITS:
    db.portrait_english.insert_one(dict(_id=speaker, philosopher_id=speaker,
        language="en", model="BAAI/bge-m3", embedding=[0.1]*1024))
    db.portrait_english_active.insert_one(dict(_id=speaker, ids=[speaker], model="BAAI/bge-m3"))
""",
    )
    call("restart", "api")
    call("up", "-d", "--no-deps", "--no-build", "--wait", "api")
    release.healthy(get("health"))
    rid = "f" * 40 + "-1-1"
    old, slot, config, routes = release.render(
        (HERE / "compose.yaml").read_text(),
        (HERE / "Caddyfile").read_text(),
        (root / "Caddyfile").read_text(),
        rid,
        False,
    )
    config = isolate(config.replace("philoagents-api:" + rid, image))
    site = root / "site" / "releases" / rid
    site.mkdir(parents=True)
    for name in (
        "3d.html",
        "index.html",
        "style.css",
        "roundtable.css",
        "three3d.bundle.min.js",
        "main.bundle.min.js",
    ):
        (site / name).write_text("candidate")
    shutil.copyfile(root / "compose.yaml", root / "previous.yaml")
    previous_dir = Path.cwd()
    try:
        os.chdir(root)
        with (
            patch.object(release, "PROJECT", project),
            patch.object(release.time, "sleep"),
            patch.object(release, "get", lambda domain, path: get(path)),
        ):
            candidate = Path("candidate.yaml")
            candidate.write_text(config)
            # Inject an asset mismatch after routing to the new API.
            # Keep the expected revision correct so this tests the byte check.
            wrong_assets = root / "expected" / rid
            wrong_assets.mkdir(parents=True)
            (wrong_assets / "3d.html").write_text("stale")
            try:
                release.switch(candidate, old, slot, routes, wrong_assets, "local")
            except RuntimeError as exc:
                assert "Published bytes differ" in str(exc), str(exc)
            else:
                raise AssertionError("Expected rollback")
            assert get("3d.html") == b"scene-ok"
            print("PASS real Caddy rollback")
            release.switch(candidate, old, slot, routes, site, "local")
            assert get("3d.html") == b"candidate"
            print("PASS real Caddy cutover")
    finally:
        os.chdir(previous_dir)


def isolate(cfg):
    cfg = (
        cfg[: cfg.index("    ports:")]
        + cfg[cfg.index("    volumes:", cfg.index("    ports:")) :]
    )
    cfg = cfg.replace(
        "      - ./ledger:/ledger",
        "    tmpfs:\n      - /ledger:uid=10001,gid=10001,mode=0700",
    )
    return cfg.replace("  edge: {}", "  edge:\n    internal: true")


def smoke(image):
    with tempfile.TemporaryDirectory(dir=HERE) as temp:
        root = Path(temp)
        project = "philo-check-" + uuid4().hex[:10]
        cmd = ["docker", "compose", "-p", project, "--env-file", ".env"]

        def call(*args, capture=False):
            return subprocess.run(
                [*cmd, *args],
                cwd=root,
                check=True,
                stdout=subprocess.PIPE if capture else None,
            ).stdout

        cfg = (HERE / "compose.yaml").read_text()
        cfg = cfg.replace("philoagents-api:local", image).replace(
            'ANALYTICS_ENABLED: "false"', 'ANALYTICS_ENABLED: "true"'
        )
        cfg = isolate(cfg)
        (root / "compose.yaml").write_text(cfg)
        for name in ("Caddyfile", "init-mongo.js"):
            shutil.copyfile(HERE / name, root / name)
        (root / "site").mkdir()
        (root / "site/3d.html").write_text("scene-ok")
        (root / "site/index.html").write_text("game-ok")
        password = secrets.token_hex(16)
        (root / ".env").write_text(
            f"API_DOMAIN=:80\nGAME_ORIGIN=http://localhost\nMONGO_ROOT_PASSWORD={secrets.token_hex(16)}\nAPP_DB_PASSWORD={password}\n"
        )
        (root / "backend.env").write_text(
            (HERE / "backend.env.example")
            .read_text()
            .replace("DB_PASSWORD", password)
            .replace("SESSION_SECRET=", "SESSION_SECRET=" + secrets.token_hex(32))
            .replace("QWEN_API_KEY=", "QWEN_API_KEY=offline")
            .replace("SILICONFLOW_API_KEY=", "SILICONFLOW_API_KEY=offline")
        )
        (root / "backend.env").chmod(0o644)
        try:
            call("up", "-d", "--no-build", "--wait", "--wait-timeout", "135")

            def get(path):
                return call(
                    "exec",
                    "-T",
                    "caddy",
                    "wget",
                    "-qO-",
                    "http://127.0.0.1/" + path,
                    capture=True,
                )

            assert get("") == b"scene-ok"
            assert get("index.html") == b"game-ok"
            assert json.loads(get("health"))["provider"] == "siliconflow"
            call(
                "exec",
                "-T",
                "api",
                "python",
                "-c",
                """
import httpx, uuid, sqlite3
from philoagents.infrastructure.analytics import collection
from philoagents.infrastructure import roundtables
from philoagents.infrastructure.trial_budget import DB, day
with httpx.Client(base_url='http://caddy',trust_env=False,timeout=10) as c:
    payload=dict(event_id=str(uuid.uuid4()), visit=str(uuid.uuid4()),device='touch',name='enter')
    assert c.post('/events',json=payload).status_code==401
    assert c.post('/roundtable',json={}).status_code==401
    identity=c.post('/session',json={}).json()
    c.headers['Authorization']='Bearer '+identity['token']
    assert c.post('/roundtable',json={}).json()==dict(room=None,pending=False,offline=False)
    assert c.post('/roundtable',json=dict(action='next')).status_code==409
    assert any(i.get('expireAfterSeconds')==0 for i in roundtables.collection().list_indexes())
    assert c.post('/events',json={**payload,'message':'private'}).status_code==422
    for _ in range(2):
        assert c.post('/events',json=payload).status_code==204
    assert collection().count_documents({})==1
    assert identity['player_id'] not in repr(collection().find_one())
    assert any(i.get('expireAfterSeconds')==2592000 for i in collection().list_indexes())
    assert sqlite3.connect(DB).execute('select used from daily where day=?',(day(),)).fetchone()==(0,)
print('PASS Caddy + API + ledger + authenticated events + dedup + TTL')
""",
            )
            test_cutover(root, project, image, call, get)
        finally:
            call("down", "--remove-orphans", "--volumes", "--timeout", "5")


if __name__ == "__main__":
    smoke(sys.argv[1])
