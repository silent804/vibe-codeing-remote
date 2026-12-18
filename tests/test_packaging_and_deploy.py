"""Tests verifying packaging, deployment configs, and documentation artifacts."""

import os
from pathlib import Path
import tomllib
import unittest

ROOT = Path(__file__).resolve().parent.parent


class TestPackagingAndDeploy(unittest.TestCase):
    def test_pyproject_toml_declares_evdev_and_entrypoint(self) -> None:
        pyproject_path = ROOT / "pyproject.toml"
        self.assertTrue(pyproject_path.is_file(), "pyproject.toml must exist")
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
        project = data["project"]
        self.assertEqual(project["name"], "g9n9n-remote")
        self.assertIn("evdev", project["dependencies"])
        self.assertEqual(
            project["scripts"]["g9n9n-remote"],
            "g9n9n_remote.__main__:main",
        )

    def test_udev_rules_grant_access_to_g9n9n_and_uinput(self) -> None:
        rules_path = ROOT / "deploy" / "60-g9n9n-remote.rules"
        self.assertTrue(rules_path.is_file(), "deploy/60-g9n9n-remote.rules must exist")
        content = rules_path.read_text(encoding="utf-8")
        self.assertIn("18d1", content)
        self.assertIn("9450", content)
        self.assertIn("uinput", content)
        self.assertIn("uaccess", content)

    def test_systemd_user_services_exist_with_expected_directives(self) -> None:
        mapper_service = ROOT / "deploy" / "g9n9n-remote.service"
        atvvoice_service = ROOT / "deploy" / "atvvoice.service"
        self.assertTrue(mapper_service.is_file())
        self.assertTrue(atvvoice_service.is_file())

        mapper_text = mapper_service.read_text(encoding="utf-8")
        for section in ("[Unit]", "[Service]", "[Install]"):
            self.assertIn(section, mapper_text)
        self.assertIn("g9n9n-remote", mapper_text)

        atv_text = atvvoice_service.read_text(encoding="utf-8")
        for section in ("[Unit]", "[Service]", "[Install]"):
            self.assertIn(section, atv_text)
        self.assertIn("70:4f:08:22:19:86", atv_text)
        self.assertIn("EnvironmentFile=-%h/.config/atvvoice/env", atv_text)
        self.assertIn("$ATVVOICE_ARGS", atv_text)

    def test_install_script_exists_and_is_executable(self) -> None:
        install_script = ROOT / "scripts" / "install.sh"
        self.assertTrue(install_script.is_file())
        self.assertTrue(
            os.access(install_script, os.X_OK),
            "scripts/install.sh must be executable",
        )

    def test_readme_documents_architecture_and_button_mappings(self) -> None:
        readme = ROOT / "README.md"
        self.assertTrue(readme.is_file())
        text = readme.read_text(encoding="utf-8")
        for expected in (
            "ATVVoice",
            "Hex",
            "Ctrl+Alt+Space",
            "Shift+Tab",
            "Alt+Tab",
            "Ctrl+U",
            "Ctrl+C",
            "Esc",
            "PageUp",
            "PageDown",
            "Enter",
        ):
            self.assertIn(expected, text)


if __name__ == "__main__":
    unittest.main()
