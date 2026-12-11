# systemd user service

The unit runs the daemon as the current user and reads
`~/src/intel_sensor_kit/config.local.json`.

## Install

```bash
mkdir -p ~/.config/systemd/user
cp ~/src/intel_sensor_kit/deploy/systemd/intel-sensor-kit.service \
  ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now intel-sensor-kit.service
```

Enable lingering so the service also starts at boot, before you log in:

```bash
loginctl enable-linger "$USER"
```

## Check

```bash
systemctl --user status intel-sensor-kit.service
journalctl --user -u intel-sensor-kit.service -f
curl -H "Authorization: Bearer <token>" http://127.0.0.1:8787/health
```

## Update or restart

```bash
systemctl --user restart intel-sensor-kit.service
```

The unit uses `Restart=on-failure`, so a crash is retried after 5 seconds.
Configuration errors exit with status `78`; bind/database/UDP startup failures
exit with `98`. The unit excludes both via `RestartPreventExitStatus=78 98`, so
systemd will not restart-loop for configuration or address problems.

## Notes

- The unit assumes the repository is at `~/src/intel_sensor_kit` and the
  virtualenv is at `.venv`. Adjust `WorkingDirectory` and `ExecStart` if the
  checkout lives elsewhere.
- `StateDirectory=intel_sensor_kit` creates
  `~/.local/state/intel_sensor_kit/` and grants write access even with
  `ProtectSystem=strict`. Point `db_path` in `config.local.json` at that
  directory so SQLite history stays out of the repository:
  `/home/<user>/.local/state/intel_sensor_kit/intel_sensor_kit.sqlite3`.
- Keep `ProtectKernelModules=yes` out of this user unit. On some systemd user
  managers it makes the service fail with `status=218/CAPABILITIES`
  (`Failed to drop capabilities: Operation not permitted`). The provided unit
  intentionally omits it.

## Uninstall

```bash
systemctl --user disable --now intel-sensor-kit.service
rm ~/.config/systemd/user/intel-sensor-kit.service
systemctl --user daemon-reload
```
