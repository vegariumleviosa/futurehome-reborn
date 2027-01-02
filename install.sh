#!/usr/bin/env bash
set -euo pipefail
umask 077
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

usage() {
    cat <<'HELP'
Usage: sudo ./install.sh <ble|zigbee|camera|backup|system> [argument]
    ble       Existing Home Assistant container at /opt/homeassistant/config
    zigbee    Existing original EFR32MG12 firmware; no network reset
    camera    Argument: stable /dev/v4l/by-id/...-video-index0 path
    system    Optional host monitor and admin controls (starts local API)
    backup    Argument: UUID of already-mounted ext4 drive at /mnt/futurehome-storage
Installs and enables a selected service but does not start it (except system).
Designed for a fresh Futurehome Cube 2.0 EU Armbian installation only.
HELP
}
[[ ${1:-} != --help && $# -gt 0 ]] || { usage; exit 0; }
[[ $EUID -eq 0 ]] || { echo "Run as root" >&2; exit 1; }
grep -qx 'BOARD=futurehome-cube-2v0-eu' /etc/armbian-release || {
    echo "Unsupported board or missing Armbian board metadata" >&2; exit 1; }
[[ $(uname -m) == aarch64 ]] || exit 1
component=$1
arg=${2:-}
unit=/etc/systemd/system
config=/etc/futurehome-reborn
die() { echo "$*" >&2; exit 1; }
needed() { command -v "$1" >/dev/null || die "Missing dependency: $1"; }
absent() {
    for p in "$@"; do [[ ! -e "$p" && ! -L "$p" ]] || die "Refusing to overwrite $p"; done
}
put() { install -D -m "$1" "$2" "$3"; }
ha_check() {
    needed docker
    docker inspect homeassistant >/dev/null 2>&1 || die "Home Assistant container is required"
    [[ $(docker inspect -f '{{.HostConfig.NetworkMode}}' homeassistant) == host ]] || die "Host network mode required"
    docker inspect -f '{{range .Mounts}}{{if eq .Destination "/config"}}{{.Source}}{{end}}{{end}}' homeassistant | grep -qx /opt/homeassistant/config || die "Expected /opt/homeassistant/config bind mount"
}
new_env() {
    absent "$1"
    install -d -m 0700 "$config"
    install -m 0600 /dev/null "$1"
}
needed systemctl
case "$component" in
    ble)
        ha_check
        needed python3
        python3 -c 'import serial' || die "Install python3-serial"
        [[ -c /dev/ttyS0 ]] || die "BLE UART missing"
        if systemctl is-active --quiet futurehome-ble.service; then die "Legacy BLE service is active"; fi
        absent /opt/futurehome-ble "$unit/futurehome-ble-v2.service" /opt/homeassistant/config/custom_components/futurehome_ble /opt/homeassistant/config/.futurehome_ble_token
        install -d -m 0755 /opt/futurehome-ble
        put 0644 bluetooth/bridge.py /opt/futurehome-ble/bridge.py
        put 0644 bluetooth/bgapi.py /opt/futurehome-ble/bgapi.py
        python3 -c 'import secrets; print(secrets.token_urlsafe(48))' > /opt/futurehome-ble/rpc_token
        put 0600 /opt/futurehome-ble/rpc_token /opt/homeassistant/config/.futurehome_ble_token
        install -d -m 0755 /opt/homeassistant/config/custom_components
        cp -r homeassistant/custom_components/futurehome_ble /opt/homeassistant/config/custom_components/
        chmod -R a+rX /opt/homeassistant/config/custom_components/futurehome_ble
        service=futurehome-ble-v2.service
        ;;
    zigbee)
        ha_check
        needed python3; needed curl; needed gpiofind; needed gpioset; needed gpioget
        python3 -c 'import serial' || die "Install python3-serial"
        gpioset --version | grep -q 'v1\.' || die "libgpiod 1.x required by reset script"
        gpiofind 'EFR32MG12 nRESET [GPIO1_A0]' >/dev/null || die "Zigbee reset GPIO not found"
        shopt -s nullglob
        ports=(/dev/serial/by-id/*CP2102N*)
        [[ ${#ports[@]} == 1 ]] || die "Expected one CP2102N interface"
        absent /opt/futurehome-zigbee "$unit/futurehome-zigbee.service" "$unit/futurehome-zigbee.service.d" /usr/local/sbin/futurehome-zigbee-init.sh "$config/zigbee.env" /opt/homeassistant/config/custom_components/futurehome_zigbee /opt/homeassistant/config/.futurehome_zigbee_token /var/lib/futurehome-zigbee /var/lib/private/futurehome-zigbee
        install -d -m 0755 /opt/futurehome-zigbee
        put 0644 zigbee/bridge.py /opt/futurehome-zigbee/bridge.py
        put 0644 zigbee/danalock_support.py /opt/futurehome-zigbee/danalock_support.py
        put 0644 zigbee/pair.py /opt/futurehome-zigbee/pair.py
        put 0755 zigbee/init.sh /usr/local/sbin/futurehome-zigbee-init.sh
        put 0644 systemd/futurehome-zigbee.service.d/init.conf "$unit/futurehome-zigbee.service.d/init.conf"
        new_env "$config/zigbee.env"
        {
            printf 'ZIGBEE_WEBHOOK_ID='
            python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
            printf 'ZIGBEE_ADMIN_TOKEN='
            python3 -c 'import secrets; print(secrets.token_urlsafe(48))'
            printf 'AQARA_WEATHER_SLOTS=\nAQARA_BUTTON_ID=\nDANALOCK_EUI=\nDANALOCK_SLOT=\n'
        } > "$config/zigbee.env"
        sed -n 's/^ZIGBEE_ADMIN_TOKEN=//p' "$config/zigbee.env" > /opt/homeassistant/config/.futurehome_zigbee_token
        chmod 0600 /opt/homeassistant/config/.futurehome_zigbee_token
        install -d -m 0755 /opt/homeassistant/config/custom_components
        cp -r homeassistant/custom_components/futurehome_zigbee /opt/homeassistant/config/custom_components/
        chmod -R a+rX /opt/homeassistant/config/custom_components/futurehome_zigbee
        service=futurehome-zigbee.service
        ;;
    system)
        ha_check
        exec bash system/install.sh
        ;;
    camera)
        needed ustreamer
        [[ "$arg" =~ ^/dev/v4l/by-id/[A-Za-z0-9_.:-]+-video-index0$ && -c "$arg" ]] || die "Specify existing stable camera capture path"
        absent "$unit/futurehome-camera.service" "$config/camera.env"
        new_env "$config/camera.env"
        printf 'CAMERA_DEVICE=%s\n' "$arg" > "$config/camera.env"
        service=futurehome-camera.service
        ;;
    backup)
        ha_check
        [[ "$arg" =~ ^[0-9a-fA-F-]{36}$ ]] || die "Pass the UUID of your already-mounted ext4 USB drive"
        [[ "$(findmnt -n -o UUID --mountpoint /mnt/futurehome-storage)" == "$arg" ]] || die "Mount UUID mismatch"
        [[ "$(findmnt -n -o FSTYPE --mountpoint /mnt/futurehome-storage)" == ext4 ]] || die "Expected ext4 storage"
        absent "$unit/futurehome-backup.service" "$unit/futurehome-backup.timer" /usr/local/sbin/futurehome-backup.sh "$config/backup.env"
        new_env "$config/backup.env"
        printf 'BACKUP_UUID=%s\nBACKUP_KEEP=7\n' "$arg" > "$config/backup.env"
        put 0755 backup/backup.sh /usr/local/sbin/futurehome-backup.sh
        put 0644 systemd/futurehome-backup.timer "$unit/futurehome-backup.timer"
        service=futurehome-backup.service
        ;;
    *) usage; exit 1 ;;
esac
put 0644 "systemd/$service" "$unit/$service"
systemctl daemon-reload
if [[ "$component" == backup ]]; then
    systemctl enable futurehome-backup.timer
    echo "Installed. Inspect config, then start futurehome-backup.timer or run futurehome-backup.service."
else
    systemctl enable "$service"
    echo "Installed. Inspect config, then: sudo systemctl start $service"
fi
