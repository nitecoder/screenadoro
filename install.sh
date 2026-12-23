#!/usr/bin/env bash
# Interactive CachyOS installer. Review source before running as root.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
[[ $EUID -eq 0 ]] || { echo 'Run: sudo bash install.sh' >&2; exit 1; }
[[ -t 0 ]] || { echo 'An interactive terminal is required for setup.' >&2; exit 1; }
source /etc/os-release
[[ ${ID:-} == cachyos ]] || { echo 'This prototype supports CachyOS only.' >&2; exit 1; }
echo 'Screenpeek: authorized, indicated screenshots for KDE Plasma / Wayland.'
echo 'The capture backend retains local screen-sharing permission and revocation.'
pacman -Q plasma-workspace xdg-desktop-portal-kde >/dev/null || { echo 'KDE Plasma and its portal are required.' >&2; exit 1; }
read -r -p 'Install required system packages with pacman? [y/N] ' yn
[[ $yn == [yY] ]] || exit 1
pacman -S --needed python uvicorn python-gobject pipewire gst-plugin-pipewire gst-plugins-good gstreamer openssl sudo
/usr/bin/python -c 'import gi; gi.require_version("Gst","1.0"); from gi.repository import Gst; import uvicorn'
getent passwd screenpeekd >/dev/null || useradd --system --user-group --no-create-home --shell /usr/bin/nologin screenpeekd
[[ "$(id -u screenpeekd)" != 0 ]] || exit 1

install -d -o root -g screenpeekd -m 0750 /etc/screenpeek
install -d -o root -g root -m 0755 /opt/screenpeekd
cfg=/etc/screenpeek/control.json

if [[ -e $cfg ]]; then
    echo 'Existing configuration found. Upgrade retains password and bind address.'
    read -r -p 'Upgrade existing installation? [y/N] ' yn
    [[ $yn == [yY] ]] || exit 1
    mapfile -t values < <(/usr/bin/python -c 'import json; c=json.load(open("/etc/screenpeek/control.json")); print(c.get("capture_user","ulocal"));print(c["bind"]);print(c["port"])')
    user=${values[0]}; bind=${values[1]}; port=${values[2]}
else
    ip -4 -br address
    read -r -p 'Desktop user to enroll [ulocal]: ' user
    user=${user:-ulocal}
    read -r -p 'Laptop LAN IPv4 address to bind: ' bind
    read -r -p 'HTTPS port [18443]: ' port
    port=${port:-18443}
fi
[[ $user =~ ^[a-z_][a-z0-9_-]*$ && $user != root && $user != screenpeekd ]] || { echo 'Invalid desktop user'; exit 1; }
[[ $(id -u "$user") -ge 1000 ]] || { echo 'A standard desktop user is required.'; exit 1; }
/usr/bin/python - "$bind" "$port" <<'PYSET'
import ipaddress,sys
ip = ipaddress.IPv4Address(sys.argv[1])
if ip.is_unspecified or ip.is_multicast or not (ip.is_private or ip.is_loopback):
    raise SystemExit("Enter a private IPv4 or loopback address.")
if not 1024 <= int(sys.argv[2]) <= 65535:
    raise SystemExit("Use an unprivileged port (1024–65535).")
PYSET

# Stop only the old Screenpeek service if present before replacing its files.
if systemctl is-active --quiet screenpeekd.service; then systemctl stop screenpeekd.service; fi
install -o root -g root -m 0644 screenpeekd.py web_ui.py /opt/screenpeekd/
install -o root -g root -m 0755 screenpeek.py /usr/local/bin/screenpeek
install -o root -g root -m 0755 screenpeek-capture /usr/local/bin/screenpeek-capture
if [[ ! -e $cfg ]]; then
    /usr/bin/python /opt/screenpeekd/screenpeekd.py --init --bind "$bind" --port "$port" --capture-user "$user"
fi
chown root:screenpeekd "$cfg"; chmod 640 "$cfg"

# Preserve existing TLS identity across upgrades. Set it up once on fresh installation.
cert=/etc/screenpeek/server.crt
key=/etc/screenpeek/server.key
if [[ ! -e $cert && ! -e $key ]]; then
    read -r -p 'Path to existing trusted TLS full-chain PEM (blank to generate local certificate): ' provided_cert
    if [[ -n $provided_cert ]]; then
        read -r -p 'Path to its private key (PEM): ' provided_key
        [[ -f $provided_cert && -f $provided_key ]] || exit 1
        install -o root -g screenpeekd -m 0640 "$provided_cert" "$cert"
        install -o root -g screenpeekd -m 0640 "$provided_key" "$key"
    else
        read -r -p "DNS hostname for certificate [$(hostname -s)]: " host
        host=${host:-$(hostname -s)}
        [[ $host =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]*$ ]] || exit 1
        umask 077
        openssl req -x509 -newkey rsa:3072 -noenc -days 365 \
          -keyout "$key" -out "$cert" -subj "/CN=$host" \
          -addext "subjectAltName=DNS:$host,IP:$bind" \
          -addext 'basicConstraints=critical,CA:FALSE' \
          -addext 'extendedKeyUsage=serverAuth'
        echo 'Local certificate created. Browser trust must be established out of band.'
        echo 'Do not bypass browser certificate warnings.'
    fi
fi
[[ -f $cert && -f $key ]] || { echo 'Missing certificate or private key.'; exit 1; }
openssl x509 -in "$cert" -checkend 0 -noout
chown root:screenpeekd "$cert" "$key"; chmod 640 "$cert" "$key"

# Only the exact capture wrapper, only as the selected non-root desktop user.
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
printf 'screenpeekd ALL=(%s) NOPASSWD: /usr/local/bin/screenpeek-capture ""\n' "$user" > "$tmp"
chmod 440 "$tmp"
visudo -cf "$tmp"
install -o root -g root -m 0440 "$tmp" /etc/sudoers.d/screenpeekd
visudo -c
install -o root -g root -m 0644 screenpeekd.service /etc/systemd/system/screenpeekd.service
systemctl daemon-reload

echo "Certificate SHA-256 fingerprint:"
openssl x509 -in "$cert" -noout -fingerprint -sha256
echo "Screenpeek URL: https://$bind:$port/ (use the certificate DNS name if IP is not in SAN)"
if command -v ufw >/dev/null && LC_ALL=C ufw status | grep -q '^Status: active'; then
    echo 'UFW is active. Restrict access to a trusted workstation or LAN.'
    read -r -p 'Trusted source IP/CIDR (blank: do not change firewall): ' net
    if [[ -n $net ]]; then
        /usr/bin/python - "$net" <<'PYNET'
import ipaddress,sys
n=ipaddress.IPv4Network(sys.argv[1], strict=False)
if not n.is_private or n.prefixlen < 16:
    raise SystemExit("Use a specific private IPv4 subnet or workstation IP.")
PYNET
        ufw allow from "$net" to "$bind" port "$port" proto tcp comment 'Screenpeek HTTPS'
    fi
else
    echo 'WARNING: no active UFW detected. Configure an equivalent trusted-LAN filter.'
    read -r -p 'Confirm an equivalent firewall is in place before starting [y/N]: ' yn
    [[ $yn == [yY] ]] || { echo 'Installed but not started.'; exit 0; }
fi
systemctl enable --now screenpeekd.service
systemctl is-active screenpeekd.service
echo "Enroll the desktop locally (as $user) using: /usr/local/bin/screenpeek enroll"
echo 'Existing valid enrollment can be reused. Authorize sharing in KDE and leave capture indications enabled.'
echo "Then open https://$bind:$port/ in a trusted browser."
