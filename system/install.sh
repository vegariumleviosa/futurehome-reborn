#!/bin/bash
set -Eeuo pipefail
umask 077
cd "$(dirname "$0")"
[[ $EUID -eq 0 ]] || { echo "Run on the Cube as root"; exit 1; }
grep -qx 'BOARD=futurehome-cube-2v0-eu' /etc/armbian-release || { echo "Unsupported board"; exit 1; }
[[ $(uname -m) == aarch64 ]] || exit 1
CONFIG=/opt/homeassistant/config
for cmd in python3 docker systemctl sudo visudo useradd ss install; do
    command -v "$cmd" >/dev/null || { echo "Missing $cmd; nothing changed"; exit 1; }
done
test -d "$CONFIG/custom_components"
[[ $(docker inspect -f '{{.HostConfig.NetworkMode}}' homeassistant) == host ]] || {
    echo "Home Assistant is not using host networking; nothing changed"; exit 1;
}
[[ $(docker inspect -f '{{.State.Running}}' homeassistant) == true ]] || {
    echo "Home Assistant is not running; nothing changed"; exit 1;
}
[[ $(systemctl show futurehome-backup.service -p LoadState --value) == loaded ]] || {
    echo "Existing backup service is required"; exit 1;
}
case "$(systemctl show futurehome-backup.service -p ActiveState --value)" in
    inactive|failed) ;; *) echo "Wait for the backup to finish"; exit 1 ;;
esac
for path in /opt/futurehome-system /etc/futurehome-system.env /etc/systemd/system/futurehome-system.service /etc/sudoers.d/futurehome-system /usr/local/sbin/futurehome-system-action "$CONFIG/.futurehome_system_token" "$CONFIG/custom_components/futurehome_system"; do
    [[ ! -e "$path" && ! -L "$path" ]] || { echo "Already exists: $path; nothing changed"; exit 1; }
done
! getent passwd futurehome-system >/dev/null || { echo "User already exists; nothing changed"; exit 1; }
! getent group futurehome-system >/dev/null || { echo "Group already exists; nothing changed"; exit 1; }
[[ -z $(ss -H -ltn 'sport = :8769') ]] || { echo "Port 8769 already in use"; exit 1; }
visudo -cf sudoers >/dev/null
python3 - <<'PY'
import ast
from pathlib import Path
for f in Path(".").rglob("*.py"):
    ast.parse(f.read_text(), filename=str(f))
PY
rollback() {
    rc=$?
    if ((rc)); then
        echo "Installation failed; removing new integration files."
        systemctl disable --now futurehome-system.service >/dev/null 2>&1 || true
        rm -f /etc/systemd/system/futurehome-system.service /etc/sudoers.d/futurehome-system /etc/futurehome-system.env /usr/local/sbin/futurehome-system-action "$CONFIG/.futurehome_system_token"
        rm -rf /opt/futurehome-system "$CONFIG/custom_components/futurehome_system"
        userdel futurehome-system >/dev/null 2>&1 || true
        groupdel futurehome-system >/dev/null 2>&1 || true
        systemctl daemon-reload || true
    fi
}
trap rollback EXIT
useradd --system --user-group --no-create-home --shell /usr/sbin/nologin futurehome-system
install -d -m 755 /opt/futurehome-system
install -m 644 bridge.py /opt/futurehome-system/bridge.py
install -o root -g root -m 755 action.sh /usr/local/sbin/futurehome-system-action
install -o root -g root -m 440 sudoers /etc/sudoers.d/futurehome-system
visudo -c >/dev/null
install -m 644 futurehome-system.service /etc/systemd/system/futurehome-system.service
cp -r custom_components/futurehome_system "$CONFIG/custom_components/"
chmod -R u=rwX,go=rX "$CONFIG/custom_components/futurehome_system"
python3 - <<'PY'
import os
import secrets
from pathlib import Path
token = secrets.token_hex(32)
for path, value in [("/etc/futurehome-system.env", "FUTUREHOME_SYSTEM_TOKEN="+token+"\n"),
                    ("/opt/homeassistant/config/.futurehome_system_token", token+"\n")]:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(value)
PY
systemctl daemon-reload
systemctl enable --now futurehome-system.service
docker exec homeassistant test -r /config/.futurehome_system_token
python3 - <<'PY'
from pathlib import Path
import json, time, urllib.request, urllib.error
token = Path("/opt/homeassistant/config/.futurehome_system_token").read_text().strip()
url = "http://127.0.0.1:8769/status"
for _ in range(30):
    try:
        req = urllib.request.Request(url, headers={"Authorization": "Bearer "+token})
        with urllib.request.urlopen(req, timeout=4) as response:
            data = json.load(response)
        assert "cpu_usage" in data and "zigbee" in data
        break
    except (OSError, ValueError, AssertionError):
        time.sleep(1)
else:
    raise RuntimeError("System bridge did not respond")
try:
    urllib.request.urlopen(url, timeout=4)
except urllib.error.HTTPError as exc:
    assert exc.code == 401
else:
    raise RuntimeError("Authentication check failed")
print("Local authenticated API OK")
PY
# Check allowed commands without running any privileged action.
for action in backup reboot shutdown; do
    sudo -l -U futurehome-system /usr/local/sbin/futurehome-system-action "$action" >/dev/null
done
trap - EXIT
echo "INSTALLATION OK. Home Assistant has not been restarted."
echo "Next: docker restart homeassistant (when no backup is running)"
