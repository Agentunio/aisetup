from __future__ import annotations

import importlib.util
import io
import os
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "ai_setup.py"
SPEC = importlib.util.spec_from_file_location("ai_setup", MODULE_PATH)
assert SPEC and SPEC.loader
ai_setup = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ai_setup)


class AiSetupIntegrationTest(unittest.TestCase):
    def test_platform_entrypoints_show_help(self) -> None:
        scripts = MODULE_PATH.parent
        entrypoints = (
            ("backup", "backup.sh", "backup.ps1"),
            ("restore", "install.sh", "install.ps1"),
        )

        for command, shell_name, powershell_name in entrypoints:
            with self.subTest(command=command):
                if os.name == "nt":
                    process_command = [
                        "powershell.exe",
                        "-NoProfile",
                        "-ExecutionPolicy",
                        "Bypass",
                        "-File",
                        str(scripts / powershell_name),
                        "--help",
                    ]
                else:
                    process_command = ["bash", str(scripts / shell_name), "--help"]

                result = subprocess.run(
                    process_command,
                    cwd=MODULE_PATH.parents[1],
                    capture_output=True,
                    check=False,
                    text=True,
                )

                self.assertEqual(0, result.returncode, result.stderr)
                self.assertIn(f"ai_setup.py {command}", result.stdout)

    def seed_home(self, home: Path) -> None:
        claude = home / ".claude"
        codex = home / ".codex"
        (claude / "agents").mkdir(parents=True)
        (claude / "skills" / "demo").mkdir(parents=True)
        (codex / "agents").mkdir(parents=True)
        (home / ".agents" / "skills" / "demo").mkdir(parents=True)

        (claude / "CLAUDE.md").write_text(f"# Global Claude\nPath: {home}/tools\n", encoding="utf-8")
        (claude / "agents" / "reviewer.md").write_text("---\nname: reviewer\n---\n", encoding="utf-8")
        (claude / "skills" / "demo" / "SKILL.md").write_text("# Demo\n", encoding="utf-8")
        (claude / "skills" / "demo" / ".env.production").write_text(
            "API_KEY=must-not-leak\n",
            encoding="utf-8",
        )
        (claude / "skills" / "demo" / "private.pem").write_text(
            "private material",
            encoding="utf-8",
        )
        (claude / "skills" / "demo" / ".mcp.json").write_text("{}\n", encoding="utf-8")
        claude_script = claude / "skills" / "demo" / "script.sh"
        claude_script.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        claude_script.chmod(0o700)

        (home / ".claude.json").write_text(
            "not-valid-json must-not-leak mcpServers\n",
            encoding="utf-8",
        )

        (codex / "AGENTS.md").write_text(f"# Global Codex\nPath: {home}/bin\n", encoding="utf-8")
        (codex / "agents" / "reviewer.toml").write_text(
            """
name = "Reviewer"
description = "Review code"

[mcp_servers.demo]
url = "https://example.test/mcp"
""".strip()
            + "\n",
            encoding="utf-8",
        )
        (home / ".agents" / "skills" / "demo" / "SKILL.md").write_text(
            "# Demo Codex\n",
            encoding="utf-8",
        )
        (codex / "config.toml").write_text(
            "not = [valid TOML and must-not-leak mcp_servers\n",
            encoding="utf-8",
        )
        (codex / "auth.json").write_text("must-not-leak", encoding="utf-8")

    def test_backup_and_restore_only_portable_setup_files(self) -> None:
        with tempfile.TemporaryDirectory() as source_temp, tempfile.TemporaryDirectory() as target_temp:
            source_home = Path(source_temp)
            target_home = Path(target_temp)
            self.seed_home(source_home)

            with tempfile.TemporaryDirectory() as build_temp:
                build_root = Path(build_temp)
                payload = build_root / "payload"
                report = ai_setup.build_payload(
                    source_home,
                    source_home / ".claude",
                    source_home / ".codex",
                    payload,
                )
                archive = build_root / "backup.tar.gz"
                ai_setup.write_archive(payload, archive)
                extracted = build_root / "extracted"
                ai_setup.safe_extract_archive(archive, extracted)
                restored_payload = extracted / "payload"

                with tarfile.open(archive, "r:gz") as backup:
                    archive_names = backup.getnames()
                self.assertTrue(all(name == "payload" or name.startswith("payload/") for name in archive_names))

                all_text = "\n".join(
                    path.read_text(encoding="utf-8") for path in ai_setup.payload_files(payload)
                )
                self.assertNotIn("must-not-leak", all_text)
                self.assertNotIn(str(source_home), all_text)
                self.assertNotIn("mcp_servers", all_text)
                self.assertNotIn("mcpServers", all_text)
                self.assertTrue((payload / "claude" / "CLAUDE.md").is_file())
                self.assertTrue((payload / "codex" / "AGENTS.md").is_file())
                self.assertFalse((payload / "claude" / "mcp.json").exists())
                self.assertFalse((payload / "codex" / "mcp.toml").exists())
                self.assertFalse((payload / "claude" / "skills" / "demo" / ".mcp.json").exists())
                self.assertFalse((payload / "claude" / "skills" / "demo" / ".env.production").exists())
                self.assertFalse((payload / "claude" / "skills" / "demo" / "private.pem").exists())
                self.assertTrue(any("mcp_servers" in warning for warning in report.warnings))

                (target_home / ".claude" / "agents").mkdir(parents=True)
                (target_home / ".claude" / "skills").mkdir(parents=True)
                (target_home / ".codex" / "agents").mkdir(parents=True)
                (target_home / ".agents" / "skills").mkdir(parents=True)
                (target_home / ".claude" / "CLAUDE.md").write_text("# Old Claude\n", encoding="utf-8")
                (target_home / ".codex" / "AGENTS.md").write_text("# Old Codex\n", encoding="utf-8")
                (target_home / ".claude" / "agents" / "local.md").write_text("local\n", encoding="utf-8")
                (target_home / ".codex" / "agents" / "local.toml").write_text(
                    'name = "Local"\n', encoding="utf-8"
                )
                (target_home / ".claude.json").write_text("keep-claude-state\n", encoding="utf-8")
                (target_home / ".codex" / "config.toml").write_text("keep-codex-config\n", encoding="utf-8")

                restore_point = ai_setup.restore_payload(
                    restored_payload,
                    target_home,
                    target_home / ".claude",
                    target_home / ".codex",
                    dry_run=False,
                    replace=False,
                )

                self.assertIsNotNone(restore_point)
                self.assertEqual("keep-claude-state\n", (target_home / ".claude.json").read_text(encoding="utf-8"))
                self.assertEqual(
                    "keep-codex-config\n",
                    (target_home / ".codex" / "config.toml").read_text(encoding="utf-8"),
                )
                self.assertTrue((target_home / ".claude" / "agents" / "local.md").is_file())
                self.assertTrue((target_home / ".codex" / "agents" / "local.toml").is_file())
                self.assertEqual(
                    f"# Global Claude\nPath: {target_home}/tools\n",
                    (target_home / ".claude" / "CLAUDE.md").read_text(encoding="utf-8"),
                )
                self.assertEqual(
                    f"# Global Codex\nPath: {target_home}/bin\n",
                    (target_home / ".codex" / "AGENTS.md").read_text(encoding="utf-8"),
                )
                restored_script = target_home / ".claude" / "skills" / "demo" / "script.sh"
                self.assertTrue(restored_script.stat().st_mode & 0o100)
                assert restore_point is not None
                self.assertTrue((restore_point / "claude" / "CLAUDE.md").is_file())
                self.assertTrue((restore_point / "codex" / "AGENTS.md").is_file())
                self.assertFalse((restore_point / "claude" / "mcp.json").exists())
                self.assertFalse((restore_point / "codex" / "mcp.toml").exists())

    def test_replace_removes_extra_agents_and_skills(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            payload = home / "payload"
            (payload / "claude" / "agents").mkdir(parents=True)
            (payload / "claude" / "agents" / "incoming.md").write_text("incoming\n", encoding="utf-8")
            target = home / ".claude" / "agents"
            target.mkdir(parents=True)
            (target / "local.md").write_text("local\n", encoding="utf-8")

            ai_setup.restore_payload(
                payload,
                home,
                home / ".claude",
                home / ".codex",
                dry_run=False,
                replace=True,
            )

            self.assertTrue((target / "incoming.md").is_file())
            self.assertFalse((target / "local.md").exists())

    def test_codex_agent_mcp_section_is_removed(self) -> None:
        report = ai_setup.BuildReport()
        result = ai_setup.sanitize_codex_agent_config(
            {
                "name": "Reviewer",
                "mcp_servers": {"demo": {"url": "https://example.test/mcp"}},
            },
            Path("/tmp/example-home"),
            report,
        )

        self.assertEqual({"name": "Reviewer"}, result)
        self.assertTrue(any("mcp_servers" in warning for warning in report.warnings))

    def test_validate_rejects_mcp_configuration(self) -> None:
        cases = (
            ("claude/mcp.json", "{}\n"),
            ("claude/skills/demo/.mcp.json", "{}\n"),
            ("codex/mcp.toml", "[mcp_servers]\n"),
            ("codex/agents/reviewer.toml", '[mcp_servers.demo]\nurl = "https://example.test/mcp"\n'),
        )
        for relative, content in cases:
            with self.subTest(relative=relative), tempfile.TemporaryDirectory() as temporary:
                payload = Path(temporary) / "payload"
                file_path = payload / relative
                file_path.parent.mkdir(parents=True)
                file_path.write_text(content, encoding="utf-8")
                with self.assertRaises(ai_setup.SetupError):
                    ai_setup.validate_payload(payload)

    def test_archive_rejects_path_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive_path = root / "malicious.tar.gz"
            with tarfile.open(archive_path, "w:gz") as archive:
                info = tarfile.TarInfo("../escape")
                content = b"bad"
                info.size = len(content)
                archive.addfile(info, io.BytesIO(content))
            with self.assertRaises(ai_setup.SetupError):
                ai_setup.safe_extract_archive(archive_path, root / "out")

    def test_archive_source_rejects_extra_top_level_files(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive_path = root / "extra-file.tar.gz"
            with tarfile.open(archive_path, "w:gz") as archive:
                payload_info = tarfile.TarInfo("payload")
                payload_info.type = tarfile.DIRTYPE
                archive.addfile(payload_info)
                extra_info = tarfile.TarInfo("extra.txt")
                content = b"unexpected"
                extra_info.size = len(content)
                archive.addfile(extra_info, io.BytesIO(content))
            with self.assertRaises(ai_setup.SetupError):
                ai_setup.resolve_source(archive_path, root / "out")

    def test_secret_scanner_rejects_assignments_and_url_credentials(self) -> None:
        cases = (
            "PASSWORD=hunter2\n",
            "token=abcdefghijklmnopqr\n",
            '"password": "hunter2"\n',
            "DATABASE_URL=postgresql://user:hunter2@example.test/db\n",
        )
        for content in cases:
            with self.subTest(content=content), tempfile.TemporaryDirectory() as temporary:
                payload = Path(temporary) / "payload"
                file_path = payload / "claude" / "agents" / "reviewer.md"
                file_path.parent.mkdir(parents=True)
                file_path.write_text(content, encoding="utf-8")
                with self.assertRaises(ai_setup.SetupError):
                    ai_setup.scan_payload_for_secrets(payload)

    def test_privacy_scanner_rejects_personal_data(self) -> None:
        cases = (
            ("Contact: alice@company.com\n", set()),
            ("Path: /Users/alice/private\n", set()),
            ("Host: alice-workstation\n", {"alice-workstation"}),
        )
        for content, identifiers in cases:
            with self.subTest(content=content), tempfile.TemporaryDirectory() as temporary:
                payload = Path(temporary) / "payload"
                file_path = payload / "codex" / "agents" / "reviewer.md"
                file_path.parent.mkdir(parents=True)
                file_path.write_text(content, encoding="utf-8")
                with self.assertRaises(ai_setup.SetupError):
                    ai_setup.scan_payload_for_secrets(payload, identifiers)

    def test_privacy_scanner_allows_portable_placeholders(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            payload = Path(temporary) / "payload"
            file_path = payload / "codex" / "agents" / "reviewer.md"
            file_path.parent.mkdir(parents=True)
            file_path.write_text(
                "Contact: test@example.com\nPath: ${HOME}/work\nPASSWORD=${APP_PASSWORD}\n",
                encoding="utf-8",
            )
            ai_setup.scan_payload_for_secrets(payload)

    def test_validate_rejects_sensitive_and_binary_files(self) -> None:
        cases = (
            ("claude/skills/demo/.env", b"SAFE=false\n"),
            ("codex/skills/demo/image.png", b"\x89PNG\x00\xff"),
        )
        for relative, content in cases:
            with self.subTest(relative=relative), tempfile.TemporaryDirectory() as temporary:
                payload = Path(temporary) / "payload"
                file_path = payload / relative
                file_path.parent.mkdir(parents=True)
                file_path.write_bytes(content)
                with self.assertRaises(ai_setup.SetupError):
                    ai_setup.validate_payload(payload)

    def test_build_rejects_binary_skill_file(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            skill_file = home / ".claude" / "skills" / "demo" / "asset.png"
            skill_file.parent.mkdir(parents=True)
            skill_file.write_bytes(b"\x89PNG\x00\xff")
            with tempfile.TemporaryDirectory() as build_temporary:
                with self.assertRaises(ai_setup.SetupError):
                    ai_setup.build_payload(
                        home,
                        home / ".claude",
                        home / ".codex",
                        Path(build_temporary) / "payload",
                    )

    def test_toml_round_trip_keeps_nested_tables_and_arrays(self) -> None:
        data = {
            "name": "reviewer",
            "settings": {"enabled": True},
            "hooks": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "true"}]}],
        }
        dumped = ai_setup.dump_toml(data)
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "agent.toml"
            path.write_text(dumped, encoding="utf-8")
            self.assertEqual(data, ai_setup.read_toml(path))

    def test_toml_round_trip_uses_readable_multiline_strings(self) -> None:
        instructions = (
            "First line\n\n"
            'Quotes: \"single\" and triple \"\"\"\n'
            "Windows path: C:\\Tools\\agent\n"
            "Controls: \t tab, \r carriage, \x01 marker\n"
        )
        data = {
            "description": "Single-line description",
            "developer_instructions": instructions,
        }

        dumped = ai_setup.dump_toml(data)

        self.assertIn('description = "Single-line description"', dumped)
        self.assertIn('developer_instructions = """\nFirst line\n\nQuotes:', dumped)
        self.assertGreater(len(dumped.splitlines()), 5)
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "agent.toml"
            path.write_text(dumped, encoding="utf-8")
            self.assertEqual(data, ai_setup.read_toml(path))


if __name__ == "__main__":
    unittest.main()
