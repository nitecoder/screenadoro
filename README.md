# ScreenaDoro

Open a browser, sign in and request a snapshot of the active local KDE Wayland
desktop, send a message and review the last day in the browser timeline.
ScreenaDoro provides no remote keyboard or mouse input, audio or server-side image archive.

ScreenaDoro generates its own HTTPS certificate. No domain registration,
external certificate provider or separate enrollment step is needed. Restrict
the firewall to trusted devices and keep the port off the public internet.

## Upgrading from Screenpeek

Close old browser tabs and run the new installer as described below. It asks
before replacing a recognized installation. It backs up the old files, stops
and disables the previous service, then installs `screenadorod.service` with
a dedicated account. The HTTPS port, address, password verifier, certificate
and existing timeline key carry over. A failed deployment attempts to restore
the previous files and service state. The former system account is left in
place without the old sudo rule.

Sign in again using the same browser profile and URL to access existing
history and pins. The old database name is retained for those profiles.
On first desktop use, ScreenaDoro moves that user's existing restore token
to its own state directory. KDE can still request approval. The CLI commands
are now `screenadoro enroll`, `screenadoro capture` and `screenadoro forget`.

## Install on CachyOS

Copy the single `screenadoro-<revision>.tar.gz` file to the laptop. In an
interactive terminal, extract it into a fresh directory and review the
installer before running it. Replace the example filename below with yours.

    archive=screenadoro-0123456789ab.tar.gz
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
characters) and review the optional LAN firewall rule below.
Fresh installations listen on all IPv4 interfaces so a DHCP address change
does not require reconfiguration. Limit access with a firewall, especially
when using the laptop away from home. Use a unique, randomly generated password.

Open the laptop's short hostname, for example `https://cachy:18443/`, or
`https://cachy.local:18443/` where mDNS works. The certificate does not
configure name resolution. Use a name your viewing device can resolve.
A numeric IP URL will fail the certificate name check.

**Before entering a password**, compare the SHA-256 certificate fingerprint
shown by the browser with the one printed in the trusted installer terminal.
Browsers may warn about the self-signed certificate. Only trust the verified
certificate on your viewing device. Stop if it differs. To display it again
on the laptop, run

    sudo openssl x509 -in /etc/screenadoro/server.crt -noout -fingerprint -sha256 -enddate

Keep the private key on the laptop. The generated certificate covers the
short hostname and its .local name for 365 days.

The installer uses pacman, creates a non-root screenadorod account and installs
a systemd service. The sudo grant permits only the root-owned
`/usr/local/bin/screenadoro-capture` with either no arguments for capture or
the single literal argument `message`. The helper obtains the active
seat0 session from logind, switches groups and UID, then starts the capture
backend as that desktop user. Message text is passed through stdin. Neither the browser nor the configuration
selects an account. The backend checks for an active, local, unlocked Wayland
user session before requesting access and around frame acquisition.

## LAN firewall and Tailscale

With active UFW, setup detects connected private IPv4 networks on physical
interfaces. Select an interface if prompted. For example, setup might propose

    ufw allow in on wlan0 from 192.168.1.0/24 to any port 18443 proto tcp comment 'ScreenaDoro LAN'

Enter **y** to approve, a narrower source IP or subnet to revise the proposal,
or **Enter** to leave existing rules alone. For example, enter the viewing
device's address `192.168.1.20` and confirm the revised rule. The source must
be within the selected LAN, /16 or narrower. Check the network before accepting.
The same subnet can occur on another Wi-Fi network. The rule survives reboot.

Setup applies the rule only after local HTTPS responds. It asks before replacing
a previous managed rule, including earlier labels with the old spelling or
capitalization. An identical rule keeps its existing label. Earlier
`Screenpeek HTTPS` rules or
manually added rules may still allow broader access. Review them separately.
Setup leaves inactive or absent UFW alone. Skipping the rule does not close
existing access. With no firewall, the default listener can be widely reachable.

### Verify after installation

On the laptop, adjust the example port if needed.

    ip -4 -brief addr
    sudo ss -lntp 'sport = :18443'
    sudo ufw status verbose
    sudo ufw status numbered
    sudo ufw show added

Check for active UFW, a deny-incoming default, the intended interface and
source, and TCP port 18443. Check earlier rules and any broader allows too.
From an allowed device, open the verified HTTPS hostname. Confirm a device
outside the allowed range cannot connect. To remove a rule manually, check
its current number immediately before running `sudo ufw delete NUMBER`.
Numbers change after deletion.

### Tailscale

The interface-specific rule does not open tailscale0. LAN and Tailscale can
coexist, but LAN clients can reach ScreenaDoro independently of tailnet grants.
For private [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve)
access only, skip the LAN rule, remove old allows, set `bind` to `127.0.0.1`
in /etc/screenadoro/control.json and restart screenadorod. Verify the loopback
listener with ss. Configure Serve separately with an HTTPS backend, restrict
tailnet access to approved devices and verify login and capture through the
proxy. Do not forward the port on the router or use Funnel.

### Login throttling

After two incorrect passwords from one client, retries back off for 2, 4, 8,
16 and then 30 seconds. A successful login or five minutes without a failed
check resets that client's penalty. All clients share five initial password
checks and regain one every two seconds, limiting guesses across many IPs.
Rejected retries do not extend the delay. Clients behind the same proxy can
share one penalty. Forwarded client headers are ignored. Sustained heavy
traffic can still delay legitimate logins. Existing sessions remain usable.

## Sharing

On the first request, the person at the laptop approves sharing and selects
the display in KDE. Denying the prompt returns no screenshot. KDE may offer
one-time or persistent access. Each user's restore token stays under their
own state directory. A successful one-time grant works for that request.
KDE can ask again after account changes, revocation or expiry. ScreenaDoro
posts a notification and keeps the portal sharing indicator intact.

The desktop user can revoke access in KDE. Running `screenadoro forget` as
that user removes the local restore token. A later request can prompt again.
Optional `screenadoro enroll` requests persistent approval locally.

Sign-in requests the first screenshot. After that, only **Refresh** requests
another. If sign-in finishes in a hidden tab, click Refresh when returning.
A failed refresh marks the prior image stale. Signing out clears the viewer
and signals other tabs on the same origin to sign out. Sessions expire after
20 idle minutes or two hours total. The viewer checks expiration when it
becomes visible and when its session is due to expire. These checks and receipt
polling do not extend the session or request a screenshot. Background tabs may
be suspended until reopened. Responses use no-store.

## Timeline and downloads

Every successful capture adds a thumbnail. Open it to inspect the original. **Download** saves
the latest image. **Download JPEG** in the preview saves that specific image.
Use **Download** on any timeline row to save that JPEG directly. Check
several screenshots and choose **Download ZIP** to save their original JPEGs
together. The viewer builds the ZIP locally. A single checked image downloads
as a JPEG. Downloads are ordinary files outside the cleanup policy.

The timeline uses IndexedDB in the viewing browser. Use the same browser
profile, hostname and port each time. The short name and .local name have
separate histories. Sign-out preserves the history and pins. Use a trusted
profile and let desktop users know images can be kept.

The browser encrypts JPEGs, thumbnails and message text with Web Crypto
(AES-256-GCM) before saving them. Event types, times, pin status and receipt
identifiers remain visible in local storage. Authenticated tabs receive a
shared key over HTTPS and hold it in memory. Anyone who can sign in using
that browser profile can read the saved history. Encryption cannot protect
a running, unlocked viewer from someone using the same browser.

Close older tabs before upgrading. At the next sign-in on each browser
origin the viewer converts old records one at a time. Previously saved
plaintext may remain on disk until conversion completes or in old backups.
Keep `/etc/screenadoro/timeline.key` in a protected backup. Losing this file
makes encrypted history unreadable. Keep it across password and certificate
changes. Exported JPEG and ZIP files are unencrypted.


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

    systemctl status screenadorod --no-pager
    sudo journalctl -u screenadorod -n 50 --no-pager
    sudo systemctl restart screenadorod
    sudo systemctl disable --now screenadorod

Upgrades keep the bind address, port, password verifier and TLS pair.
An existing fixed bind remains fixed. To migrate it, review firewall access,
back up control.json and set its `bind` to `0.0.0.0` before reinstalling.
Review any old IP-specific UFW rule separately. If the old certificate
lacks the .local name, renew it to use that name.
To rotate the password,
stop the service, move control.json into root-only storage and rerun setup.

For renewal, stop the service, move **both** server.crt and server.key to
root-only storage and rerun setup. Verify the new fingerprint on each client.
A partial, expired, mismatched or incorrectly named pair stops the upgrade
before service replacement. Restore the old files if you cancel renewal.

Before replacing managed files the installer saves them in a root-only
/var/backups/screenadoro.* directory. It checks the HTTPS login page after
startup and attempts to restore files and service state on deployment failure.
Rollback also attempts to undo this installation’s UFW changes. Packages and
service account changes remain. For interrupted installs inspect UFW and
the backup's state and mirrored paths, stop the service, restore previous
files and permissions, reload systemd and restore prior service state.
Protect and retire backups containing TLS and timeline keys and password verifiers.

To uninstall the service while retaining the standalone CLI and enrollment,
disable and stop it first, then remove the unit and sudo rule.

    sudo rm /etc/systemd/system/screenadorod.service /etc/sudoers.d/screenadorod
    sudo systemctl daemon-reload

Review /opt/screenadorod, /etc/screenadoro, the helper, backups, service
account and UFW rule separately before removing any remaining files.

## Build a transfer archive

From the Git checkout on the development machine, run `make dist`. This
creates `dist/screenadoro-<revision>.tar.gz` from the current commit. Commit
any changes to the packaged files first. The archive contains this README,
the installer and the service files. Local settings, passwords, certificates,
screenshots, tests and Git history are excluded.

## Development checks

    python3 test_protocol.py
    python3 -m unittest -v
    python3 -m py_compile settings.py screenadoro.py screenadorod.py firewall.py screenadoro-capture
    bash -n install.sh

The offline tests require OpenSSL 3 and use simulated identities, portals and images. The viewer
test requires Node or macOS JavaScriptCore. For an optional loopback browser
test with Chrome, Playwright and Uvicorn installed, run `python3 browser_smoke.py`.
Run `python3 qt_smoke.py` with PySide6 installed for an offscreen dialog check.
See M2-checklist.md for live acceptance. M1-review.md describes the earlier
HTTPS baseline.
