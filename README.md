# krom-khaido-rgb

Control the RGB lighting of the **Krom Khaido** keyboard on Linux from the command line. No OpenRGB, no vendor software and no Python packages to install.

- Solid colors, the 8 native effects and the 6 physical zones.
- Temporary flashes that then restore the lighting.
- Follows a color theme file, with separate brightness for light and dark themes.
- Optional extras: [Omarchy](https://omarchy.org) themes, Voxtype dictation status and Orca agent notifications.

This is an unofficial project, not affiliated with Krom.

## Requirements

- Linux and Python 3.11 or later.
- A Krom Khaido (`NXKROMKHAIDO`), USB ID `0c45:6523`. Check yours with `lsusb`.
- `brightnessctl`, only for the `led` command.

Other keyboards share this USB ID. The tool only talks to a device that also exposes the expected RGB interface, but it has only been tested on the Khaido.

## Install

```bash
git clone https://github.com/josinhr/krom-khaido-rgb.git
cd krom-khaido-rgb
./install.sh --udev    # links ~/.local/bin/krom-rgb and installs the udev rule (asks for sudo)
krom-rgb status
```

Keep the cloned folder: the command is a link to it.

The udev rule lets the logged-in user open the keyboard's lighting interface without root. The standard keyboard interface stays root-only, but the lighting one also carries media keys and, with N-key rollover on, may report key presses. Any program you run could read those, and could also write to that interface. To remove the rule, run this and plug the keyboard in again:

```bash
sudo rm /etc/udev/rules.d/70-krom-rgb.rules && sudo udevadm control --reload-rules
```

After an update, `./install.sh` tells you if the rule you have installed is not the one in this version. If you replace it, plug the keyboard in again: until then, it keeps the access it had.

The extras are off unless you ask for them:

| Option | What it adds |
|---|---|
| `--hooks` | Omarchy hooks: follow the theme when it changes and at startup |
| `--voxtype` | A systemd user service that shows the Voxtype dictation state |
| `--orca-plugin` | An Orca plugin that flashes when an agent finishes or waits for you |
| `--all` | All of the above, plus the udev rule |

## Usage

```bash
krom-rgb color blue                        # name, "#RRGGBB", "R,G,B" or theme:<token>
krom-rgb color "#7fbbb3" -e breathing -b 2
krom-rgb effect rainbow -s 4
krom-rgb zones teal amber                  # body and numpad, or 6 colors, one per zone
krom-rgb theme                             # colors from the active theme
krom-rgb off
krom-rgb restore                           # last saved state

krom-rgb flash red --blinks 3              # then back to the last state set with krom-rgb
krom-rgb notify done                       # flash the color you configured for an event
krom-rgb led scrolllock blink

krom-rgb status --json                     # also: read, modes
```

In scripts, use `krom-rgb --if-present -q ...`: it stays silent and succeeds when the keyboard is unplugged. `krom-rgb <command> --help` lists every option.

## Configuration

Everything works without a config file. To change the defaults:

```bash
mkdir -p ~/.config/krom-rgb
cp config.example.toml ~/.config/krom-rgb/config.toml
```

[`config.example.toml`](config.example.toml) documents every setting. For example, to give the numpad its own color and use blue for finished tasks:

```toml
[theme]
numpad = "yellow"

[notify]
done = "blue"
```

Command-line options override the config file. Restart the service after changing `[voxtype]`: `systemctl --user restart krom-rgb-voxtype`.

**Not using Omarchy?** Set `theme.main` to a fixed color such as `"#7fbbb3"`, or point `theme.file` to any file with lines like these. `mode` can be left out if there is a `background`.

```toml
mode = "dark"
accent = "#7fbbb3"
yellow = "#dbbc7f"
```

## Effects

| Code | Name | Description | Tested on hardware |
|---|---|---|---|
| `0x01` | `rainbow` | Rainbow wave | Yes |
| `0x02` | `wave` | RGB wave | No, taken from the manual |
| `0x03` | `cycle` | Static color cycle | No, taken from the manual |
| `0x04` | `static` | Solid color | Yes |
| `0x05` | `breathing` | Breathing | Yes |
| `0x06` | `ripple` | Ripple on key press | Yes |
| `0x07` | `overlay` | Overlay | No, taken from the manual |
| `0x08` | `custom` | 6 zones, used by `krom-rgb zones` | Yes |

## Protocol

For anyone adding support elsewhere. The keyboard uses a SONiX controller (EVision family). The RGB interface is the `/dev/hidraw*` node whose report descriptor contains Usage Page `0xFF1C`. Packets are 64 bytes in both directions:

| Bytes | Content |
|---|---|
| `0` | Report ID, `0x04` |
| `1–2` | Checksum: signed sum of bytes 3–63, little-endian uint16 |
| `3` | Command: `0x01` begin, `0x02` end, `0x05` read settings, `0x06` set mode, `0x10`/`0x11` read/write zone colors |
| `4` | Data length |
| `5–6` | Offset, little-endian |
| `8–` | Data |

- **Set mode (`0x06`, offset 0, 8 bytes):** mode, brightness (0–4), speed (5 slowest to 0 fastest), direction (0 right, 1 left), multicolor flag, R, G, B.
- **Zone colors (`0x11`, offset 0, 36 bytes):** 12 RGB slots, two per zone: `0–1` macro keys, `2–7` main body, `8–9` Insert block and arrows, `10–11` numpad.

`krom-rgb scan` and `krom-rgb raw-mode` help when exploring other firmware revisions.

## Keyboard shortcuts without a PC

| Keys | Action |
|---|---|
| `Fn + Print Screen` | Next mode |
| `Fn + Page Up` / `Page Down` | Brightness |
| `Fn + +` / `-` | Animation speed |
| `Fn + Win` | Lock the Windows key |
| `Fn + W` | Swap `WASD` and the arrows |
| `Fn + 1..6`, `Fn + Insert`, `Fn + Play/Pause` | In custom mode: pick a zone, change its color, save |

On the unit tested, `M1–M6` send `Ctrl + 1..6` in profile `P1`, and macro recording did not work as the manual describes. In profile `P2`, `M1` sends `Ctrl + Alt + Delete`, so `P1` is the safer choice.

## Troubleshooting

- **"No permission on /dev/hidraw…":** run `./install.sh --udev` and plug the keyboard in again.
- **"Theme color … not found":** there is no active theme. Set `theme.file`, or use `krom-rgb color`.
- **The dictation service does nothing:** see `journalctl --user -u krom-rgb-voxtype`.

## Development

```bash
python3 scripts/check.py                   # unit tests, repo rules, Ruff and ShellCheck (needs uv; no keyboard needed)
python3 -m unittest discover -s tests      # only the Python tests, without uv
```

The first run downloads Ruff and ShellCheck from PyPI, at fixed versions. If `orca-ide` is installed, `scripts/check.py` also runs `orca-ide plugin test ./orca-plugin`. It looks for `orca-ide`, not `orca`, because `orca` is the GNOME screen reader on many Linux systems.

## License

GPL-2.0-or-later. See [LICENSE](LICENSE).

## Credits

The packet format matches the one used by [OpenRGB](https://openrgb.org)'s EVision keyboard controller, by Adam Honse and contributors, also under GPL-2.0-or-later. The mode table and the zone layout of the Khaido were worked out on the keyboard itself and its manual.
