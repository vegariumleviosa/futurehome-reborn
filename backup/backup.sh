#!/bin/bash
set -Eeuo pipefail
umask 077

USB="${BACKUP_MOUNT:-/mnt/futurehome-storage}"
DEST="$USB/backups"
EXPECTED_UUID="${BACKUP_UUID:?Configure BACKUP_UUID before running backups}"
KEEP="${BACKUP_KEEP:-7}"
[[ "$KEEP" =~ ^[1-9][0-9]*$ ]] || exit 1
STAMP=$(date -u +%Y%m%dT%H%M%SZ)

exec 9>/run/lock/futurehome-backup.lock
flock -n 9 || exit 1

echo "=== FUTUREHOME BACKUP ==="
echo "Start: $(date)"

if ! mountpoint -q "$USB"; then
    echo "ERROR: USB storage is not mounted!"
    exit 1
fi

ACTUAL_UUID=$(findmnt -n -o UUID --mountpoint "$USB")

if [ "$ACTUAL_UUID" != "$EXPECTED_UUID" ]; then
    echo "ERROR: Incorrect storage device!"
    exit 1
fi

AVAILABLE=$(df -Pk "$USB" | awk 'NR==2 {print $4}')

if [ "$AVAILABLE" -lt 1048576 ]; then
    echo "ERROR: Less than 1 GiB available!"
    exit 1
fi

mkdir -p "$DEST"
chmod 700 "$DEST"

FINAL="$DEST/backup-$STAMP"
test ! -e "$FINAL"

STAGE=$(mktemp -d "$DEST/.partial-XXXXXXXX")
HA_RUNNING=0
ZW_RUNNING=0

restore_containers() {
    local failed=0

    if [ "$ZW_RUNNING" = "1" ]; then
        if docker start zwave-js-ui; then
            ZW_RUNNING=0
        else
            failed=1
        fi
    fi

    if [ "$HA_RUNNING" = "1" ]; then
        if docker start homeassistant; then
            HA_RUNNING=0
        else
            failed=1
        fi
    fi

    return "$failed"
}

cleanup() {
    local rc=$?
    trap - EXIT
    set +e
    restore_containers || rc=1

    if [ -n "$STAGE" ] && [ -d "$STAGE" ]; then
        rm -rf -- "$STAGE"
    fi

    exit "$rc"
}

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "=== SAVING SYSTEM INFORMATION ==="

containers=(homeassistant)
if docker inspect zwave-js-ui >/dev/null 2>&1; then containers+=(zwave-js-ui); fi
docker inspect "${containers[@]}" \
    > "$STAGE/docker-inspect.json"

dpkg-query -W \
    -f='${binary:Package}\t${Version}\n' \
    > "$STAGE/packages.tsv"

echo "=== STOPPING CONTAINERS ==="

if [ "$(docker inspect -f '{{.State.Running}}' homeassistant)" = "true" ]; then
    HA_RUNNING=1
    docker stop -t 60 homeassistant
fi

if [[ "${#containers[@]}" -eq 2 ]] && [ "$(docker inspect -f '{{.State.Running}}' zwave-js-ui)" = "true" ]; then
    ZW_RUNNING=1
    docker stop -t 60 zwave-js-ui
fi

echo "=== CREATING BACKUP ==="

paths=(opt etc boot usr/local root)
# Preserve the Zigbee registry and pending-join marker, not only its symlink.
for path in var/lib/futurehome-zigbee var/lib/private/futurehome-zigbee; do
    if [[ -e "/$path" || -L "/$path" ]]; then paths+=("$path"); fi
done
tar --numeric-owner --acls --xattrs \
    -czf "$STAGE/config.tar.gz" \
    -C / \
    "${paths[@]}"

echo "=== RESTARTING CONTAINERS ==="

restore_containers

echo "=== VERIFYING BACKUP ==="

gzip -t "$STAGE/config.tar.gz"

(
    cd "$STAGE"

    sha256sum \
        config.tar.gz \
        docker-inspect.json \
        packages.tsv > SHA256SUMS

    sha256sum -c SHA256SUMS
)

mv -T -- "$STAGE" "$FINAL"
STAGE=""

sync -f "$DEST"

echo "=== PRUNING OLD BACKUPS ==="

mapfile -t BACKUPS < <(
    find "$DEST" -regextype posix-extended \
        -mindepth 1 -maxdepth 1 -type d \
        -regex '.*/backup-[0-9]{8}T[0-9]{6}Z' \
        | sort -r
)

for ((i=KEEP; i<${#BACKUPS[@]}; i++)); do
    echo "Removing: ${BACKUPS[$i]}"
    rm -rf -- "${BACKUPS[$i]}"
done

echo "=== BACKUP COMPLETE ==="
echo "Location: $FINAL"
du -sh "$FINAL"
echo "Finished: $(date)"
