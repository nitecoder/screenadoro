# Screenpeek Web

Open a browser, sign in and request a snapshot of the active local KDE Wayland
desktop, send a message and review the last day in the browser timeline.
Screenpeek provides no remote keyboard or mouse input, audio or server-side image archive.

Screenpeek generates its own HTTPS certificate. No domain registration,
external certificate provider or separate enrollment step is needed. Restrict
the firewall to trusted devices and keep the port off the public internet.

## Install on CachyOS

Copy the single `screenpeek-<revision>.tar.gz` file to the laptop. In an
interactive terminal, extract it into a fresh directory and review the
installer before running it. Replace the example filename below with yours.

    archive=screenpeek-0123456789ab.tar.gz
    tar -xzf "$archive"
    cd "${archive%.tar.gz}"

If you already have a source checkout, run the same installer from its root.

The installer asks pacman to install only missing packages. Network access is
needed for downloads. No Git or Make installation is needed on the laptop.

    sudo bash install.sh

If pacman reports a version conflict, review its transaction and complete a
normal full CachyOS update before retrying. The installer never launches a
system upgrade. Keep GStreamer and its plugins at compatible versions.

Choose the HTTPS port (default 18443), a unique password (at least 16
characters) and optionally a trusted viewing device or network for UFW.
Fresh installations listen on all IPv4 interfaces so a DHCP address change
does not require reconfiguration. Limit access with a firewall, especially
when using the laptop away from home. The optional source IP is the viewer's
address.

Open the laptop's short hostname, for example `https://cachy:18443/`, or
`https://cachy.local:18443/` where mDNS works. The certificate does not
configure name resolution. Use a name your viewing device can resolve.
A numeric IP URL will fail the certificate name check.

**Before entering a password**, compare the SHA-256 certificate fingerprint
shown by the browser with the one printed in the trusted installer terminal.
Browsers may warn about the self-signed certificate. Only trust the verified
certificate on your viewing device. Stop if it differs. To display it again
on the laptop, run

    sudo openssl x509 -in /etc/screenpeek/server.crt -noout -fingerprint -sha256 -enddate

Keep the private key on the laptop. The generated certificate covers the
short hostname and its .local name for 365 days.

The installer uses pacman, creates a non-root screenpeekd account and installs
a systemd service. The sudo grant permits only the root-owned
`/usr/local/bin/screenpeek-capture` with either no arguments for capture or
the single literal argument `message`. The helper obtains the active
seat0 session from logind, switches groups and UID, then starts the capture
backend as that desktop user. Message text is passed through stdin. Neither the browser nor the configuration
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

Sign-in requests the first screenshot. After that, only **Refresh** requests
another. If sign-in finishes in a hidden tab, click Refresh when returning.
A failed refresh marks the prior image stale. Sign out clears the current tab.
Other tabs can retain their last image until the next request. Sessions expire
after 20 idle minutes or two hours total. Responses use no-store.

## Timeline and downloads

Every successful capture adds a thumbnail. Open it to inspect the original. **Download** saves
the latest image. **Download JPEG** in the preview saves that specific image.
Use **Download** on any timeline row to save that JPEG directly. Check
several screenshots and choose **Download ZIP** to save their original JPEGs
together. The viewer builds the ZIP locally. A single checked image downloads
as a JPEG. Downloads are ordinary files outside the cleanup policy.

The timeline uses IndexedDB in the viewing browser. Use the same browser
profile, hostname and port each time. The short name and .local name have
separate histories. Sign-out hides the timeline but leaves local data in the
profile. Use a trusted profile and let desktop users know images can be kept.
If browser storage is full or unavailable, the viewer warns you and live
downloads still work.

Unpinned screenshots and message events expire after 24 hours. The viewer
checks on opening, when the tab becomes visible and every minute while running.
A closed browser cannot run cleanup. **Pin** retains an image beyond 24 hours.
The Pinned filter shows only those images. Unpinning an expired image asks
before deleting it. Delete removes the saved copy. Clearing browser site data
removes all history, including pins. Browsers can also evict stored data.

## Desktop messages

In the header, choose a style, type up to 300 characters or pick a preset,
then click **Send**. Sending a message never requests a screenshot.
The active unlocked user receives it independently of capture permission.

- Gentle requests a transient KDE notification. Its appearance depends on
  desktop notification settings. There is no acknowledgment.
- Important and Grandpa Shark open dismissible dialogs for up to 90 seconds.
  Only the acknowledgment button counts as acknowledged. Closing or timing
  out is a separate outcome. KDE controls placement over fullscreen apps.

The installer adds missing PySide6, Qt SVG and Qt Wayland packages. Do not
send secrets. The timeline records sent text and outcomes. The server keeps
up to 32 receipt IDs, times and outcomes in memory per login. A lost session
can leave a message unconfirmed. One dialog may be outstanding at a time.
Messages are never queued for an offline desktop.

## Operations

    systemctl status screenpeekd --no-pager
    sudo journalctl -u screenpeekd -n 50 --no-pager
    sudo systemctl restart screenpeekd
    sudo systemctl disable --now screenpeekd

Upgrades keep the bind address, port, password verifier and TLS pair.
An existing fixed bind remains fixed. To migrate it, review firewall access,
back up control.json and set its `bind` to `0.0.0.0` before reinstalling.
Review any old IP-specific UFW rule separately. If the old certificate
lacks the .local name, renew it to use that name.
Older account and transport fields are removed. If you used the HTTP build,
rotate its password since it previously traveled in cleartext. To rotate,
stop the service, move control.json into root-only storage and rerun setup.

For renewal, stop the service, move **both** server.crt and server.key to
root-only storage and rerun setup. Verify the new fingerprint on each client.
A partial, expired, mismatched or incorrectly named pair stops the upgrade
before service replacement. Restore the old files if you cancel renewal.

Before replacing managed files the installer saves them in a root-only
/var/backups/screenpeek.* directory. It checks the HTTPS login page after
startup and attempts to restore files and service state on deployment failure.
Package, account and UFW changes remain. For interrupted installs inspect
the backup's state and mirrored paths, stop the service, restore previous
files and permissions, reload systemd and restore prior service state.
Protect and retire backups containing private keys and password verifiers.

To uninstall the service while retaining the standalone CLI and enrollment,
disable and stop it first, then remove the unit and sudo rule.

    sudo rm /etc/systemd/system/screenpeekd.service /etc/sudoers.d/screenpeekd
    sudo systemctl daemon-reload

Review /opt/screenpeekd, /etc/screenpeek, the helper, backups, service
account and UFW rule separately before removing any remaining files.

## Build a transfer archive

From the Git checkout on the development machine, run `make dist`. This
creates `dist/screenpeek-<revision>.tar.gz` from the current commit. Commit
any changes to the packaged files first. The archive contains this README,
the installer and the service files. Local settings, passwords, certificates,
screenshots, tests and Git history are excluded.

## Development checks

    python3 test_protocol.py
    python3 -m unittest -v
    python3 -m py_compile settings.py screenpeek.py screenpeekd.py web_ui.py screenpeek-capture
    bash -n install.sh

The offline tests require OpenSSL 3 and use simulated identities, portals and images. The viewer
test requires Node or macOS JavaScriptCore. For an optional loopback browser
test with Chrome, Playwright and Uvicorn installed, run `python3 browser_smoke.py`.
Run `python3 qt_smoke.py` with PySide6 installed for an offscreen dialog check.
See M2-checklist.md for live acceptance. M1-review.md describes the earlier
HTTPS baseline.
