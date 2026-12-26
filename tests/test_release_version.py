import json
import re
import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ReleaseVersionConsistencyTests(unittest.TestCase):
    def test_manifest_matches_application_server_header(self):
        manifest = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))
        source = (ROOT / "app" / "webui.py").read_text(encoding="utf-8")
        match = re.search(r'''server_version\s*=\s*['"]SyncConsole/(\d+\.\d+\.\d+)['"]''', source)
        self.assertIsNotNone(match, "app/webui.py must declare its SyncConsole server version")
        self.assertEqual(match.group(1), manifest["version"])

    def test_manifest_declares_supported_update_channel_and_protocol(self):
        manifest = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest.get("channel"), "stable")
        self.assertEqual(manifest.get("updater_protocol"), 1)

    def test_manifest_matches_console_update_manager(self):
        manifest = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))
        source = (ROOT / "app" / "update_manager.py").read_text(encoding="utf-8")
        match = re.search(r'''^VERSION\s*=\s*['"](\d+\.\d+\.\d+)['"]''', source, re.MULTILINE)
        self.assertIsNotNone(match, "app/update_manager.py must declare VERSION")
        self.assertEqual(match.group(1), manifest["version"])

    def test_release_notes_match_version_and_stay_brief(self):
        manifest = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))
        notes = json.loads((ROOT / "app" / "release_notes.json").read_text(encoding="utf-8"))
        self.assertEqual(notes["version"], manifest["version"])
        self.assertTrue(1 <= len(notes["notes"]) <= 3)
        self.assertTrue(all(isinstance(s, str) and 0 < len(s.strip()) <= 80 for s in notes["notes"]))

    def test_frontend_resource_versions_match_manifest(self):
        manifest = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))
        source = (ROOT / "app" / "static" / "index.html").read_text(encoding="utf-8")
        versions = re.findall(r'(?:src|href)="/[^"]+\?v=(\d+\.\d+\.\d+)"', source)
        self.assertTrue(versions)
        self.assertTrue(all(v == manifest["version"] for v in versions))

    def test_version_indicators_are_rendered_from_running_backend(self):
        from app import update_manager

        source = (ROOT / "app" / "static" / "index.html").read_bytes()
        marker = 'data-current-version>—'.encode("utf-8")
        self.assertEqual(source.count(marker), 2)
        self.assertNotRegex(source.decode("utf-8"), r">V\d+\.\d+\.\d+<")
        with patch.object(update_manager, "VERSION", "9.8.7"), TemporaryDirectory() as data:
            rendered = update_manager.render_console_version(source).decode("utf-8")
            current = update_manager.state(data)["current"]
            self.assertIn(f'<span id="sidebarVersion" data-current-version>V{current}</span>', rendered)
            self.assertIn(f'<strong id="updateCurrent" data-current-version>V{current}</strong>', rendered)
            self.assertNotIn(marker.decode("utf-8"), rendered)
        webui = (ROOT / "app" / "webui.py").read_text(encoding="utf-8")
        self.assertIn("if path == '/': content = update_manager.render_console_version(content)", webui)
        script = (ROOT / "app" / "static" / "system-update.js").read_text(encoding="utf-8")
        self.assertIn("document.querySelectorAll('[data-current-version]')", script)
        self.assertIn("version.textContent='V'+s.current", script)

    def test_host_updater_checks_the_same_server_version_contract(self):
        source = (ROOT / "updater" / "agent.py").read_text(encoding="utf-8")
        self.assertIn("server_version", source)
        self.assertIn("app/webui.py", source)
        self.assertIn("version.json", source)

    def test_release_is_newer_than_the_1_13_41_installed_base(self):
        manifest = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))
        version_tuple = tuple(int(part) for part in manifest["version"].split("."))
        self.assertGreater(version_tuple, (1, 13, 41), "release must upgrade existing 1.13.41 installations")

    def test_release_upgrades_1_13_70_installed_base(self):
        manifest = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))
        self.assertGreater(tuple(map(int, manifest["version"].split("."))), (1, 13, 70))

    def test_host_updater_checks_manifest_and_staged_source_versions(self):
        source = (ROOT / "updater" / "agent.py").read_text(encoding="utf-8")
        self.assertIn("version(self.git('show', sha+':app/webui.py').decode()) != target", source)
        self.assertIn("version((folder/'app/webui.py').read_text())!=target", source)

    def test_host_updater_refuses_equal_or_older_versions(self):
        from updater.agent import Agent

        updater = Agent.__new__(Agent)
        updater.current = lambda: "1.13.42"
        reports = []
        updater.report = lambda **fields: reports.append(fields)

        updater.install("0" * 40, "1.13.41")
        updater.install("0" * 40, "1.13.42")

        self.assertEqual([entry["phase"] for entry in reports], ["ready", "ready"])
        self.assertTrue(all(entry["current"] == "1.13.42" for entry in reports))


if __name__ == "__main__":
    unittest.main()
