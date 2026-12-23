# Screenpeek Web v3

A browser-based, read-only viewer for authorized snapshots of a family laptop.
No macOS or Windows client, SSH connection, cloud service, remote input, or
screenshot archive is required.

## Support and limitations

This initial backend targets CachyOS, KDE Plasma on Wayland, and the existing
Intel Iris Xe laptop. It uses the KDE ScreenCast portal, PipeWire, and GStreamer
JPEG encoding (not Intel hardware video encoding). Only the selected desktop
account on the active, unlocked local seat is eligible. The desktop user must
authorize screen sharing and can revoke that permission; the capture program
retains the portal indicator and posts a notification on each capture. The
service never requests access to the login/lock screen or injects input.

## Installation

Review the source before running the installer with administrative privileges.
Extract this release, or place its contents at the root of your own GitHub
repository. On the CachyOS laptop, over an ordinary interactive SSH session:

    cd screenpeek-web-v3
    sudo bash install.sh

For a Git repository:

    git clone https://github.com/YOUR-ACCOUNT/screenpeek.git
    cd screenpeek
    sudo bash install.sh

Use pacman-managed dependencies. No Python virtualenv or Homebrew is required
on the laptop. The installer will prompt for:

- Installation of required system packages.
- The desktop account (default: ulocal). It must be an existing non-root user.
- The laptop's private IPv4 address (reserve it in DHCP if appropriate).
- HTTPS port (default: 18443).
- A password (minimum 16 characters) and confirmation. It is not echoed or
  placed in command arguments; a salted scrypt verifier is stored.
- A trusted PEM certificate and private key, or generation of a local
  self-signed certificate for the IP address and chosen hostname.
- A trusted client address or network for the UFW rule.

The installer starts and enables screenpeekd through systemd. It creates a
dedicated non-root daemon account and narrowly scoped sudo permission for the
capture wrapper as the chosen desktop user. Existing Web v3 configuration and TLS files are retained. Check older
installations separately before attempting migration. Confirm the replacement
list, including any standalone CLI, and verify the displayed certificate names.
The installer stages the code, checks the TLS pair and password verifier, and
backs up managed files under a root-only /var/backups/screenpeek.* directory.
After starting the service it checks the HTTPS login page against the staged
certificate. You must still verify browser trust and the chosen hostname.

On a deployment error the installer attempts to restore the previous files
and service state. Package changes, the service account and UFW changes remain.
Review UFW separately. A power loss or forced termination may require manual
recovery. Stop the service, inspect the backup's state and mirrored paths,
restore prior files with ownership and modes, remove only newly installed files,
reload systemd and restore the recorded enablement and running state. Check the
listener and logs before retrying. Protect backups as private keys and remove
obsolete copies after acceptance.

If pacman reports missing packages due to stale mirrors/databases, complete a
normal CachyOS full update first, rather than doing a partial upgrade.

### Desktop authorization

If the existing desktop enrollment is still valid, reuse it. Otherwise, in a
terminal on the active Plasma desktop as the chosen user (not as root):

    /usr/local/bin/screenpeek enroll

Select the laptop display and authorize sharing. Capture is not possible if the
portal denies or revokes permission. If KDE requires renewed authorization, its
dialog remains intact. To forget the saved token as the desktop user:

    /usr/local/bin/screenpeek forget

### HTTPS and access

Use a certificate trusted by the viewing computer. Prefer an existing trusted
certificate covering a local DNS name (e.g. a DNS-01 issued certificate for a
domain you control, resolved locally). Provide the full-chain PEM and its
matching private key to the installer. The copies in /etc/screenpeek must be
updated when the certificate is renewed; restart the service afterward.

For local self-signed certificates, establish trust on the parent computer
out-of-band according to its OS/browser policy, checking the installer-printed
SHA-256 fingerprint. Do not ignore certificate warnings. If the browser
cannot trust the local certificate, use a trusted certificate instead.

Open the matching hostname or IP in a standard browser:

    https://10.0.0.123:18443/

Replace the example IP with the laptop's actual address. Restrict the port to
trusted devices using UFW or the equivalent firewall. Do not forward the port
through your Internet router or expose the web service publicly.

### Using the viewer

Enter the configured password and click Sign in & view. The first screenshot is
requested immediately. Afterward, Refresh takes a new snapshot. Auto-refresh
is optional: off, 30 seconds, 1 minute, 2 minutes or 5 minutes. It defaults to off
and stops making new requests when the browser tab is hidden. A failed refresh
preserves the last successful image with its receipt timestamp and an error
message. Sign out clears the browser's displayed image and ends the session.

The daemon uses HTTPS only, in-memory random session tokens, secure HttpOnly
same-site cookies, an idle timeout of 20 minutes and absolute timeout of 2 hours.
Screenshots are not saved to disk by Screenpeek. Responses use no-store; the
browser still receives sensitive image data, so use a trusted viewing computer.
Do not share the viewer password with other users.

## Operations

    systemctl status screenpeekd --no-pager
    sudo journalctl -u screenpeekd -n 50 --no-pager
    sudo systemctl restart screenpeekd
    sudo systemctl disable --now screenpeekd

Configuration: /etc/screenpeek/control.json (contains a password verifier,
bind address, port and selected capture account). The installer preserves this
on upgrade. To change the password, stop the service, back up the configuration
in a root-only directory, remove the original configuration, then run the
installer again using the original bind address, port and account. Existing
TLS files are preserved. Do not keep unnecessary copies of password verifiers.

To uninstall the web service without changing desktop enrollment:

    sudo systemctl disable --now screenpeekd
    sudo rm /etc/systemd/system/screenpeekd.service /etc/sudoers.d/screenpeekd
    sudo systemctl daemon-reload
    sudo rm -r /opt/screenpeekd

Review and remove the Screenpeek-specific UFW rule separately. Remove
/etc/screenpeek (including the TLS key) if no further use is intended. The
capture CLI and enrollment are intentionally left in place, since they may
also be used independently.

## Architecture and future backends

- screenpeekd.py: HTTPS listener, authentication, session management and API.
- web_ui.py: browser assets, no external JavaScript dependencies.
- screenpeek-capture: fixed local adapter invocation, run as the selected user.
- screenpeek.py: existing KDE/Wayland portal backend.
- install.sh and screenpeekd.service: platform-specific deployment.

The web server consumes only a JPEG byte stream or a capture error from the
adapter. Additional authorized capture backends can implement that contract,
with their own environment checks, installation dependencies, and permissions.
The HTTP API need not change. Multiple desktop accounts and automatic platform
selection are not yet implemented.

## Tests

    python test_protocol.py
    python -m unittest -v test_m1 test_install test_viewer
    bash -n install.sh
    sh -n screenpeek-capture

The installer tests use temporary files, simulated system commands, and an
isolated TLS socket pair. The TLS test requires OpenSSL. The viewer test uses
Node.js or macOS JavaScriptCore with a simulated DOM. Check for skipped tests.

Application tests use synthetic screenshot bytes, not a real display. They
check authentication, session handling, cross-origin checks, logout and rate
limiting. The full install and KDE capture should be verified on the target
laptop. The release is a LAN prototype, not an audited Internet-facing server.
