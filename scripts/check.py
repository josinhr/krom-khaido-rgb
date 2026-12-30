#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Run all checks for krom-khaido-rgb: unit tests, repo rules, Ruff, ShellCheck, and Orca plugin tests."""

from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUFF_SPEC = "ruff==0.17.8"
SHELLCHECK_SPEC = "shellcheck-py==0.11.0.1"

IGNORED_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", ".orca"}
PY_SHEBANG_RE = re.compile(r"^#!\s*(?:\S*/env\s+(?:-\S+\s+)*)?(?:\S*/)?python\d*(?:\.\d+)?\b")
SH_SHEBANG_RE = re.compile(r"^#!\s*(?:\S*/env\s+(?:-\S+\s+)*)?(?:\S*/)?(?:ba|da)?sh\b")
SPDX_RE = re.compile(r"^\s*(?:#|//|/\*)\s*SPDX-License-Identifier:\s*GPL-2\.0-or-later\b")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")


def _first_line(path: Path) -> str:
    try:
        with path.open("r", encoding="utf-8", errors="ignore") as f:
            return f.readline()
    except OSError:
        return ""


def discover_files(repo: Path) -> tuple[list[Path], list[Path], list[Path]]:
    """Find Python, Shell, and TypeScript/JavaScript files by extension or shebang."""
    py_files: list[Path] = []
    sh_files: list[Path] = []
    ts_files: list[Path] = []
    for folder, dirs, files in os.walk(repo):
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS)
        for name in sorted(files):
            path = Path(folder, name)
            suffix = path.suffix
            if suffix == ".py":
                py_files.append(path)
            elif suffix in (".sh", ".bash"):
                sh_files.append(path)
            elif suffix in (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs"):
                ts_files.append(path)
            elif not suffix:
                first = _first_line(path)
                if PY_SHEBANG_RE.match(first):
                    py_files.append(path)
                elif SH_SHEBANG_RE.match(first):
                    sh_files.append(path)
    return py_files, sh_files, ts_files


def _local_module_names(repo: Path, path: Path) -> set[str]:
    names: set[str] = set()
    for base in {path.parent, repo, repo / "scripts", repo / "tests"}:
        if not base.is_dir():
            continue
        for item in base.iterdir():
            if item.suffix == ".py":
                names.add(item.stem)
            elif item.is_dir() and (item / "__init__.py").is_file():
                names.add(item.name)
    return names


def check_python_stdlib_only(repo: Path) -> list[str]:
    """Ensure every Python file uses only the Python 3.11+ standard library or local modules."""
    py_files, _, _ = discover_files(repo)
    stdlib = set(sys.stdlib_module_names)
    errors: list[str] = []
    for path in py_files:
        rel = path.relative_to(repo).as_posix()
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        except SyntaxError as exc:
            errors.append(
                f"{rel}:{exc.lineno} has a syntax error: {exc.msg}. "
                "What to do: fix the Python syntax error."
            )
            continue
        allowed = stdlib | _local_module_names(repo, path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    if top not in allowed:
                        errors.append(
                            f"{rel}:{node.lineno} imports third-party package '{top}'. "
                            "What to do: use the Python 3.11+ standard library instead (no Python packages to install). "
                            "Convention: README.md"
                        )
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                top = node.module.split(".", 1)[0]
                if top not in allowed:
                    errors.append(
                        f"{rel}:{node.lineno} imports third-party package '{top}'. "
                        "What to do: use the Python 3.11+ standard library instead (no Python packages to install). "
                        "Convention: README.md"
                    )
    return errors


def check_spdx_headers(repo: Path) -> list[str]:
    """Ensure every Python, Shell, and TypeScript/JS source file carries the GPL-2.0-or-later SPDX header."""
    py_files, sh_files, ts_files = discover_files(repo)
    errors: list[str] = []
    for path in sorted({*py_files, *sh_files, *ts_files}):
        rel = path.relative_to(repo).as_posix()
        if rel.startswith("."):
            continue
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[:5]
        if not any(SPDX_RE.match(line) for line in lines):
            errors.append(
                f"{rel} is missing 'SPDX-License-Identifier: GPL-2.0-or-later' in its first 5 lines. "
                "What to do: add '# SPDX-License-Identifier: GPL-2.0-or-later' "
                "(or '// SPDX-License-Identifier: GPL-2.0-or-later' in TypeScript) at the top of the file. "
                "Convention: LICENSE and README.md"
            )
    return errors


def _markdown_section(text: str, heading: str) -> str:
    match = re.search(rf"(?m)^## {re.escape(heading)}\s*$", text)
    if not match:
        return ""
    rest = text[match.end() :]
    nxt = re.search(r"(?m)^## ", rest)
    return rest[: nxt.start()] if nxt else rest


def _extract_code_effects(cli_path: Path) -> dict[str, int]:
    tree = ast.parse(cli_path.read_text(encoding="utf-8"), filename=str(cli_path))
    for node in tree.body:
        target = None
        value = None
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            target, value = node.target.id, node.value
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            target, value = node.targets[0].id, node.value
        if target == "EFFECTS" and isinstance(value, ast.Dict):
            effects: dict[str, int] = {}
            for k, v in zip(value.keys, value.values, strict=True):
                if (
                    isinstance(k, ast.Constant)
                    and isinstance(k.value, str)
                    and isinstance(v, ast.Tuple)
                    and v.elts
                    and isinstance(v.elts[0], ast.Constant)
                    and isinstance(v.elts[0].value, int)
                ):
                    effects[k.value] = v.elts[0].value
            return effects
    return {}


def _extract_readme_effects(readme_text: str) -> dict[str, int]:
    section = _markdown_section(readme_text, "Effects")
    effects: dict[str, int] = {}
    in_table = False
    for line in section.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            if in_table:
                break
            continue
        cells = [c.strip().strip("`") for c in stripped.strip("|").split("|")]
        if len(cells) < 2:
            continue
        if all(set(c) <= set("-: ") for c in cells):
            in_table = True
            continue
        if not in_table:
            continue
        try:
            code = int(cells[0], 0)
        except ValueError:
            continue
        effects[cells[1]] = code
    return effects


def check_readme_effects(repo: Path) -> list[str]:
    """Ensure the ## Effects table in README.md matches EFFECTS in bin/krom-rgb."""
    cli = repo / "bin" / "krom-rgb"
    readme = repo / "README.md"
    if not cli.is_file() or not readme.is_file():
        return []
    code_effects = _extract_code_effects(cli)
    readme_effects = _extract_readme_effects(readme.read_text(encoding="utf-8"))
    if code_effects == readme_effects:
        return []
    diffs: list[str] = []
    for name in sorted(set(code_effects) - set(readme_effects)):
        diffs.append(f"missing in README.md: {name} (0x{code_effects[name]:02x})")
    for name in sorted(set(readme_effects) - set(code_effects)):
        diffs.append(f"extra in README.md: {name} (0x{readme_effects[name]:02x})")
    for name in sorted(set(code_effects) & set(readme_effects)):
        if code_effects[name] != readme_effects[name]:
            diffs.append(
                f"code mismatch for {name}: bin/krom-rgb has 0x{code_effects[name]:02x}, "
                f"README.md has 0x{readme_effects[name]:02x}"
            )
    return [
        f"README.md ## Effects table does not match EFFECTS in bin/krom-rgb ({'; '.join(diffs)}). "
        "What to do: update the ## Effects table in README.md or EFFECTS in bin/krom-rgb so names and codes match. "
        "Convention: README.md"
    ]


def _extract_install_flags(script_text: str) -> set[str]:
    flags: set[str] = set()
    in_case = False
    for line in script_text.splitlines():
        stripped = line.strip()
        if re.match(r'^case\s+"?\$arg"?\s+in\b', stripped):
            in_case = True
            continue
        if in_case:
            if stripped == "esac":
                break
            match = re.match(r"^([^)]+)\)", stripped)
            if not match:
                continue
            for part in match.group(1).split("|"):
                opt = part.strip()
                if opt.startswith("--") and opt != "--help":
                    flags.add(opt)
    return flags


def _extract_readme_install_flags(readme_text: str) -> set[str]:
    section = _markdown_section(readme_text, "Install")
    flags: set[str] = set()
    in_table = False
    for line in section.splitlines():
        stripped = line.strip()
        if stripped.startswith("|"):
            cells = [c.strip().strip("`") for c in stripped.strip("|").split("|")]
            if cells and all(set(c) <= set("-: ") for c in cells):
                in_table = True
                continue
            if in_table and cells and cells[0].startswith("--"):
                flags.add(cells[0])
            continue
        in_table = False
        code_part = stripped.split("#", 1)[0]
        if "./install.sh" in code_part:
            after = code_part.split("./install.sh", 1)[1]
            for opt in re.findall(r"--[a-z0-9][a-z0-9-]*", after):
                if opt != "--help":
                    flags.add(opt)
    return flags


def check_readme_install_options(repo: Path) -> list[str]:
    """Ensure the install.sh options documented in README.md ## Install match install.sh."""
    inst = repo / "install.sh"
    readme = repo / "README.md"
    if not inst.is_file() or not readme.is_file():
        return []
    script_flags = _extract_install_flags(inst.read_text(encoding="utf-8"))
    readme_flags = _extract_readme_install_flags(readme.read_text(encoding="utf-8"))
    if script_flags == readme_flags:
        return []
    diffs: list[str] = []
    for opt in sorted(script_flags - readme_flags):
        diffs.append(f"undocumented in README.md: {opt}")
    for opt in sorted(readme_flags - script_flags):
        diffs.append(f"not accepted by install.sh: {opt}")
    return [
        f"README.md ## Install options do not match install.sh ({'; '.join(diffs)}). "
        "What to do: update the ## Install section in README.md or the option list in install.sh so they match. "
        "Convention: README.md"
    ]


def check_orca_manifest(repo: Path) -> list[str]:
    """Validate orca-plugin/orca-plugin.json syntax, semver version, and entrypoint."""
    manifest = repo / "orca-plugin" / "orca-plugin.json"
    if not manifest.is_file():
        return []
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [
            f"orca-plugin/orca-plugin.json is invalid JSON: {exc}. "
            "What to do: fix the JSON syntax in orca-plugin/orca-plugin.json."
        ]
    errors: list[str] = []
    version = data.get("version")
    if not isinstance(version, str) or not SEMVER_RE.match(version):
        errors.append(
            f"orca-plugin/orca-plugin.json has an invalid version: {version!r}. "
            "What to do: set 'version' to a semantic version such as '1.1.0'."
        )
    main_rel = data.get("main")
    if not isinstance(main_rel, str) or not (manifest.parent / main_rel).is_file():
        errors.append(
            f"orca-plugin/orca-plugin.json points to missing main file {main_rel!r}. "
            "What to do: set 'main' to an existing file inside orca-plugin/."
        )
    return errors


def lint_paths(repo: Path, files: list[Path]) -> list[str]:
    """Start every path with ./ so that a linter cannot read a file name such as --fix as an option."""
    return [f"./{path.relative_to(repo).as_posix()}" for path in files]


def run_step(label: str, cmd: list[str], cwd: Path) -> int:
    print(f"==> {label}", flush=True)
    return subprocess.run(cmd, cwd=cwd).returncode


def main(repo: Path = ROOT) -> int:
    rc = run_step(
        "Unit tests",
        [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
        cwd=repo,
    )
    if rc != 0:
        return rc

    print("==> Repository rules", flush=True)
    rule_errors = [
        *check_python_stdlib_only(repo),
        *check_spdx_headers(repo),
        *check_readme_effects(repo),
        *check_readme_install_options(repo),
        *check_orca_manifest(repo),
    ]
    if rule_errors:
        for err in rule_errors:
            print(f"FAIL: {err}", file=sys.stderr)
        return 1
    print("OK", flush=True)

    uvx = shutil.which("uvx")
    if not uvx:
        print(
            "FAIL: 'uvx' not found in PATH. "
            "What to do: install uv (https://docs.astral.sh/uv/getting-started/installation/) to run Ruff and ShellCheck.",
            file=sys.stderr,
        )
        return 1

    py_files, sh_files, _ = discover_files(repo)
    py_args = lint_paths(repo, py_files)
    sh_args = lint_paths(repo, sh_files)

    if py_args:
        rc = run_step(
            f"Ruff ({len(py_args)} Python files)",
            [uvx, RUFF_SPEC, "check", "--config", "ruff.toml", *py_args],
            cwd=repo,
        )
        if rc != 0:
            return rc

    if sh_args:
        rc = run_step(
            f"ShellCheck ({len(sh_args)} shell files)",
            [uvx, "--from", SHELLCHECK_SPEC, "shellcheck", "-S", "info", *sh_args],
            cwd=repo,
        )
        if rc != 0:
            return rc

    # Look for orca-ide, not orca, because orca is the GNOME screen reader on many Linux systems.
    orca_ide = shutil.which("orca-ide")
    if orca_ide:
        rc = run_step(
            "Orca plugin tests",
            [orca_ide, "plugin", "test", "./orca-plugin"],
            cwd=repo,
        )
        if rc != 0:
            return rc
    else:
        print(
            "==> Orca plugin tests: skipped (orca-ide is not installed; "
            "this script does not call 'orca', which is the GNOME screen reader on many Linux systems).",
            flush=True,
        )

    print("ALL CHECKS OK", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
