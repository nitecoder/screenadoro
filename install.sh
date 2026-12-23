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
umask 077
cfg=/etc/screenpeek/control.json
cert=/etc/screenpeek/server.crt
key=/etc/screenpeek/server.key
unit=screenpeekd.service
files=("$cfg" "$cert" "$key" /opt/screenpeekd/{screenpeekd,web_ui}.py
       /usr/local/bin/{screenpeek,screenpeek-capture}
       /etc/sudoers.d/screenpeekd "/etc/systemd/system/$unit")
exec 9>/run/screenpeek-install.lock
flock -n 9 || { echo 'Another installation is running.' >&2; exit 1; }
for dir in /etc/screenpeek /opt/screenpeekd; do
    [[ ! -L $dir && ( ! -e $dir || -d $dir ) ]] || exit 1
done
existing=false
for file in "${files[@]}"; do
    [[ ! -L $file && ( ! -e $file || -f $file ) ]] || { echo "Unsafe path $file"; exit 1; }
    if [[ -e $file ]]; then echo "Existing file: $file"; existing=true; fi
done
if $existing; then
    echo 'Preserving existing configuration and TLS identity. Code, unit and helper policy will be replaced.'
    read -r -p 'Proceed with upgrade? [y/N] ' yn
    [[ $yn == [yY] ]] || exit 1
fi
read -r -p 'Install required system packages with pacman? [y/N] ' yn
[[ $yn == [yY] ]] || exit 1
pacman -S --needed python uvicorn python-gobject pipewire gst-plugin-pipewire gst-plugins-good gstreamer openssl sudo
/usr/bin/python -I -c 'import gi; gi.require_version("Gst","1.0"); from gi.repository import Gst; import uvicorn'
if [[ -e $cfg ]]; then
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

getent passwd screenpeekd >/dev/null || useradd --system --user-group --no-create-home --shell /usr/bin/nologin screenpeekd
[[ $(id -u screenpeekd) != 0 && $(id -gn screenpeekd) == screenpeekd ]] || exit 1

stage=$(mktemp -d /run/screenpeek.XXXXXXXX)
trap 'rm -rf -- "$stage"' EXIT
install -m 0600 screenpeekd.py web_ui.py screenpeek.py screenpeek-capture screenpeekd.service "$stage/"
/usr/bin/python -I -m py_compile "$stage/"*.py
sh -n "$stage/screenpeek-capture"
if [[ -e $cfg ]]; then
    cp "$cfg" "$stage/control.json"
else
    /usr/bin/python "$stage/screenpeekd.py" --init --bind "$bind" --port "$port" --capture-user "$user"
fi
if [[ -e $cert || -e $key ]]; then
    [[ -f $cert && -f $key ]] || { echo 'Incomplete TLS pair. Restore both files first.'; exit 1; }
    cp "$cert" "$key" "$stage/"
else
    read -r -p 'Path to existing trusted TLS full-chain PEM (blank to generate local certificate): ' provided_cert
    if [[ -n $provided_cert ]]; then
        read -r -p 'Path to its private key (PEM): ' provided_key
        [[ -f $provided_cert && -f $provided_key ]] || exit 1
        install -m 0600 -- "$provided_cert" "$stage/server.crt"
        install -m 0600 -- "$provided_key" "$stage/server.key"
    else
        read -r -p "DNS hostname for certificate [$(hostname -s)]: " host
        host=${host:-$(hostname -s)}
        [[ $host =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]*$ ]] || exit 1
        umask 077
        openssl req -x509 -newkey rsa:3072 -noenc -days 365 \
          -keyout "$stage/server.key" -out "$stage/server.crt" -subj "/CN=$host" \
          -addext "subjectAltName=DNS:$host,IP:$bind" \
          -addext 'basicConstraints=critical,CA:FALSE' \
          -addext 'extendedKeyUsage=serverAuth'
        echo 'Local certificate created. Browser trust must be established out of band.'
        echo 'Do not bypass browser certificate warnings.'
    fi
fi
openssl x509 -in "$stage/server.crt" -checkend 0 -noout
/usr/bin/python -I - "$stage" <<'PYTLS'
import json, ssl, sys
from pathlib import Path
stage = Path(sys.argv[1])
record = json.loads((stage / "control.json").read_text())["password"]
if len(bytes.fromhex(record["salt"])) != 16 or len(bytes.fromhex(record["hash"])) != 32:
    raise SystemExit("Invalid password verifier")
ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(
    stage / "server.crt", stage / "server.key", password=b"")
PYTLS
printf 'screenpeekd ALL=(%s) NOPASSWD: /usr/local/bin/screenpeek-capture ""\n' "$user" > "$stage/screenpeekd"
chmod 440 "$stage/screenpeekd"
visudo -cf "$stage/screenpeekd"
visudo -c
openssl x509 -in "$stage/server.crt" -noout -fingerprint -sha256 -ext subjectAltName
echo "Check the certificate name against the intended URL before continuing."
net=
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

    fi
else
    echo 'WARNING: no active UFW detected. Configure an equivalent trusted-LAN filter.'
    read -r -p 'Confirm an equivalent firewall is in place before starting [y/N]: ' yn
    [[ $yn == [yY] ]] || { echo 'Stopped before deployment.'; exit 0; }
fi
state=$(systemctl is-enabled "$unit" 2>/dev/null || true)
case "$state" in enabled|disabled|not-found|"") ;; *) echo "Unexpected service state: $state"; exit 1;; esac
running=false
if systemctl is-active --quiet "$unit"; then running=true; fi
read -r -p 'Deploy files and enable the HTTPS service now? [y/N] ' yn
[[ $yn == [yY] ]] || exit 1
mkdir -p /var/backups
backup=$(mktemp -d /var/backups/screenpeek.XXXXXXXX)
echo "Root-only recovery copy: $backup"
printf '%s\n' "enabled=$state" "running=$running" > "$backup/state"
for file in "${files[@]}"; do
    if [[ -e $file ]]; then cp -a --parents "$file" "$backup/"; fi
done
for dir in /etc/screenpeek /opt/screenpeekd; do
    if [[ -d $dir ]]; then stat -c '%u %g %a' "$dir" > "$backup/${dir##*/}.mode"; fi
done

rollback() {
    local rc=$? failed=0 file dir owner group mode
    trap - EXIT INT TERM
    set +e
    echo "Deployment failed. Restoring files from $backup" >&2
    systemctl stop "$unit" 2>/dev/null || echo "Check service state" >&2
    if [[ $state != enabled && -f /etc/systemd/system/$unit ]]; then
        systemctl disable "$unit" || failed=1
    fi
    for file in "${files[@]}"; do
        if [[ -f $backup$file ]]; then
            cp -a --remove-destination "$backup$file" "$file" || failed=1
        else
            rm -f -- "$file" || failed=1
        fi
    done
    for dir in /etc/screenpeek /opt/screenpeekd; do
        if [[ -f $backup/${dir##*/}.mode ]]; then
            read -r owner group mode < "$backup/${dir##*/}.mode"
            chown "$owner:$group" "$dir" && chmod "$mode" "$dir" || failed=1
        elif [[ -d $dir ]]; then
            rmdir "$dir" || failed=1
        fi
    done
    systemctl daemon-reload || failed=1
    if [[ $state == enabled ]]; then systemctl enable "$unit" || failed=1; fi
    if $running && (( ! failed )); then systemctl start "$unit" || failed=1; fi
    if (( failed )); then echo "Manual recovery needed. Check $backup" >&2; fi
    rm -rf -- "$stage"
    exit "$rc"
}

if [[ -n $net ]]; then
    ufw allow from "$net" to "$bind" port "$port" proto tcp comment 'Screenpeek HTTPS'
    echo 'Firewall changes are retained even if deployment fails. Review UFW separately.'
fi
trap rollback EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
if $running; then systemctl stop "$unit"; fi
install -d -o root -g screenpeekd -m 0750 /etc/screenpeek
install -d -o root -g root -m 0755 /opt/screenpeekd
install -o root -g root -m 0644 "$stage/screenpeekd.py" "$stage/web_ui.py" /opt/screenpeekd/
install -o root -g root -m 0755 "$stage/screenpeek.py" /usr/local/bin/screenpeek
install -o root -g root -m 0755 "$stage/screenpeek-capture" /usr/local/bin/screenpeek-capture
for file in "$cfg" "$cert" "$key"; do
    if [[ ! -e $file ]]; then install -o root -g screenpeekd -m 0640 "$stage/${file##*/}" "$file"; fi
    chown root:screenpeekd "$file"
    chmod 640 "$file"
done
install -o root -g root -m 0440 "$stage/screenpeekd" /etc/sudoers.d/screenpeekd
visudo -c
install -o root -g root -m 0644 "$stage/screenpeekd.service" "/etc/systemd/system/$unit"
systemctl daemon-reload
systemctl enable --now "$unit"
/usr/bin/python -I - "$bind" "$port" "$stage/server.crt" <<'PYREADY'
import http.client, ssl, sys, time
host, port, cert = sys.argv[1:]
from pathlib import Path
pem = Path(cert).read_text()
begin, end = "-----BEGIN CERTIFICATE-----", "-----END CERTIFICATE-----"
expected = ssl.PEM_cert_to_DER_cert(begin + pem.split(begin, 1)[1].split(end, 1)[0] + end)
# Pin the exact staged leaf for this local readiness check, including DNS-only certificates.
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
ctx.check_hostname = False
ctx.load_verify_locations(cadata=expected)
ctx.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
for attempt in range(10):
    conn = http.client.HTTPSConnection(host, int(port), context=ctx, timeout=1)
    try:
        conn.connect()
        if conn.sock.getpeercert(binary_form=True) != expected:
            raise SystemExit("Unexpected TLS identity")
        conn.request("GET", "/")
        response = conn.getresponse()
        if response.status == 200 and b'id="login"' in response.read(65536):
            break
    except (OSError, http.client.HTTPException):
        pass
    finally:
        conn.close()
    time.sleep(0.5)
else:
    raise SystemExit("HTTPS login page failed readiness check")
PYREADY
systemctl is-active "$unit"
trap - EXIT INT TERM
rm -rf -- "$stage"
echo "Enroll the desktop locally (as $user) using: /usr/local/bin/screenpeek enroll"
echo 'Existing valid enrollment can be reused. Authorize sharing in KDE and leave capture indications enabled.'
echo "Open https://$bind:$port/ or the matching certificate DNS name in a trusted browser."
