#!/usr/bin/env bash
# First installation of the isolated phone preview on Ubuntu.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
if (( EUID == 0 )); then echo "Run this as the regular Maestro user, without sudo."; exit 1; fi
command -v tailscale >/dev/null || { echo "Install and connect Tailscale first."; exit 1; }
systemctl --user show-environment >/dev/null
unit=maestro-preview.service
if [[ -e "$HOME/.config/systemd/user/$unit" ]]; then
    echo "Preview service already installed. Check with systemctl --user status $unit"
    exit 1
fi

check_route() {
    tailscale serve status --json | python3 -c '
import json,sys
state=json.load(sys.stdin) or {}
if "8443" in (state.get("TCP") or {}) or any(
    k.endswith(":8443") for group in ("Web","AllowFunnel") for k in (state.get(group) or {})
):
    sys.exit("Port 8443 is in use by Tailscale. No existing route will be replaced.")
'
}
check_route
python3 - <<'PY'
import socket
for port in (8787,8788,8790):
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        try:sock.bind(("127.0.0.1",port))
        except OSError:raise SystemExit(f"Local port {port} is busy. Stop the existing preview before continuing.")
PY
missing=()
for package in build-essential git cmake python3-venv libssl-dev; do
    if [[ $(dpkg-query -W -f='${Status}' "$package" 2>/dev/null || true) != "install ok installed" ]]; then
        missing+=("$package")
    fi
done
if (( ${#missing[@]} )); then
    echo "Ubuntu will ask to install the missing build packages."
    sudo apt-get install "${missing[@]}"
fi
python3 -m venv network/.venv
py=network/.venv/bin/python
"$py" -m pip install -r network/requirements.txt
"$py" -m network.build
"$py" -m unittest -q network.test_phone
MAESTRO_PHONE_SETUP=1 "$py" -m network.phone --install
"$py" - <<'PY'
from pathlib import Path
from network.phone import load,PORT
from http.client import HTTPConnection
import time
phone=load(Path.home()/".maestro-network"/"preview")
for _ in range(60):
    c=HTTPConnection("127.0.0.1",PORT,timeout=3)
    try:
        c.request("GET","/",headers={"Host":phone.host,"Tailscale-User-Login":phone.login})
        response=c.getresponse()
        if response.status==200 and b"login.js" in response.read():break
    except OSError: pass
    finally:c.close()
    time.sleep(.5)
else:raise SystemExit("Preview did not start. Check journalctl --user -u maestro-preview -n 30")
PY
check_route
echo "Setting up a private Tailscale Serve address. Follow any HTTPS setup link it displays."
sudo tailscale serve --bg --https=8443 http://127.0.0.1:8788
if [[ $(loginctl show-user "$(id -un)" -p Linger --value) != yes ]]; then
    echo 'To keep your user services running after SSH closes, run sudo loginctl enable-linger "$(id -un)"'
fi
"$py" -c 'from network.phone import load; from pathlib import Path; print("Open in Safari  https://"+load(Path.home()/".maestro-network"/"preview").host+"/")'
