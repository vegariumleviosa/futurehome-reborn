#!/usr/bin/env bash
set -euo pipefail
# Deliberately keep all configuration, credentials, source files, and backups.
# This disables a Reborn component without deleting data.
[[ $EUID == 0 ]] || { echo "Run as root"; exit 1; }
case "${1:-}" in
    ble) systemctl disable --now futurehome-ble-v2.service ;;
    zigbee) systemctl disable --now futurehome-zigbee.service ;;
    system) systemctl disable --now futurehome-system.service ;;
    camera) systemctl disable --now futurehome-camera.service ;;
    backup)
        systemctl disable --now futurehome-backup.timer
        if systemctl is-active --quiet futurehome-backup.service; then
            echo "Backup running; wait for it to finish before removing any files"
        fi ;;
    *) echo "Usage: sudo ./uninstall.sh <ble|zigbee|camera|backup|system>"; exit 1 ;;
esac
echo "Service disabled. Files and credentials retained intentionally; see docs/uninstall.md."
