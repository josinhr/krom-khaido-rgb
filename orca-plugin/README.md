# Krom Khaido RGB Notify

Orca plugin that flashes the keyboard when an agent changes state:

- **Finished:** runs `krom-rgb notify done`. Runs you cancel are ignored.
- **Waiting for an answer or permission:** runs `krom-rgb notify waiting`.

Colors and number of flashes are set in `[notify]`, in `~/.config/krom-rgb/config.toml`. It never interrupts the Voxtype dictation indicator.

```bash
orca-ide plugin install ./orca-plugin      # prints the fingerprint to approve
orca-ide plugin install ./orca-plugin --approve <fingerprint>
orca-ide plugin logs local.krom-rgb-notify
```

If `krom-rgb` is not in `~/.local/bin` or in your `PATH`, set `KROM_RGB_BIN`.
