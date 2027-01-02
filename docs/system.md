# Optional system monitor

The host service listens on 127.0.0.1:8769 and authenticates all requests with a randomly generated private bearer token. It runs as a dedicated user and only three narrowly scoped sudo commands are permitted. HA registers administrator-only services for backup, reboot and shutdown; the dashboard confirmations are UI safeguards, not an API security boundary.

On a clean supported Cube with a working USB backup service, run:

```bash
sudo ./install.sh system
```

The installer starts the system monitor to check its API; it does not invoke backup, reboot or shutdown. After restarting HA outside a backup window, add Futurehome Reborn from Settings > Devices & services. Use [dashboard.yaml](../system/dashboard.yaml) as an example for a new manual dashboard (Norwegian labels). Verify entity IDs in your HA registry, particularly Z-Wave. Make the dashboard admin-only. Backup service state can be inactive between runs; the timer should be active if automatic backup was enabled. Last result may be unknown after reboot.

Keep loopback services private. A compromised HA or host can access its credentials. Do not expose the API externally. Verify the backup drive and avoid power operations during backup or radio pairing. The script checks an active backup but cannot eliminate every scheduling race. Never test power actions remotely without physical recovery access.
