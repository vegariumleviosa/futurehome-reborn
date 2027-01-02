# Disable or uninstall

Disable a Reborn component without deleting files:

```bash
sudo ./uninstall.sh ble
sudo ./uninstall.sh zigbee
sudo ./uninstall.sh camera
sudo ./uninstall.sh backup
sudo ./uninstall.sh system
```

Use only the component names you installed. Remove the corresponding BLE, Zigbee or system integration from HA's UI first if appropriate, then disable its service; do not remove the custom component while HA uses it. The script intentionally retains source, credentials, settings, backup media, and radio pairing. It does not remove the operating system, Docker containers, firmware or data. Backup pruning stops when the timer is disabled. On a failed/interrupted installation, inspect the listed locations in install.sh and manually remove only files you have verified belong to that installation, after exporting your config and stopping services. There is no destructive automatic cleanup or migration.
