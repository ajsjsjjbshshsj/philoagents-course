"""Offline tests for the production transaction. Never open an SSH connection."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
import os

import release

HERE = Path(__file__).resolve().parent
RID = "f" * 40 + "-123-1"


class Rollout(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)
        self.old = "reverse_proxy metered:8000"
        Path("Caddyfile").write_text(self.old)
        Path("compose.yaml").write_text("live")
        Path("previous.yaml").write_text("live")
        Path("candidate.yaml").write_text("next")
        self.calls = []
        self.health = b'{"status":"ok","retrieval":"ready","speakers":12,"provider":"siliconflow"}'

    def fake_compose(self, file, *args, **kwargs):
        self.calls.append(args)
        return self.health

    def switch(self, check):
        with (
            mock.patch.object(release, "compose", self.fake_compose),
            mock.patch.object(release, "get", return_value=self.health),
            mock.patch.object(release, "check_live", side_effect=check),
            mock.patch.object(release.time, "sleep"),
        ):
            release.switch(
                Path("candidate.yaml"),
                "metered",
                "blue",
                "reverse_proxy blue:8000",
                Path("."),
                "game.invalid",
            )

    def test_templates(self):
        cfg = (HERE / "compose.yaml").read_text()
        route = (HERE / "Caddyfile").read_text()
        for old, slot in (
            ("api", "blue"),
            ("metered", "blue"),
            ("blue", "green"),
            ("green", "blue"),
        ):
            for enabled in (False, True):
                a, b, y, c = release.render(
                    cfg, route, f"reverse_proxy {old}:8000", RID, enabled
                )
                self.assertEqual((old, slot), (a, b))
                self.assertIn(f"reverse_proxy {slot}:8000", c)
                self.assertIn(f"      {slot}:\n", y)
                self.assertNotIn("build:", y)
                self.assertIn(f'GAME_REVISION: "{RID[:40]}"', y)
                self.assertIn("/events", c)
        with self.assertRaises(RuntimeError):
            release.render(cfg, route, "reverse_proxy unknown:8000", RID, True)
        with self.assertRaises(ValueError):
            release.render(cfg, route, self.old, "../bad", False)

    def test_healthy_old_backend_cannot_pass_new_release(self):
        with mock.patch.object(release, "get", return_value=self.health):
            with self.assertRaisesRegex(RuntimeError, "backend revision"):
                release.check_live("game.invalid", Path(RID))

    def test_failed_smoke_reverts_both(self):
        with self.assertRaises(RuntimeError):
            self.switch(RuntimeError("bad asset"))
        self.assertEqual(Path("Caddyfile").read_text(), self.old)
        self.assertEqual(Path("compose.yaml").read_text(), "live")
        self.assertEqual(sum("reload" in args for args in self.calls), 2)
        self.assertEqual(self.calls[-1], ("rm", "-f", "-s", "blue"))

    def test_failed_candidate_does_not_switch(self):
        self.health = b'{"status":"ok","speakers":0}'
        with self.assertRaises(RuntimeError):
            self.switch(None)
        self.assertFalse(any("reload" in args for args in self.calls))
        self.assertEqual(Path("compose.yaml").read_text(), "live")

    def test_success(self):
        self.switch(None)
        self.assertEqual(Path("compose.yaml").read_text(), "next")
        self.assertIn("blue", Path("Caddyfile").read_text())
        self.assertEqual(self.calls[-1], ("stop", "metered"))
