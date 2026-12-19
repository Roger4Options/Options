"""SDLC, Poetry packaging, and cross-platform (Windows / macOS / Linux) compatibility tests."""

from __future__ import annotations

import sys
import tomllib
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from options_lab.app.notifier import AlertConfig, AlertNotifier  # noqa: E402
from options_lab.app.scheduler import (  # noqa: E402
    build_windows_scheduler_spec,
    render_unix_crontab,
    render_windows_tasks_ps1,
)
from options_lab.cli import main as cli_main  # noqa: E402
from options_lab.cli import resolve_workspace_root  # noqa: E402


class TestCrossPlatformSDLC(unittest.TestCase):
    def test_pyproject_toml_valid_poetry_and_zero_runtime_deps(self) -> None:
        pyproject_path = ROOT / "pyproject.toml"
        self.assertTrue(pyproject_path.exists())
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
        self.assertEqual(data["build-system"]["build-backend"], "poetry.core.masonry.api")
        poetry = data["tool"]["poetry"]
        self.assertEqual(poetry["name"], "options-lab")
        self.assertEqual(poetry["scripts"]["options-lab"], "options_lab.cli:main")
        # Pure stdlib runtime guarantee: only 'python' in main dependencies
        self.assertEqual(list(poetry["dependencies"].keys()), ["python"])

    def test_installable_cli_resolves_root_and_runs_help(self) -> None:
        resolved = resolve_workspace_root()
        self.assertTrue((resolved / "run.py").exists())
        rc = cli_main(["--help"])
        self.assertEqual(rc, 0)

    def test_cross_platform_scheduler_renders_windows_and_unix_cron(self) -> None:
        spec = build_windows_scheduler_spec(ROOT, python_exe="python3", profile="small_20k")
        ps1 = render_windows_tasks_ps1(spec)
        cron = render_unix_crontab(spec)
        self.assertIn("schtasks /Create", ps1)
        self.assertIn("*/5 15-22 * * 1-5", cron)
        self.assertIn("30 19 * * 4", cron)
        self.assertIn("15 22 * * 5", cron)
        self.assertIn("digest --profile small_20k", cron)

    def test_cross_platform_desktop_notifier_dispatch_is_safe(self) -> None:
        cfg = AlertConfig(console_enabled=False, desktop_notifications_enabled=True)
        notifier = AlertNotifier(cfg)
        for plat in ("win32", "darwin", "linux"):
            with mock.patch.object(sys, "platform", plat), mock.patch("subprocess.Popen") as popen, mock.patch("shutil.which", return_value="/usr/bin/tool"):
                res = notifier.send("Test Title", "Test Body", severity="ACTION")
                self.assertTrue(res.get("desktop"))
                self.assertEqual(popen.call_count, 1)


if __name__ == "__main__":
    unittest.main()
