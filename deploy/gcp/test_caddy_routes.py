"""Ensure the production reverse proxy covers every browser-facing API route."""

from pathlib import Path
from unittest import TestCase
import re

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
UI = ROOT / "philoagents-ui" / "src"
API = ROOT / "philoagents-api" / "src" / "philoagents" / "infrastructure" / "api.py"

# Concrete paths the 3D/2D clients call. Wildcards in Caddy must cover these.
FRONTEND_PATHS = (
    "/health",
    "/events",
    "/session",
    "/companions/plato",
    "/socrates/opening",
    "/portraits/plato/opening",
    "/chat",
    "/ws/chat",
    "/chat-history/socrates",
    "/chat-history/socrates/receipt",
    "/reset-memory",
    "/recovery/status",
    "/recovery/issue",
    "/recovery/restore",
    "/recovery/revoke",
)


def caddy_api_patterns(text: str) -> list[str]:
    match = re.search(r"@api path ([^\n]+)", text)
    if not match:
        raise AssertionError("Caddyfile is missing the @api path whitelist")
    return match.group(1).split()


def path_covered(path: str, patterns: list[str]) -> bool:
    for pattern in patterns:
        regex = "^" + re.escape(pattern).replace(r"\*", ".*") + "$"
        if re.match(regex, path):
            return True
    return False


def fastapi_routes(text: str) -> list[str]:
    routes = []
    for _method, raw in re.findall(
        r'@app\.(get|post|websocket)\("([^"]+)"',
        text,
    ):
        routes.append(re.sub(r"\{[^}]+\}", "sample", raw))
    return routes


def frontend_literals() -> set[str]:
    found = set()
    for file in UI.rglob("*.js"):
        if file.name.endswith(".test.js"):
            continue
        text = file.read_text()
        found.update(re.findall(r"""['"`](/(?:health|events|companions|session|socrates|portraits|chat|ws/chat|chat-history|reset-memory|recovery)[^'"`]*)['"`]""", text))
        for needle, concrete in (
            ("/companions/", "/companions/plato"),
            ("/chat-history/", "/chat-history/socrates"),
            ("/portraits/", "/portraits/plato/opening"),
            ("/ws/chat", "/ws/chat"),
            ("/session", "/session"),
            ("/events", "/events"),
            ("/reset-memory", "/reset-memory"),
            ("/socrates/opening", "/socrates/opening"),
            ("/recovery/status", "/recovery/status"),
            ("/recovery/issue", "/recovery/issue"),
            ("/recovery/restore", "/recovery/restore"),
            ("/recovery/revoke", "/recovery/revoke"),
        ):
            if needle in text:
                found.add(concrete)
        if re.search(r"""['"`]/chat['"`]""", text):
            found.add("/chat")
    return found


class CaddyApiRoutes(TestCase):
    def setUp(self):
        self.patterns = caddy_api_patterns((HERE / "Caddyfile").read_text())

    def test_recovery_prefix_is_proxied(self):
        self.assertIn("/recovery/*", self.patterns)
        for path in (
            "/recovery/status",
            "/recovery/issue",
            "/recovery/restore",
            "/recovery/revoke",
        ):
            self.assertTrue(path_covered(path, self.patterns), path)

    def test_frontend_api_routes_are_proxied(self):
        missing = [path for path in FRONTEND_PATHS if not path_covered(path, self.patterns)]
        self.assertEqual(missing, [])
        scanned = frontend_literals()
        uncovered = sorted(
            path.split("?")[0]
            for path in scanned
            if path.startswith("/") and not path_covered(self._concrete(path), self.patterns)
        )
        self.assertEqual(uncovered, [])

    def test_fastapi_game_routes_are_proxied(self):
        missing = [
            path
            for path in fastapi_routes(API.read_text())
            if not path_covered(path, self.patterns)
        ]
        self.assertEqual(missing, [])

    def _concrete(self, path: str) -> str:
        path = path.split("?")[0]
        if path.endswith("/"):
            if path == "/companions/":
                return "/companions/plato"
            if path == "/chat-history/":
                return "/chat-history/socrates"
            if path == "/portraits/":
                return "/portraits/plato/opening"
        if "${" in path or "{" in path:
            path = re.sub(r"\$\{[^}]+\}", "sample", path)
            path = re.sub(r"\{[^}]+\}", "sample", path)
        return path
