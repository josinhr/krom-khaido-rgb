#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Unit tests for krom-rgb. No keyboard required."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import shutil
import subprocess
import tempfile
import unittest
import unittest.mock
from pathlib import Path

CLI_PATH = Path(__file__).resolve().parent.parent / "bin" / "krom-rgb"


def load_cli():
    loader = importlib.machinery.SourceFileLoader("krom_rgb_cli", str(CLI_PATH))
    spec = importlib.util.spec_from_loader("krom_rgb_cli", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


KROM = load_cli()


class TestKromRGB(unittest.TestCase):
    def setUp(self):
        KROM.CONFIG = KROM.default_config()

    def test_parse_named_colors_es_en(self):
        self.assertEqual(KROM.parse_color("rojo"), (255, 25, 25))
        self.assertEqual(KROM.parse_color("red"), (255, 25, 25))
        self.assertEqual(KROM.parse_color("ambar"), (255, 165, 0))
        self.assertEqual(KROM.parse_color("off"), (0, 0, 0))

    def test_parse_hex_and_rgb(self):
        self.assertEqual(KROM.parse_color("#7fbbb3"), (127, 187, 179))
        self.assertEqual(KROM.parse_color("7FBBB3"), (127, 187, 179))
        self.assertEqual(KROM.parse_color("10, 20, 30"), (10, 20, 30))
        self.assertEqual(KROM.parse_color("0 128 255"), (0, 128, 255))

    def test_parse_theme_token(self):
        fake_theme = {"accent": "#7fbbb3", "red": "#e67e80"}
        self.assertEqual(KROM.parse_color("theme:accent", theme=fake_theme), (127, 187, 179))
        self.assertEqual(KROM.parse_color("theme:red", theme=fake_theme), (230, 126, 128))
        with self.assertRaises(ValueError):
            KROM.parse_color("theme:missing", theme=fake_theme)

    def test_parse_invalid_color(self):
        for bad in ("notacolor", "#12345", "300,0,0", "-1,0,0"):
            with self.assertRaises(ValueError):
                KROM.parse_color(bad)

    def test_evision_checksum_signed(self):
        # BEGIN (0x01) -> checksum 0x0001
        buf = bytearray(64)
        buf[0] = 0x04
        buf[3] = 0x01
        KROM.compute_checksum(buf)
        self.assertEqual((buf[1], buf[2]), (0x01, 0x00))

        # Signed byte >= 128 (0xFF = -1): 0x06 + 0x01 + (-1) = 0x06
        buf2 = bytearray(64)
        buf2[0] = 0x04
        buf2[3] = 0x06
        buf2[4] = 0x01
        buf2[8] = 0xFF
        KROM.compute_checksum(buf2)
        self.assertEqual((buf2[1], buf2[2]), (0x06, 0x00))

    def test_khaido_8_modes_unique(self):
        codes = [entry[0] for entry in KROM.EFFECTS.values()]
        self.assertEqual(sorted(codes), list(range(0x01, 0x09)))
        self.assertEqual(KROM.EFFECTS["rainbow"][0], 0x01)
        self.assertEqual(KROM.EFFECTS["static"][0], 0x04)
        self.assertEqual(KROM.EFFECTS["ripple"][0], 0x06)
        self.assertEqual(KROM.EFFECTS["custom"][0], 0x08)

    def test_atomic_state_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            sf = Path(td) / "state.json"
            sample = {"kind": "effect", "effect": "static", "rgb": [127, 187, 179], "brightness": 3}
            KROM.save_state(sample, state_file=sf)
            self.assertEqual(KROM.load_state(state_file=sf), sample)

    def test_cli_parser(self):
        parser = KROM.build_parser()
        args = parser.parse_args(["--if-present", "flash", "rojo", "--blinks", "3"])
        self.assertTrue(args.if_present)
        self.assertEqual(args.command, "flash")
        self.assertEqual(args.color, "rojo")
        self.assertEqual(args.blinks, 3)

        args_led = parser.parse_args(["led", "scrolllock", "blink"])
        self.assertEqual(args_led.name, "scrolllock")
        self.assertEqual(args_led.action, "blink")

        args_theme = parser.parse_args(["theme"])
        self.assertIsNone(args_theme.brightness)
        self.assertEqual(args_theme.main, "accent")
        self.assertEqual(args_theme.numpad, "none")
        self.assertFalse(args_theme.single)

        args_zones = parser.parse_args(["zones", "turquesa", "ambar", "-b", "2"])
        self.assertEqual(args_zones.colors, ["turquesa", "ambar"])
        self.assertEqual(args_zones.brightness, 2)

        args_vox = parser.parse_args(["watch-voxtype"])
        self.assertEqual(args_vox.recording_color, "red")
        self.assertEqual(args_vox.recording_effect, "breathing")
        self.assertEqual(args_vox.recording_speed, 4)
        self.assertEqual(args_vox.warning_seconds, 30)
        self.assertEqual(args_vox.warning_color, "orange")
        self.assertEqual(args_vox.warning_effect, "breathing")
        self.assertEqual(args_vox.warning_speed, 6)
        self.assertEqual(args_vox.transcribing_color, "yellow")
        self.assertEqual(args_vox.transcribing_effect, "static")
        self.assertIsNone(args_vox.brightness)
        self.assertEqual(args_vox.light_brightness, 4)
        self.assertEqual(args_vox.dark_brightness, 3)

    def test_read_voxtype_max_duration(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "config.toml"
            self.assertEqual(KROM.read_voxtype_max_duration(cfg), 60)
            cfg.write_text("[audio]\nmax_duration_secs = 90\n", encoding="utf-8")
            self.assertEqual(KROM.read_voxtype_max_duration(cfg), 90)
            cfg.write_text("[audio]\n# no duration\n", encoding="utf-8")
            self.assertEqual(KROM.read_voxtype_max_duration(cfg, default=120), 120)

    def test_voxtype_state_normalization_and_inotify(self):
        self.assertEqual(KROM.normalize_voxtype_state("recording\n"), "recording")
        self.assertEqual(KROM.normalize_voxtype_state("  TRANSCRIBING "), "transcribing")
        self.assertEqual(KROM.normalize_voxtype_state("idle"), "idle")
        self.assertEqual(KROM.normalize_voxtype_state(""), "idle")
        self.assertEqual(KROM.normalize_voxtype_state("stopped"), "idle")
        self.assertEqual(KROM.normalize_voxtype_state(None), "idle")

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            sf = d / "state"
            self.assertEqual(KROM.read_voxtype_state(sf), "idle")

            with KROM._DirInotify(d) as watcher:
                sf.write_text("recording\n", encoding="utf-8")
                events = watcher.wait_events(timeout=1.0)
                self.assertIsNotNone(events)
                self.assertTrue(any(name == "state" for _wd, _mask, name in events))
                self.assertEqual(KROM.read_voxtype_state(sf), "recording")

                tmp = d / "state.tmp"
                tmp.write_text("transcribing\n", encoding="utf-8")
                tmp.replace(sf)
                events2 = watcher.wait_events(timeout=1.0)
                self.assertIsNotNone(events2)
                self.assertTrue(any(name == "state" for _wd, _mask, name in events2))
                self.assertEqual(KROM.read_voxtype_state(sf), "transcribing")

    def test_encode_zone_buffer(self):
        zones = [
            (1, 2, 3),
            (4, 5, 6),
            (7, 8, 9),
            (10, 11, 12),
            (13, 14, 15),
            (200, 210, 220),
        ]
        buf = KROM.encode_zone_buffer(zones)
        self.assertEqual(len(buf), 36)
        # Each zone takes 2 consecutive slots (6 bytes)
        self.assertEqual(buf[0:6], bytes([1, 2, 3, 1, 2, 3]))
        self.assertEqual(buf[30:36], bytes([200, 210, 220, 200, 210, 220]))
        with self.assertRaises(ValueError):
            KROM.encode_zone_buffer([(0, 0, 0)] * 4)

    def test_resolve_theme_brightness(self):
        self.assertEqual(KROM.resolve_theme_brightness("light"), 4)
        self.assertEqual(KROM.resolve_theme_brightness("dark"), 2)
        self.assertEqual(KROM.resolve_theme_brightness("unknown"), 3)
        self.assertEqual(KROM.resolve_theme_brightness("dark", override=4), 4)
        self.assertEqual(KROM.resolve_theme_brightness("light", light_brightness=3), 3)

    def test_build_theme_state_zones_and_single(self):
        KROM.CONFIG = KROM.parse_config('[theme]\nnumpad = "yellow"')
        everforest = {"mode": "dark", "accent": "#7fbbb3", "yellow": "#dbbc7f"}
        st_dark = KROM.build_theme_state(theme=everforest)
        self.assertEqual(st_dark["kind"], "zones")
        self.assertEqual(st_dark["brightness"], 2)
        self.assertEqual(st_dark["hex"], "#7fbbb3")
        self.assertEqual(st_dark["numpad_hex"], "#dbbc7f")
        self.assertEqual(len(st_dark["zones"]), 6)
        self.assertEqual(st_dark["zones"][0], [127, 187, 179])
        self.assertEqual(st_dark["zones"][5], [219, 188, 127])

        alabaster = {"mode": "light", "accent": "#325cc0", "yellow": "#cb9000"}
        st_light = KROM.build_theme_state(theme=alabaster)
        self.assertEqual(st_light["kind"], "zones")
        self.assertEqual(st_light["brightness"], 4)
        self.assertEqual(st_light["hex"], "#325cc0")
        self.assertEqual(st_light["numpad_hex"], "#cb9000")

        # Single color when the numpad color is missing, disabled, or the effect is animated
        minimal = {"mode": "dark", "accent": "#7fbbb3"}
        self.assertEqual(KROM.build_theme_state(theme=minimal)["kind"], "effect")
        self.assertEqual(KROM.build_theme_state(numpad_token="none", theme=everforest)["kind"], "effect")
        self.assertEqual(KROM.build_theme_state(effect="breathing", theme=everforest)["kind"], "effect")

    def test_parse_legacy_alacritty_generated_colors_toml(self):
        legacy_toml = (
            'accent = "#325cc0"\n'
            'background = "#f7f7f7"\n'
            'foreground = "#434343"\n'
            'color1 = "#aa3731"\n'
            'color2 = "#448c27"\n'
            'color3 = "#cb9000"\n'
            'color4 = "#325cc0"\n'
            'color5 = "#7a3e9d"\n'
            'color6 = "#0083b2"\n'
        )
        KROM.CONFIG = KROM.parse_config('[theme]\nnumpad = "yellow"')
        parsed = KROM.parse_theme_toml(legacy_toml)
        self.assertEqual(parsed["mode"], "light")
        self.assertEqual(parsed["yellow"], "#cb9000")
        st = KROM.build_theme_state(theme=parsed)
        self.assertEqual(st["kind"], "zones")
        self.assertEqual(st["brightness"], 4)
        self.assertEqual(st["hex"], "#325cc0")
        self.assertEqual(st["numpad_hex"], "#cb9000")

    def test_theme_values_cannot_send_control_codes_to_the_terminal(self):
        for code in ("\x1b]52;c;eA==\x07", "\x07", "\x7f", "\x9b31m"):
            with self.subTest(code=code):
                theme = KROM.parse_theme_toml(f'mode = "dark{code}"\naccent = "#7fbbb3"\n')
                self.assertEqual(theme, {"accent": "#7fbbb3"})

    def test_state_and_lock_stay_in_folders_of_the_user(self):
        with tempfile.TemporaryDirectory() as home:
            for value in (None, ""):
                env = {k: v for k, v in os.environ.items() if k not in ("XDG_STATE_HOME", "XDG_RUNTIME_DIR")}
                env |= {"HOME": home} | ({} if value is None else {"XDG_STATE_HOME": value, "XDG_RUNTIME_DIR": value})
                with self.subTest(value=value), unittest.mock.patch.dict(os.environ, env, clear=True):
                    mod = load_cli()
                    self.assertEqual(mod.STATE_FILE, Path(home, ".local/state/krom-rgb/state.json"))
                    self.assertEqual(mod.LOCK_FILE, Path(home, ".local/state/krom-rgb/krom-rgb.lock"))

    def test_flash_skip_if_voxtype_active(self):
        parser = KROM.build_parser()
        args = parser.parse_args(
            ["--quiet", "flash", "verde", "--blinks", "3", "--skip-if-voxtype-active"]
        )
        self.assertTrue(args.skip_if_voxtype_active)
        with unittest.mock.patch.object(KROM, "read_voxtype_state", return_value="recording"):
            with unittest.mock.patch.object(KROM, "KromDevice") as mock_dev:
                rc = KROM.cmd_flash(args)
                self.assertEqual(rc, 0)
                mock_dev.assert_not_called()


class TestConfig(unittest.TestCase):
    def setUp(self):
        KROM.CONFIG = KROM.default_config()

    def tearDown(self):
        KROM.CONFIG = KROM.default_config()

    def test_missing_file_uses_defaults(self):
        self.assertEqual(KROM.load_config(Path("/nonexistent/config.toml")), KROM.default_config())

    def test_example_file_matches_the_defaults(self):
        example = CLI_PATH.parent.parent / "config.example.toml"
        self.assertEqual(KROM.load_config(example), KROM.default_config())

    def test_example_file_lists_every_setting(self):
        text = (CLI_PATH.parent.parent / "config.example.toml").read_text(encoding="utf-8")
        listed = KROM.tomllib.loads(text)
        self.assertEqual(
            {section: set(keys) for section, keys in listed.items()},
            {section: set(keys) for section, keys in KROM.CONFIG_SCHEMA.items()},
        )

    def test_values_become_command_defaults(self):
        KROM.CONFIG = KROM.parse_config(
            '[theme]\nmain = "blue"\nnumpad = "red"\n[voxtype]\nrecording_color = "pink"\n'
        )
        args = KROM.build_parser().parse_args(["theme"])
        self.assertEqual((args.main, args.numpad), ("blue", "red"))
        self.assertEqual(KROM.build_parser().parse_args(["theme", "--main", "cyan"]).main, "cyan")
        self.assertEqual(KROM.build_parser().parse_args(["watch-voxtype"]).recording_color, "pink")

    def test_invalid_settings_are_rejected(self):
        for bad in (
            "[theme]\nlight_brightness = 9",
            "[theme]\nlight_brightness = true",
            '[theme]\neffect = "disco"',
            "[theme]\nmain = 3",
            '[theme]\ncolour = "red"',
            "[unknown]\na = 1",
            'main = "accent"',
            '[notify]\non_time = "fast"',
            "not toml",
        ):
            with self.subTest(bad), self.assertRaises(KROM.ConfigError):
                KROM.parse_config(bad)

    def test_custom_theme_file(self):
        with tempfile.TemporaryDirectory() as td:
            theme = Path(td) / "colors.toml"
            theme.write_text('accent = "#102030"\nbackground = "#ffffff"\n', encoding="utf-8")
            KROM.CONFIG["theme"]["file"] = str(theme)
            state = KROM.build_theme_state()
            self.assertEqual((state["kind"], state["hex"], state["brightness"]), ("effect", "#102030", 4))
            self.assertEqual(KROM.fallback_rgb(), (16, 32, 48))
            KROM.CONFIG["theme"]["file"] = str(Path(td) / "missing.toml")
            self.assertEqual(KROM.fallback_rgb(), KROM.WHITE)
            with self.assertRaisesRegex(ValueError, "theme.file"):
                KROM.build_theme_state()

    def test_notify_uses_the_configured_color(self):
        KROM.CONFIG = KROM.parse_config('[notify]\ndone = "#010203"\nwaiting = "none"\nblinks = 5\n')
        parser = KROM.build_parser()
        with unittest.mock.patch.object(KROM, "cmd_flash", return_value=0) as flash:
            self.assertEqual(KROM.cmd_notify(parser.parse_args(["notify", "waiting"])), 0)
            flash.assert_not_called()
            KROM.cmd_notify(parser.parse_args(["notify", "done"]))
            args = flash.call_args.args[0]
            self.assertEqual((args.color, args.blinks, args.brightness), ("#010203", 5, 3))


class TestInstall(unittest.TestCase):
    """A copy of install.sh in a temporary home, with fake sudo and systemctl and another place for the udev rule."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.rule = self.home / "70-krom-rgb.rules"
        self.repo = self.home / "repo"
        shutil.copytree(CLI_PATH.parent.parent, self.repo, ignore=shutil.ignore_patterns(".git", "node_modules"))
        self.script = self.repo / "install.sh"
        text = self.script.read_text()
        self.assertEqual(text.count("/etc/udev/rules.d/"), 1)
        self.script.write_text(text.replace("/etc/udev/rules.d/", f"{self.home}/"))
        fake = self.home / "fake"
        fake.mkdir()
        for name, does in {"sudo": 'exec "$@"', "udevadm": "exit 0", "systemctl": "exit 0"}.items():
            (fake / name).write_text(f"#!/bin/sh\n{does}\n")
            (fake / name).chmod(0o755)
        self.env = {"HOME": tmp.name, "PATH": f"{fake}:/usr/bin:/bin"}

    def install(self, *args):
        run = subprocess.run(
            ["bash", str(self.script), *args], env=self.env, umask=0o077, capture_output=True, text=True, check=True
        )
        return run.stdout + run.stderr

    def test_says_when_the_udev_rule_is_not_this_one(self):
        self.assertIn("Missing udev rule", self.install())
        self.rule.write_text('SUBSYSTEM=="hidraw", MODE="0666"\n')
        self.assertIn("is not the one in this version", self.install())
        self.assertIn("plug the keyboard in again", self.install("--udev"))
        self.assertEqual(self.rule.stat().st_mode & 0o777, 0o644)
        self.assertIn("[OK] udev rule already in place", self.install())

    def test_keeps_the_files_you_had(self):
        command = self.home / ".local/bin/krom-rgb"
        unit = self.home / ".config/systemd/user/krom-rgb-voxtype.service"
        linked = self.home / "dotfiles.service"
        for path in (command, unit):
            path.parent.mkdir(parents=True)
            path.write_text("mine\n")
        self.install("--voxtype")
        for path in (command, unit):
            self.assertEqual(path.with_name(f"{path.name}.bak").read_text(), "mine\n")
        self.assertEqual(command.resolve(), (self.repo / "bin" / "krom-rgb").resolve())
        unit.unlink()
        linked.write_text("mine\n")
        unit.symlink_to(linked)
        self.install("--voxtype")
        self.assertEqual(linked.read_text(), "mine\n")
        self.assertIn("ExecStart", unit.read_text())


class FakeDevice:
    """Records what would be sent, and answers read_config with a fixed firmware state."""

    LIVE = bytes([0x06, 2, 1, 1, 0, 10, 20, 30]) + bytes(8)

    def __init__(self, path=None):
        self.sent = FakeDevice.log

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def read_config(self, offset=0, size=16):
        return self.LIVE

    def apply_effect(self, effect, rgb=None, **kw):
        self.sent.append((effect, tuple(rgb)))

    def apply_raw_mode(self, code, rgb=None, **kw):
        self.sent.append((code, tuple(rgb), kw["brightness"], kw["speed"], kw.get("direction", 0)))


class TestCommands(unittest.TestCase):
    def setUp(self):
        KROM.CONFIG = KROM.default_config()
        FakeDevice.log = []
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.dir = Path(td.name)
        state = self.dir / "state.json"
        load, save = KROM.load_state, KROM.save_state
        for name, value in {
            "KromDevice": FakeDevice,
            "LOCK_FILE": self.dir / "lock",
            "load_state": lambda: load(state),
            "save_state": lambda data: save(data, state),
            "load_config": KROM.default_config,
            "read_theme": dict,
            "find_krom_hidraw": lambda: Path("/dev/hidraw0"),
        }.items():
            patcher = unittest.mock.patch.object(KROM, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    LIVE_STATE = (0x06, (10, 20, 30), 2, 5, 1)

    def test_first_flash_restores_what_the_keyboard_had(self):
        with unittest.mock.patch.object(KROM.time, "sleep"):
            self.assertEqual(KROM.main(["-q", "flash", "red", "--blinks", "1"]), 0)
        self.assertEqual(FakeDevice.log, [("static", (255, 25, 25)), self.LIVE_STATE])

    def test_first_dictation_restores_what_the_keyboard_had(self):
        colors = {"recording_rgb": (1, 1, 1), "transcribing_rgb": (2, 2, 2)}
        KROM.apply_voxtype_state("recording", **colors)
        KROM.apply_voxtype_state("idle", **colors)
        self.assertEqual(FakeDevice.log, [("breathing", (1, 1, 1)), self.LIVE_STATE])

    def test_interrupted_scan_restores_the_state(self):
        with unittest.mock.patch("builtins.input", side_effect=KeyboardInterrupt), unittest.mock.patch("builtins.print"):
            self.assertEqual(KROM.main(["scan"]), 0)
        self.assertEqual(FakeDevice.log[-1], self.LIVE_STATE)

    def test_if_present_is_silent_when_unplugged(self):
        with unittest.mock.patch.object(KROM, "find_krom_hidraw", return_value=None):
            self.assertEqual(KROM.main(["--if-present", "theme"]), 0)

    def test_led_without_brightnessctl(self):
        with (
            unittest.mock.patch.object(KROM, "find_krom_led", return_value="input1::scrolllock"),
            unittest.mock.patch.object(KROM.subprocess, "run", side_effect=FileNotFoundError),
            unittest.mock.patch("sys.stderr"),
        ):
            self.assertEqual(KROM.main(["led", "scrolllock", "on"]), 1)

    def test_help_works_with_a_broken_config(self):
        broken = unittest.mock.patch.object(KROM, "load_config", side_effect=KROM.ConfigError("bad"))
        with broken, unittest.mock.patch("sys.stdout"), unittest.mock.patch("sys.stderr"):
            with self.assertRaises(SystemExit) as caught:
                KROM.main(["--help"])
            self.assertEqual(caught.exception.code, 0)
            self.assertEqual(KROM.main(["modes"]), 1)

    def test_fixed_colors_and_flexible_theme_lines(self):
        KROM.CONFIG = KROM.parse_config('[theme]\nmain = "#102030"\nnumpad = "1,2,3"\n')
        state = KROM.build_theme_state(theme={})
        self.assertEqual((state["kind"], state["hex"], state["numpad_hex"]), ("zones", "#102030", "#010203"))
        parsed = KROM.parse_theme_toml('Accent = "#A0B0C0"  # main\n')
        self.assertEqual(KROM.parse_color("theme:Accent", theme=parsed), (160, 176, 192))


if __name__ == "__main__":
    unittest.main()
