#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Unit tests for the repository convention rules in scripts/check.py."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

CHECK_PATH = Path(__file__).resolve().parent.parent / "scripts" / "check.py"


def load_check():
    spec = importlib.util.spec_from_file_location("krom_repo_check", str(CHECK_PATH))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write_files(root: Path, files: dict[str, str]) -> None:
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


MINIMAL_BIN = '''#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
EFFECTS = {
    "rainbow": (0x01, "always", "lr", "Rainbow wave"),
    "static": (0x04, "optional", None, "Solid color"),
}
'''

MINIMAL_README = """# demo

## Install

```bash
./install.sh --udev
```

```bash
sudo udevadm control --reload-rules
```

| Option | What it adds |
|---|---|
| `--hooks` | Theme hooks |
| `--all` | Everything |

## Effects

| Code | Name | Description | Tested on hardware |
|---|---|---|---|
| `0x01` | `rainbow` | Rainbow wave | Yes |
| `0x04` | `static` | Solid color | Yes |

## Protocol

| Bytes | Content |
|---|---|
| `0x00` | Header |
"""

MINIMAL_INSTALL = """#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
for arg in "$@"; do
  case "$arg" in
    --udev) DO_UDEV=1 ;;
    --hooks) DO_HOOKS=1 ;;
    --all) DO_UDEV=1; DO_HOOKS=1 ;;
    -h|--help) exit 0 ;;
    *) exit 2 ;;
  esac
done
"""


class TestPythonStdlibRule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.check = load_check()

    def test_red_third_party_imports_fail(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_files(
                root,
                {
                    "bin/tool": "#!/usr/bin/env python3\nimport requests\n",
                    "scripts/helper.py": "from yaml import safe_load\n",
                },
            )
            errors = self.check.check_python_stdlib_only(root)
            self.assertEqual(len(errors), 2)
            self.assertTrue(any("requests" in e and "What to do:" in e for e in errors))
            self.assertTrue(any("yaml" in e and "What to do:" in e for e in errors))

    def test_green_stdlib_modules_pass(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_files(
                root,
                {
                    "bin/tool": (
                        "#!/usr/bin/env python3\n"
                        "from __future__ import annotations\n"
                        "import colorsys\n"
                        "import tomllib\n"
                        "from dataclasses import dataclass\n"
                    ),
                },
            )
            self.assertEqual(self.check.check_python_stdlib_only(root), [])

    def test_green_third_party_names_in_strings_and_comments_pass(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_files(
                root,
                {
                    "scripts/doc.py": (
                        '"""Mention import requests and from pytest import raises."""\n'
                        "# import hid\n"
                        'MSG = "pip install pyusb"\n'
                    ),
                },
            )
            self.assertEqual(self.check.check_python_stdlib_only(root), [])

    def test_green_local_and_relative_imports_pass(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_files(
                root,
                {
                    "scripts/helper.py": "VALUE = 1\n",
                    "scripts/main.py": "import helper\nfrom . import helper as h\n",
                },
            )
            self.assertEqual(self.check.check_python_stdlib_only(root), [])


class TestSpdxHeaderRule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.check = load_check()

    def test_red_missing_or_wrong_spdx_header_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_files(
                root,
                {
                    "bin/tool": "#!/usr/bin/env python3\nprint('hi')\n",
                    "hooks/50-theme": "#!/usr/bin/env bash\necho hi\n",
                    "orca-plugin/src/extra.ts": "// SPDX-License-Identifier: Proprietary\nexport const x = 1\n",
                },
            )
            errors = self.check.check_spdx_headers(root)
            self.assertEqual(len(errors), 3)
            self.assertTrue(all("What to do:" in e for e in errors))

    def test_green_shebang_and_header_within_first_five_lines_pass(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_files(
                root,
                {
                    "bin/tool": "#!/usr/bin/env python3\n# -*- coding: utf-8 -*-\n# SPDX-License-Identifier: GPL-2.0-or-later\n",
                    "hooks/50-theme": "#!/usr/bin/env bash\n# SPDX-License-Identifier: GPL-2.0-or-later\nset -u\n",
                },
            )
            self.assertEqual(self.check.check_spdx_headers(root), [])

    def test_green_typescript_comment_styles_pass(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_files(
                root,
                {
                    "orca-plugin/src/a.ts": "// SPDX-License-Identifier: GPL-2.0-or-later\nexport const a = 1\n",
                    "orca-plugin/src/b.ts": "/* SPDX-License-Identifier: GPL-2.0-or-later */\nexport const b = 2\n",
                },
            )
            self.assertEqual(self.check.check_spdx_headers(root), [])

    def test_green_non_source_and_dotdir_files_are_ignored(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_files(
                root,
                {
                    "README.md": "# Title\n",
                    "config.example.toml": "[theme]\nmain = 'accent'\n",
                    "udev/70-krom-rgb.rules": 'SUBSYSTEM=="hidraw"\n',
                    "systemd/demo.service": "[Unit]\nDescription=Demo\n",
                    ".githooks/pre-commit": "#!/bin/sh\necho ok\n",
                },
            )
            self.assertEqual(self.check.check_spdx_headers(root), [])


class TestReadmeEffectsRule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.check = load_check()

    def test_red_mismatched_effect_name_or_code_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_files(
                root,
                {
                    "bin/krom-rgb": MINIMAL_BIN.replace(
                        '"static": (0x04,', '"static": (0x04, "optional", None, "Solid color"),\n    "sparkle": (0x09,'
                    ),
                    "README.md": MINIMAL_README,
                },
            )
            errors = self.check.check_readme_effects(root)
            self.assertEqual(len(errors), 1)
            self.assertIn("sparkle", errors[0])
            self.assertIn("What to do:", errors[0])

    def test_red_wrong_code_in_readme_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_files(
                root,
                {
                    "bin/krom-rgb": MINIMAL_BIN,
                    "README.md": MINIMAL_README.replace("`0x04`", "`0x05`"),
                },
            )
            errors = self.check.check_readme_effects(root)
            self.assertEqual(len(errors), 1)
            self.assertIn("static", errors[0])

    def test_green_adding_new_effect_to_both_passes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_files(
                root,
                {
                    "bin/krom-rgb": MINIMAL_BIN.replace(
                        "}\n", '    "sparkle": (0x09, "optional", None, "Sparkle"),\n}\n'
                    ),
                    "README.md": MINIMAL_README.replace(
                        "| `0x04` | `static` | Solid color | Yes |\n",
                        "| `0x04` | `static` | Solid color | Yes |\n| `0x09` | `sparkle` | Twinkling keys | No |\n",
                    ),
                },
            )
            self.assertEqual(self.check.check_readme_effects(root), [])

    def test_green_rewording_description_and_prose_passes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_files(
                root,
                {
                    "bin/krom-rgb": MINIMAL_BIN,
                    "README.md": MINIMAL_README.replace(
                        "## Effects\n",
                        "## Effects\n\nAll native modes are listed below.\n",
                    ).replace("Solid color", "One steady color across every key"),
                },
            )
            self.assertEqual(self.check.check_readme_effects(root), [])

    def test_green_other_hex_tables_in_readme_are_ignored(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_files(
                root,
                {
                    "bin/krom-rgb": MINIMAL_BIN,
                    "README.md": MINIMAL_README + "\n## Extra\n\n| Code | Name |\n|---|---|\n| `0x99` | `other` |\n",
                },
            )
            self.assertEqual(self.check.check_readme_effects(root), [])


class TestReadmeInstallOptionsRule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.check = load_check()

    def test_red_undocumented_install_flag_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_files(
                root,
                {
                    "install.sh": MINIMAL_INSTALL.replace(
                        "    --hooks) DO_HOOKS=1 ;;\n",
                        "    --hooks) DO_HOOKS=1 ;;\n    --waybar) DO_WAYBAR=1 ;;\n",
                    ),
                    "README.md": MINIMAL_README,
                },
            )
            errors = self.check.check_readme_install_options(root)
            self.assertEqual(len(errors), 1)
            self.assertIn("--waybar", errors[0])
            self.assertIn("What to do:", errors[0])

    def test_red_stale_flag_in_readme_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_files(
                root,
                {
                    "install.sh": MINIMAL_INSTALL,
                    "README.md": MINIMAL_README.replace(
                        "| `--all` | Everything |\n",
                        "| `--all` | Everything |\n| `--legacy` | Removed option |\n",
                    ),
                },
            )
            errors = self.check.check_readme_install_options(root)
            self.assertEqual(len(errors), 1)
            self.assertIn("--legacy", errors[0])

    def test_green_adding_option_to_both_passes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_files(
                root,
                {
                    "install.sh": MINIMAL_INSTALL.replace(
                        "    --hooks) DO_HOOKS=1 ;;\n",
                        "    --hooks) DO_HOOKS=1 ;;\n    --completions) DO_COMP=1 ;;\n",
                    ),
                    "README.md": MINIMAL_README.replace(
                        "| `--hooks` | Theme hooks |\n",
                        "| `--hooks` | Theme hooks |\n| `--completions` | Bash completions |\n",
                    ),
                },
            )
            self.assertEqual(self.check.check_readme_install_options(root), [])

    def test_green_other_command_flags_in_install_section_are_ignored(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_files(
                root,
                {
                    "install.sh": MINIMAL_INSTALL,
                    "README.md": MINIMAL_README.replace(
                        "sudo udevadm control --reload-rules",
                        "sudo udevadm control --reload-rules\nsystemctl --user enable --now krom-rgb-voxtype",
                    ),
                },
            )
            self.assertEqual(self.check.check_readme_install_options(root), [])

    def test_green_short_and_long_alias_in_case_passes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_files(
                root,
                {
                    "install.sh": MINIMAL_INSTALL.replace("--udev)", "-u|--udev)"),
                    "README.md": MINIMAL_README,
                },
            )
            self.assertEqual(self.check.check_readme_install_options(root), [])


class TestOrcaManifestRule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.check = load_check()

    def test_red_bad_version_or_missing_main_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_files(
                root,
                {
                    "orca-plugin/orca-plugin.json": '{"version": "v1", "main": "src/missing.ts"}\n',
                },
            )
            errors = self.check.check_orca_manifest(root)
            self.assertEqual(len(errors), 2)
            self.assertTrue(all("What to do:" in e for e in errors))

    def test_green_semver_and_existing_main_pass(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_files(
                root,
                {
                    "orca-plugin/orca-plugin.json": '{"version": "1.1.0", "main": "src/worker.ts"}\n',
                    "orca-plugin/src/worker.ts": "// SPDX-License-Identifier: GPL-2.0-or-later\n",
                },
            )
            self.assertEqual(self.check.check_orca_manifest(root), [])

    def test_green_prerelease_semver_passes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_files(
                root,
                {
                    "orca-plugin/orca-plugin.json": '{"version": "1.2.0-rc.1", "main": "src/worker.ts"}\n',
                    "orca-plugin/src/worker.ts": "// SPDX-License-Identifier: GPL-2.0-or-later\n",
                },
            )
            self.assertEqual(self.check.check_orca_manifest(root), [])

    def test_green_custom_main_path_passes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_files(
                root,
                {
                    "orca-plugin/orca-plugin.json": '{"version": "2.0.0", "main": "src/index.ts"}\n',
                    "orca-plugin/src/index.ts": "// SPDX-License-Identifier: GPL-2.0-or-later\n",
                },
            )
            self.assertEqual(self.check.check_orca_manifest(root), [])


class TestLinterArguments(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.check = load_check()

    def test_file_names_that_look_like_options_reach_linters_as_paths(self):
        header = "# SPDX-License-Identifier: GPL-2.0-or-later\n"
        commands = []

        def record(label, cmd, cwd):
            commands.append(cmd)
            return 0

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_files(
                root,
                {
                    "bin/krom-rgb": MINIMAL_BIN,
                    "README.md": MINIMAL_README,
                    "install.sh": MINIMAL_INSTALL,
                    "orca-plugin/orca-plugin.json": '{"version": "1.0.0", "main": "src/index.ts"}\n',
                    "orca-plugin/src/index.ts": "// SPDX-License-Identifier: GPL-2.0-or-later\n",
                    "--fix.py": header,
                    "--output-file=../outside.py": header,
                    "--version": f"#!/bin/sh\n{header}",
                },
            )
            with (
                mock.patch.object(self.check, "run_step", record),
                mock.patch.object(self.check.shutil, "which", lambda name: f"/usr/bin/{name}"),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(self.check.main(root), 0)

        ruff = next(cmd for cmd in commands if self.check.RUFF_SPEC in cmd)
        shellcheck = next(cmd for cmd in commands if self.check.SHELLCHECK_SPEC in cmd)
        self.assertIn("./--fix.py", ruff)
        self.assertIn("./--output-file=../outside.py", ruff)
        self.assertIn("./--version", shellcheck)
        self.assertEqual([arg for arg in ruff if arg.startswith("-")], ["--config"])
        self.assertEqual([arg for arg in shellcheck if arg.startswith("-")], ["--from", "-S"])


if __name__ == "__main__":
    unittest.main()
