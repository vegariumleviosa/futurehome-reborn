#!/bin/bash
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
[[ $EUID -eq 0 && $# -eq 1 ]] || exit 1
case "$1" in backup|reboot|shutdown) ;; *) exit 1 ;; esac
exec 9>/run/futurehome-system-action.lock
flock -n 9 || { echo "Another action is running" >&2; exit 1; }
state=$(systemctl show futurehome-backup.service -p ActiveState --value)
case "$state" in
    inactive|failed) ;;
    *) echo "Backup active or state unknown; action rejected" >&2; exit 1 ;;
esac
# The backup's own script validates its configured USB UUID and free space.
case "$1" in
    backup)
        mountpoint -q /mnt/futurehome-storage || { echo "USB not mounted" >&2; exit 1; }
        systemctl --no-block start futurehome-backup.service ;;
    reboot|shutdown)
        # Also reject if a backup has already grabbed its own lock.
        exec 8>>/run/lock/futurehome-backup.lock
        flock -n 8 || { echo "Backup in progress" >&2; exit 1; }
        if [[ "$1" = reboot ]]; then
            systemctl --no-block reboot
        else
            systemctl --no-block poweroff
        fi ;;
esac
