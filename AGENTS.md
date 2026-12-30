# Agent Guidelines

This is a public Linux CLI for the Krom Khaido keyboard RGB lighting. Keep all code, comments, documentation, and commits in plain English.

- **Python standard library only:** `bin/krom-rgb`, `scripts/`, and `tests/` use only the Python 3.11+ standard library, with no third-party Python packages to install.
- **License headers:** every Python, Shell, and TypeScript source file carries `SPDX-License-Identifier: GPL-2.0-or-later` in its first 5 lines.
- **Keep docs and defaults in sync:** keep the `## Effects` table in `README.md` aligned with `EFFECTS` in `bin/krom-rgb`, the `## Install` options aligned with `install.sh`, and `config.example.toml` aligned with `CONFIG_SCHEMA`.
- **No hardware side effects in tests:** tests must not touch `/dev/hidraw*`, udev, systemd, or the user's home directory. Use mocks or temporary directories.
- **Orca plugin tests:** `scripts/check.py` looks for `orca-ide`, not `orca`, because `orca` is the GNOME screen reader on many Linux systems. When `orca-ide` is not installed, those tests are skipped with a notice.

- **Harness level:** `light`
- **Conventions:** each language needs a linter in the verify command. If one has none, propose the skill `deterministify` of project-harness. If the user corrects you on a convention, propose `create-rule`, so that a rule checks it from then on.
- **No linter:** `JavaScript or TypeScript`, two short Orca plugin files with no package.json or Node toolchain in this repository.
- **Verify command:** `python3 scripts/check.py`
