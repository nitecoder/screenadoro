#!/usr/bin/env bash
# Interactive CachyOS installer. Run with sudo from the release directory.
set -euo pipefail

unit=screenadorod.service
config_dir=/etc/screenadoro
app_dir=/opt/screenadorod
unit_dir=/etc/systemd/system
legacy_unit=screenpeekd.service
legacy_config=/etc/screenpeek
legacy_app=/opt/screenpeekd
migrating=false
web_files=(login.html viewer.html style.css login.js viewer.js history.js timeline.js)
files=(
    "$config_dir"/{control.json,server.crt,server.key,timeline.key}
    "$app_dir"/{screenadorod,settings}.py
    /usr/local/bin/{screenadoro,screenadoro-capture}
    /etc/sudoers.d/screenadorod "$unit_dir/$unit"
)

for asset in "${web_files[@]}"; do files+=("$app_dir/web/$asset"); done

die() { echo "$*" >&2; exit 1; }

confirm() {
    local answer
    read -r -p "$1 [y/N] " answer
    [[ $answer == [yY] ]] || die 'Cancelled.'
}

# Keep successful checks silent, but retain diagnostics on failure.
quiet_check() {
    local output
    if ! output=$("$@" 2>&1); then
        printf '%s\n' "$output" >&2
        return 1
    fi
}

check_sudoers() {
    quiet_check visudo -c || die 'The system sudoers check failed. Correct the reported file and retry.'
}

welcome() {
    echo '=== ScreenaDoro installer ==='
    echo 'This will install or update the ScreenaDoro HTTPS service on this laptop.'
    confirm 'Continue?'
}

# Include the previous release in the same recovery copy and rollback transaction.
detect_previous_release() {
    local old_unit=$unit_dir/$legacy_unit asset
    if [[ ! -e $old_unit ]]; then
        if [[ ! -f $config_dir/control.json && -f $legacy_config/control.json ]]; then
            die 'Previous configuration found without its service. Check the old installation before continuing.'
        fi
        return 0
    fi
    [[ ! -e $config_dir/control.json && ! -e $unit_dir/$unit ]] ||
        die 'Both services are installed. Resolve the conflict before upgrading.'
    [[ -f $legacy_config/control.json && -f $legacy_config/server.crt &&
       -f $legacy_config/server.key && -f $legacy_app/screenpeekd.py ]] &&
        grep -Fqx 'ExecStart=/usr/bin/python /opt/screenpeekd/screenpeekd.py' "$old_unit" ||
        die 'Unrecognized or incomplete previous installation. Check the previous service and configuration.'
    legacy_files=(
        "$legacy_config"/{control.json,server.crt,server.key,timeline.key}
        "$legacy_app"/{screenpeekd,settings,web_ui}.py "$legacy_app/timeline.js"
        /usr/local/bin/{screenpeek,screenpeek-capture}
        /etc/sudoers.d/screenpeekd "$old_unit"
    )
    for asset in "${web_files[@]}"; do legacy_files+=("$legacy_app/web/$asset"); done
    files+=("${legacy_files[@]}")
    directories+=("$legacy_config" "$legacy_app" "$legacy_app/web")
    migrating=true
}

preflight() {
    local file dir existing=false
    # shellcheck source=/dev/null
    source /etc/os-release
    [[ ${ID:-} == cachyos ]] || die 'This installer supports CachyOS only.'
    pacman -Q plasma-workspace xdg-desktop-portal-kde >/dev/null || die 'KDE Plasma and its portal are required.'
    if command -v visudo >/dev/null; then check_sudoers; fi
    exec 9>/run/screenadoro-install.lock
    flock -n 9 || die 'Another installation is running.'

    directories=("$config_dir" "$app_dir" "$app_dir/web")
    detect_previous_release
    for dir in "${directories[@]}"; do
        [[ ! -L $dir && ( ! -e $dir || -d $dir ) ]] || die "Unsafe path $dir"
        if [[ -d $dir ]]; then
            [[ $(stat -c %u "$dir") == 0 ]] && (( (8#$(stat -c %a "$dir") & 0022) == 0 )) ||
                die "Expected a root-owned directory without group or other write access: $dir"
        fi
    done
    for file in "${files[@]}"; do
        [[ ! -L $file && ( ! -e $file || -f $file ) ]] || die "Unsafe path $file"
        if [[ -e $file ]]; then
            echo "Existing file: $file"
            existing=true
        fi
    done
    if $migrating; then
        confirm 'Replace Screenpeek with ScreenaDoro and transfer its settings, certificate and timeline key?'
    elif $existing; then
        confirm 'Upgrade ScreenaDoro and replace the installed code, service and helper policy?'
    fi
}

install_missing_packages() {
    local package
    local -a required=(
        python uvicorn python-gobject pipewire gstreamer gst-plugin-pipewire
        gst-plugins-base gst-plugins-good sudo openssl curl pyside6 qt6-svg qt6-wayland
    )
    local -a missing=()

    # --needed alone can upgrade individual members of a version-locked stack.
    for package in "${required[@]}"; do
        if ! pacman -Qq "$package" >/dev/null 2>&1; then
            missing+=("$package")
        fi
    done
    if (( ${#missing[@]} == 0 )); then return; fi

    echo "Missing packages: ${missing[*]}"
    confirm 'Install these packages with pacman?'
    if ! pacman -S --needed "${missing[@]}"; then
        die 'Package installation failed. For version conflicts, complete a full CachyOS update before retrying.'
    fi
}

dependencies() {
    install_missing_packages
    /usr/bin/python -I - <<'PY'
import gi, uvicorn
gi.require_version("Gst", "1.0")
from gi.repository import Gst
from PySide6 import QtWidgets, QtSvgWidgets
PY
    if ! getent passwd screenadorod >/dev/null; then
        local nologin
        nologin=$(command -v nologin) || die 'Missing nologin.'
        useradd --system --user-group --no-create-home --shell "$nologin" screenadorod
    fi
    check_account
}

check_account() {
    /usr/bin/python -I - <<'PY'
import grp, os, pwd
user = pwd.getpwnam("screenadorod")
group = grp.getgrnam("screenadorod")
if not (
    0 < user.pw_uid < 1000
    and user.pw_shell in ("/usr/bin/nologin", "/usr/sbin/nologin", "/sbin/nologin", "/bin/false", "/usr/bin/false")
    and user.pw_gid == group.gr_gid != 0
    and set(os.getgrouplist(user.pw_name, user.pw_gid)) == {user.pw_gid}
    and set(group.gr_mem) <= {user.pw_name}
    and not any(p.pw_name != user.pw_name and
                (p.pw_gid == user.pw_gid or p.pw_uid == user.pw_uid) for p in pwd.getpwall())
):
    raise SystemExit("Expected an isolated screenadorod system account, private group and disabled login.")
PY
}

prepare_tls() {
    local cert=$stage/server.crt key=$stage/server.key
    if [[ -e $config_dir/server.crt || -e $config_dir/server.key ]]; then
        [[ -f $config_dir/server.crt && -f $config_dir/server.key ]] || die 'Restore the missing TLS file before upgrading.'
        cp "$config_dir"/server.{crt,key} "$stage/"
    else
        [[ $host =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]*$ ]] || die 'Invalid hostname.'
        quiet_check openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 \
            -noenc -sha256 -days 365 -keyout "$key" -out "$cert" -subj "/CN=$host" \
            -addext "subjectAltName=DNS:$host,DNS:$host.local" \
            -addext 'basicConstraints=critical,CA:FALSE' -addext 'extendedKeyUsage=serverAuth'
    fi
    # Older certificates may cover only the short name and a previous IP.
    quiet_check openssl verify -trusted "$cert" -partial_chain -purpose sslserver -verify_hostname "$host" "$cert"
    python3 -I - "$cert" "$key" <<'PY'
import ssl, sys
context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
context.load_cert_chain(sys.argv[1], sys.argv[2], password=b"")
PY
}

prepare_history_key() {
    if [[ -f $config_dir/timeline.key ]]; then
        cp "$config_dir/timeline.key" "$stage/"
    elif [[ -f $app_dir/web/history.js ]]; then
        die 'Restore the missing timeline.key before upgrading to keep access to saved history.'
    else
        openssl rand -out "$stage/timeline.key" 32
    fi
    [[ $(wc -c < "$stage/timeline.key") -eq 32 ]] || die 'Restore the damaged timeline key before upgrading.'
}

stage_configuration() {
    local config_dir=$1 app_dir=$2 address
    address=$(python3 -I "$stage/settings.py" "$config_dir/control.json")
    read -r bind port <<< "$address"
    prepare_tls
    prepare_history_key
}

prepare_files() {
    mkdir "$stage/web"
    install -m 0600 "${web_files[@]/#/web/}" "$stage/web/"
    install -m 0600 firewall.py screenadorod.py settings.py screenadoro.py screenadoro-capture "$unit" "$stage/"
    /usr/bin/python -I -m py_compile "$stage/"*.py "$stage/screenadoro-capture"
    host=$(uname -n)
    host=${host%%.*}
    if $migrating; then
        stage_configuration "$legacy_config" "$legacy_app"
    else
        stage_configuration "$config_dir" "$app_dir"
    fi

    printf 'screenadorod ALL=(root) NOPASSWD: /usr/local/bin/screenadoro-capture "", /usr/local/bin/screenadoro-capture message\n' > "$stage/screenadorod"
    chmod 440 "$stage/screenadorod"
    quiet_check visudo -cf "$stage/screenadorod"
}

save_installation() {
    local file dir
    state=$(systemctl is-enabled "$unit" 2>/dev/null || true)
    case "$state" in
        enabled|disabled|not-found|"") ;;
        *) die "Unexpected service state: $state" ;;
    esac
    running=false
    if systemctl is-active --quiet "$unit"; then running=true; fi
    mkdir -p /var/backups
    backup=$(mktemp -d /var/backups/screenadoro.XXXXXXXX)
    echo "Root-only recovery copy: $backup"
    printf '%s\n' "enabled=$state" "running=$running" > "$backup/state"
    if $migrating; then
        legacy_state=$(systemctl is-enabled "$legacy_unit" 2>/dev/null || true)
        case "$legacy_state" in
            enabled|disabled) ;;
            *) die "Unexpected previous service state: $legacy_state" ;;
        esac
        legacy_running=false
        if systemctl is-active --quiet "$legacy_unit"; then legacy_running=true; fi
        echo "previous=$legacy_unit enabled=$legacy_state running=$legacy_running" >> "$backup/state"
    fi
    for file in "${files[@]}"; do
        if [[ -e $file ]]; then cp -a --parents "$file" "$backup/"; fi
    done
    for dir in "$config_dir" "$app_dir" "$app_dir/web"; do
        if [[ -d $dir ]]; then stat -c '%u %g %a' "$dir" > "$backup/${dir##*/}.mode"; fi
    done
}

rollback() {
    local rc=$? failed=0 file dir owner group mode
    trap - EXIT INT TERM
    set +e
    echo "Deployment failed. Restoring files from $backup" >&2
    if [[ -f $stage/firewall.started ]]; then
        /usr/bin/python -I "$stage/firewall.py" rollback || failed=1
    fi
    systemctl stop "$unit" 2>/dev/null || echo "Check service state" >&2
    if [[ $state != enabled && -f $unit_dir/$unit ]]; then
        systemctl disable "$unit" || failed=1
    fi
    for file in "${files[@]}"; do
        if [[ -f $backup$file ]]; then
            cp -a --remove-destination "$backup$file" "$file" || failed=1
        else
            rm -f -- "$file" || failed=1
        fi
    done
    for dir in "$config_dir" "$app_dir/web" "$app_dir"; do
        if [[ -f $backup/${dir##*/}.mode ]]; then
            read -r owner group mode < "$backup/${dir##*/}.mode"
            chown "$owner:$group" "$dir" && chmod "$mode" "$dir" || failed=1
        elif [[ -d $dir ]]; then
            rmdir "$dir" || failed=1
        fi
    done
    systemctl daemon-reload || failed=1
    if [[ $state == enabled ]]; then systemctl enable "$unit" || failed=1; fi
    if $running && (( ! failed )); then
        systemctl reset-failed "$unit" || true
        systemctl start "$unit" || failed=1
    fi
    if $migrating; then
        if [[ $legacy_state == enabled ]]; then systemctl enable "$legacy_unit" || failed=1; fi
        if $legacy_running && (( ! failed )); then systemctl start "$legacy_unit" || failed=1; fi
    fi
    if (( failed )); then echo "Manual recovery needed. Check $backup" >&2; fi
    rm -rf -- "$stage"
    exit "$rc"
}

deploy() {
    local file
    trap rollback EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    if $running; then systemctl stop "$unit"; fi
    if $migrating; then
        systemctl disable --now "$legacy_unit"
        # Only remove known files already saved by save_installation.
        for file in "${legacy_files[@]}"; do
            if [[ -f $backup$file ]]; then rm -f -- "$file"; fi
        done
    fi

    install -d -o root -g screenadorod -m 0750 "$config_dir"
    install -d -o root -g root -m 0755 "$app_dir"
    install -o root -g screenadorod -m 0640 "$stage"/{control.json,server.crt,server.key,timeline.key} "$config_dir/"
    install -o root -g root -m 0644 "$stage"/{screenadorod,settings}.py "$app_dir/"
    install -d -o root -g root -m 0755 "$app_dir/web"
    install -o root -g root -m 0644 "$stage"/web/* "$app_dir/web/"
    install -o root -g root -m 0755 "$stage/screenadoro.py" /usr/local/bin/screenadoro
    install -o root -g root -m 0755 "$stage/screenadoro-capture" /usr/local/bin/screenadoro-capture
    install -o root -g root -m 0440 "$stage/screenadorod" /etc/sudoers.d/screenadorod
    check_sudoers
    install -o root -g root -m 0644 "$stage/$unit" "$unit_dir/$unit"
    systemctl daemon-reload
    systemctl enable --now "$unit"
}

check_service() {
    # Verify TLS locally without depending on DNS or mDNS during installation.
    local target=$bind
    if [[ $bind == 0.0.0.0 ]]; then target=127.0.0.1; fi
    for _ in {1..10}; do
        if curl -q --noproxy '*' --silent --fail --max-time 2 --cacert "$stage/server.crt" \
            --resolve "$host:$port:$target" "https://$host:$port/" | grep -q 'id="login"'; then
            systemctl is-active "$unit"
            return
        fi
        sleep 0.5
    done
    die 'HTTPS login page failed readiness check.'
}

main() {
    cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
    [[ $EUID == 0 && -t 0 ]] || die 'Run sudo bash install.sh in a terminal.'
    welcome
    umask 077
    preflight
    dependencies
    stage=$(mktemp -d /run/screenadoro.XXXXXXXX)
    trap 'rm -rf -- "$stage"' EXIT
    prepare_files
    if [[ $bind == 0.0.0.0 ]]; then
        echo 'Listening on all IPv4 interfaces. Restrict access to trusted devices with the firewall.'
    else
        echo "Keeping the existing listener on $bind."
    fi
    /usr/bin/python -I "$stage/firewall.py" plan "$bind" "$port"
    confirm "Deploy ScreenaDoro at https://$host:$port/ and enable the service?"
    save_installation
    deploy
    check_service
    /usr/bin/python -I "$stage/firewall.py" apply
    trap - INT TERM
    trap 'rm -rf -- "$stage"' EXIT
    echo "ScreenaDoro is running at https://$host:$port/"
    if openssl verify -trusted "$stage/server.crt" -partial_chain -verify_hostname "$host.local" \
            "$stage/server.crt" >/dev/null 2>&1; then
        echo "With mDNS you can also use https://$host.local:$port/"
    fi
    echo 'Before signing in, compare the browser certificate with this fingerprint:'
    openssl x509 -in "$stage/server.crt" -noout -fingerprint -sha256
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then main; fi
