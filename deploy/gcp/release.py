"""Host-side transaction for an existing, initialized, same-origin Compose stack."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import time

ROOT = Path("/opt/philoagents")
SLOTS = {"metered": "blue", "api": "blue", "blue": "green", "green": "blue"}
PROJECT = "philoagents-prod"


def run(*args, capture=False):
    return subprocess.run(
        args, check=True, stdout=subprocess.PIPE if capture else None
    ).stdout


def compose(file, *args, capture=False):
    return run(
        "docker",
        "compose",
        "-p",
        PROJECT,
        "--env-file",
        ".env",
        "--project-directory",
        ".",
        "-f",
        str(file),
        *args,
        capture=capture,
    )


def render(template, routes, old_routes, release, analytics):
    match = re.findall(r"reverse_proxy (\w+):8000\b", old_routes)
    if len(match) != 1 or match[0] not in SLOTS:
        raise RuntimeError("Unexpected active upstream")
    old = match[0]
    slot = SLOTS[old]
    if not re.fullmatch(r"[0-9a-f]{40}-[0-9]+-[0-9]+", release):
        raise ValueError("Invalid release ID")
    template = template.replace("  api:\n", f"  {slot}:\n")
    template = template.replace("philoagents-api:local", "philoagents-api:" + release)
    template = template.replace('GAME_REVISION: "local"', f'GAME_REVISION: "{release[:40]}"')
    template = re.sub(
        r"    build:\n      context: .*\n      dockerfile: Dockerfile.prod\n",
        "",
        template,
    )
    if analytics:
        template = template.replace(
            'ANALYTICS_ENABLED: "false"', 'ANALYTICS_ENABLED: "true"'
        )
    routes = routes.replace("root * /srv\n", f"root * /srv/releases/{release}\n")
    routes = routes.replace("reverse_proxy api:8000", f"reverse_proxy {slot}:8000")
    if (
        not all(
            x in template
            for x in (
                f"  {slot}:\n",
                f"image: philoagents-api:{release}\n",
                f'GAME_REVISION: "{release[:40]}"',
                "./ledger:/ledger",
                "./backend.env:/app/.env:ro",
                "/ledger/daily.sqlite",
                'TRIAL_BUDGET_REQUIRED: "true"',
                f'ANALYTICS_ENABLED: "{str(analytics).lower()}"',
            )
        )
        or f"/srv/releases/{release}\n" not in routes
        or f"reverse_proxy {slot}:8000" not in routes
    ):
        raise RuntimeError("Incompatible release templates")
    return old, slot, template, routes


def reload_caddy(routes):
    # Keep the inode of the file already bind-mounted in Caddy.
    Path("Caddyfile").write_text(routes)
    compose(
        "compose.yaml",
        "exec",
        "-T",
        "caddy",
        "caddy",
        "reload",
        "--config",
        "/etc/caddy/Caddyfile",
        "--adapter",
        "caddyfile",
    )


def get(domain, path):
    return run(
        "curl",
        "--fail",
        "--silent",
        "--show-error",
        "--max-time",
        "15",
        "--noproxy",
        "*",
        "--resolve",
        f"{domain}:443:127.0.0.1",
        f"https://{domain}/{path}",
        capture=True,
    )


def healthy(data):
    status = json.loads(data)
    expected = {
        "status": "ok",
        "provider": "siliconflow",
        "speakers": 12,
        "retrieval": "ready",
    }
    if not expected.items() <= status.items():
        raise RuntimeError("API or English index not ready")


def check_live(domain, site):
    data = get(domain, "health")
    healthy(data)
    if json.loads(data).get("revision") != site.name.split("-")[0]:
        raise RuntimeError("Published backend revision differs")
    for name in (
        "3d.html",
        "index.html",
        "style.css",
        "roundtable.css",
        "three3d.bundle.min.js",
        "main.bundle.min.js",
    ):
        if (site / name).read_bytes() != get(domain, name):
            raise RuntimeError(f"Published bytes differ for {name}")


def switch(candidate, old, slot, routes, site, domain):
    previous = Path("Caddyfile").read_text()
    current = Path("compose.yaml")
    old_config = current.read_bytes()
    switched = False
    try:
        compose(
            candidate,
            "up",
            "-d",
            "--no-deps",
            "--no-build",
            "--wait",
            "--wait-timeout",
            "120",
            slot,
        )
        healthy(
            compose(
                current,
                "exec",
                "-T",
                "caddy",
                "wget",
                "-qO-",
                f"http://{slot}:8000/health",
                capture=True,
            )
        )
        switched = True
        reload_caddy(routes)
        check_live(domain, site)
        os.replace(candidate, current)
    except BaseException:
        if switched:
            reload_caddy(previous)
            healthy(get(domain, "health"))
        compose(candidate, "rm", "-f", "-s", slot)
        raise
    # Successful switch. Keep the previous config and image for manual recovery.
    print("Smoke tests passed. Draining old connections.", flush=True)
    time.sleep(125)
    old_file = Path("previous.yaml")
    if old_file.read_bytes() != old_config:
        raise RuntimeError("Previous definition changed; old server left running")
    compose(old_file, "stop", old)


def install(package, release, domain, analytics):
    if not re.fullmatch(r"[a-zA-Z0-9.-]+", domain):
        raise ValueError("Invalid domain")
    os.chdir(ROOT)
    if (
        not Path("ledger/daily.sqlite").is_file()
        or not Path("ledger/daily.sqlite").stat().st_size
    ):
        raise RuntimeError("Missing existing budget ledger")
    env = Path("backend.env").stat()
    if env.st_uid != 10001 or env.st_mode & 0o077:
        raise RuntimeError("Check backend.env ownership and permissions")
    healthy(get(domain, "health"))
    previous = Path("Caddyfile").read_text()
    old, slot, config, routes = render(
        (package / "compose.yaml").read_text(),
        (package / "Caddyfile").read_text(),
        previous,
        release,
        analytics,
    )
    candidate = Path("candidate.yaml")
    candidate.write_text(config)
    compose(candidate, "config", "--quiet")
    if shutil.disk_usage(".").free < 2 * 1024**3:
        raise RuntimeError("Under 2 GiB free, clean old releases before deployment")
    site = Path("site/releases") / release
    site.mkdir(mode=0o755, parents=True)
    with tarfile.open(package / "site.tar.gz") as archive:
        for item in archive.getmembers():
            if not (item.isfile() or item.isdir()):
                raise ValueError("Expected only static files")
        archive.extractall(site, filter="data")
    if not (site / "3d.html").is_file() or not (site / "index.html").is_file():
        raise RuntimeError("Both entry points required")
    run("docker", "load", "-i", str(package / "api.tar.gz"))
    run(
        "docker",
        "image",
        "inspect",
        "--format",
        "{{.Id}}",
        "philoagents-api:" + release,
    )
    shutil.copyfile("compose.yaml", "previous.yaml")
    shutil.copyfile("Caddyfile", "previous.Caddyfile")
    switch(candidate, old, slot, routes, site, domain)


if __name__ == "__main__":
    import fcntl

    parser = argparse.ArgumentParser()
    parser.add_argument("release")
    parser.add_argument("domain")
    parser.add_argument("--analytics", action="store_true")
    args = parser.parse_args()
    package = Path(__file__).resolve().parent
    with (ROOT / ".deploy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        install(package, args.release, args.domain, args.analytics)
