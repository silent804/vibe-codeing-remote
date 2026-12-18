"""Tests verifying packaging, deployment configs, and documentation artifacts."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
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
        self.assertNotIn("70:4f:08:22:19:86", atv_text)
        self.assertIn('Environment="G9N9N_MAC="', atv_text)
        self.assertIn(
            'Environment="ATVVOICE_ARGS=--frame-timeout 0 --gain 0 --keep-alive 10"',
            atv_text,
        )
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
            "g9n9n-remote-ui",
            "KEY_TV",
            ".deb",
            "build-deb.sh",
            "uninstall.sh",
        ):
            self.assertIn(expected, text)

    def test_install_script_installs_desktop_entry_and_atvvoice_prompt(self) -> None:
        text = (ROOT / "scripts" / "install.sh").read_text(encoding="utf-8")
        self.assertIn("g9n9n-remote-ui.desktop", text)
        self.assertIn("applications", text)
        self.assertIn("install-atvvoice.sh", text)
        self.assertIn("AUTO_INSTALL_ATVVOICE", text)

    def test_uninstall_script_exists_and_cleans_up_artifacts(self) -> None:
        uninstall_script = ROOT / "scripts" / "uninstall.sh"
        self.assertTrue(uninstall_script.is_file())
        self.assertTrue(
            os.access(uninstall_script, os.X_OK),
            "scripts/uninstall.sh must be executable",
        )
        text = uninstall_script.read_text(encoding="utf-8")
        self.assertIn("set -euo pipefail", text)
        self.assertNotIn("g9n9n-remote*", text)
        for expected in (
            "g9n9n-remote.service",
            "atvvoice.service",
            "g9n9n-remote-ui.desktop",
            '"$LOCAL_BIN_DIR/g9n9n-remote"',
            '"$LOCAL_BIN_DIR/g9n9n-remote-ui"',
            "venv",
            "/etc/udev/rules.d/60-g9n9n-remote.rules",
        ):
            self.assertIn(expected, text)

    def test_build_deb_script_exists_and_stages_expected_files(self) -> None:
        build_script = ROOT / "scripts" / "build-deb.sh"
        self.assertTrue(build_script.is_file())
        self.assertTrue(
            os.access(build_script, os.X_OK),
            "scripts/build-deb.sh must be executable",
        )
        text = build_script.read_text(encoding="utf-8")
        self.assertIn("set -euo pipefail", text)
        for expected in (
            "dpkg-deb --build",
            "DEBIAN/control",
            "DEBIAN/postinst",
            "python3-evdev",
            "python3-gi",
            "gir1.2-ayatanaappindicator3-0.1",
            "libnotify-bin",
            "pipewire-bin",
            "/usr/lib/python3/dist-packages/g9n9n_remote",
            "/usr/bin/g9n9n-remote",
            "/usr/bin/g9n9n-remote-ui",
            "/lib/udev/rules.d/60-g9n9n-remote.rules",
            "/usr/lib/systemd/user/g9n9n-remote.service",
            "/usr/lib/systemd/user/atvvoice.service",
            "/usr/share/applications/g9n9n-remote-ui.desktop",
        ):
            self.assertIn(expected, text)

    @unittest.skipUnless(shutil.which("dpkg-deb"), "dpkg-deb not available")
    def test_build_deb_produces_valid_package_with_expected_contents(self) -> None:
        build_script = ROOT / "scripts" / "build-deb.sh"
        self.assertTrue(build_script.is_file())
        with tempfile.TemporaryDirectory() as tmpdir:
            env = os.environ.copy()
            env["DIST_DIR"] = tmpdir
            res = subprocess.run(
                [str(build_script), "0.1.0-test"],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, msg=res.stderr or res.stdout)
            debs = list(Path(tmpdir).glob("g9n9n-remote_0.1.0-test_all.deb"))
            self.assertEqual(len(debs), 1, f"Expected 1 .deb in {tmpdir}, got {debs}")
            deb_path = debs[0]

            control = subprocess.run(
                ["dpkg-deb", "-I", str(deb_path)],
                capture_output=True,
                text=True,
                check=True,
            ).stdout
            self.assertIn("Package: g9n9n-remote", control)
            self.assertIn("Version: 0.1.0-test", control)
            self.assertIn("Architecture: all", control)
            for dep in (
                "python3",
                "python3-evdev",
                "python3-gi",
                "gir1.2-ayatanaappindicator3-0.1",
                "libnotify-bin",
                "pipewire-bin",
            ):
                self.assertIn(dep, control)

            contents = subprocess.run(
                ["dpkg-deb", "-c", str(deb_path)],
                capture_output=True,
                text=True,
                check=True,
            ).stdout
            for path in (
                "./usr/bin/g9n9n-remote",
                "./usr/bin/g9n9n-remote-ui",
                "./usr/lib/python3/dist-packages/g9n9n_remote/__init__.py",
                "./lib/udev/rules.d/60-g9n9n-remote.rules",
                "./usr/lib/systemd/user/g9n9n-remote.service",
                "./usr/lib/systemd/user/atvvoice.service",
                "./usr/share/applications/g9n9n-remote-ui.desktop",
            ):
                self.assertIn(path, contents)

    def test_release_workflow_exists_and_configures_tag_release(self) -> None:
        workflow = ROOT / ".github" / "workflows" / "release.yml"
        self.assertTrue(workflow.is_file(), ".github/workflows/release.yml must exist")
        text = workflow.read_text(encoding="utf-8")
        for expected in (
            "v*",
            "workflow_dispatch",
            "contents: write",
            "python3 -m unittest discover -s tests -v",
            "scripts/build-deb.sh",
            "softprops/action-gh-release@v2",
            "dist/*.deb",
        ):
            self.assertIn(expected, text)


if __name__ == "__main__":
    unittest.main()
