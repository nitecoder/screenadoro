# Screenpeek Web

Open a browser, sign in and request a snapshot of the active local KDE Wayland
desktop. Screenpeek provides no remote input, audio or screenshot archive.

**Plain HTTP carries the password, session cookie and images unencrypted.**
Anyone able to read that traffic can reuse the credentials. Use a dedicated
password, restrict the firewall to trusted viewing devices and never forward
the port to the internet. No domain, certificate or browser trust setup is
needed.

## Install on CachyOS

Review the source and run in an interactive terminal on the laptop.

    sudo bash install.sh

Choose the laptop's LAN IPv4 address, port (default 18443), a unique password
(at least 16 characters) and optionally a trusted UFW source. Open the printed
address, for example `http://10.0.0.123:18443/`. Use the laptop's actual IP.

The installer uses pacman, creates a non-root screenpeekd account and installs
a systemd service. The only sudo grant is for the root-owned
`/usr/local/bin/screenpeek-capture` with no arguments. It obtains the active
seat0 session from logind, switches groups and UID, then starts the capture
backend as that desktop user. Neither the browser nor the configuration
selects an account. The backend checks for an active, local, unlocked Wayland
user session before requesting access and around frame acquisition.

## Sharing

On the first request, the person at the laptop approves sharing and selects
the display in KDE. Denying the prompt returns no screenshot. KDE may offer
one-time or persistent access. Each user's restore token stays under their
own state directory. A successful one-time grant works for that request.
KDE can ask again after account changes, revocation or expiry. Screenpeek
posts a notification and keeps the portal sharing indicator intact.

The desktop user can revoke access in KDE. Running `screenpeek forget` as
that user removes the local restore token. A later request can prompt again.
Optional `screenpeek enroll` requests persistent approval locally.

Sign-in requests the first screenshot. Refresh requests another. Auto-refresh
defaults off, pauses when hidden and switches off on authorization failure
or timeout. If sign-in finishes in a hidden tab, click Refresh when returning.
A failed refresh marks the prior image stale. Sign out clears the current tab.
Other tabs can retain their last image until the next request. Sessions expire
after 20 idle minutes or two hours total. Responses use no-store.

## Operations

    systemctl status screenpeekd --no-pager
    sudo journalctl -u screenpeekd -n 50 --no-pager
    sudo systemctl restart screenpeekd
    sudo systemctl disable --now screenpeekd

The installer preserves HTTP settings in /etc/screenpeek/control.json.
Migration from HTTPS retains the address and port, requests a new password,
removes the account selection and leaves old certificate files untouched.
Review the changed sudo grant before migration. To rotate the password,
stop the service, move control.json to root-only storage and rerun setup.

Before replacing managed files the installer saves them in a root-only
/var/backups/screenpeek.* directory. It checks the HTTP login page after
startup and attempts to restore files and service state on deployment failure.
Package, account and UFW changes remain. For interrupted installs inspect
the backup's state and mirrored paths, stop the service, restore previous
files and permissions, reload systemd and restore prior service state.
Protect and retire backups containing password verifiers.

To uninstall the service while retaining the standalone CLI and enrollment,
disable and stop it first, then remove the unit and sudo rule.

    sudo rm /etc/systemd/system/screenpeekd.service /etc/sudoers.d/screenpeekd
    sudo systemctl daemon-reload

Review /opt/screenpeekd, /etc/screenpeek, the helper, backups, service
account and UFW rule separately before removing any remaining files.

## Development checks

    python3 test_protocol.py
    python3 -m unittest -v
    python3 -m py_compile screenpeek.py screenpeekd.py web_ui.py screenpeek-capture
    bash -n install.sh

The offline tests use simulated identities, portals and images. The viewer
test requires Node or macOS JavaScriptCore. For an optional loopback browser
test with Chrome, Playwright and Uvicorn installed, run `python3 browser_smoke.py`.
See M2-checklist.md for live acceptance. M1-review.md describes the earlier
HTTPS baseline.
