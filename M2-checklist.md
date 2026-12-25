# Owner-supervised CachyOS acceptance

Use a benign test desktop and consenting local users. The physical laptop still needs acceptance. Record results without passwords, tokens or screenshots.

1. [ ] In an isolated test system, check fresh install, declining an upgrade, failed startup, rollback, successful retry and removal. Verify certificate and password preservation across upgrades and rollback.
2. [ ] Before target changes obtain owner approval for replacement paths, the fixed capture and message helper rules, self-signed HTTPS and the firewall scope. Inventory the service, CLI, rules and backups. Agree on recovery.
3. [ ] Run `sudo bash install.sh`. Verify `visudo -c`, root ownership of both executables, non-root daemon, listener with `sudo ss -lntp`, and trusted sources with `sudo ufw status verbose`. Check that no desktop account is configured.
4. [ ] Check the short hostname and .local URL on macOS and Windows, including after a DHCP change. Verify firewall scope on all interfaces. Compare the SHA-256 fingerprint out of band before trusting the certificate or signing in. Check anonymous rejection, wrong password and successful sign-in. Deny the first KDE request, then manually retry and approve locally. Verify the notification, indicator and image. Check reuse if persistence is granted.
5. [ ] Switch to a second consenting desktop account. Verify its own authorization is required and the prior account's token is never used. Test a one-time grant, revocation, forgetting a token and cancellation. Confirm denial never retries automatically.
6. [ ] Check login screen, lock, logout, inactive account and suspend. Confirm no new image while ineligible, graceful failure on detected changes during capture, and an authorized retry after unlock or resume without a daemon restart.
7. [ ] Test manual refresh, stale label, no timed captures, tab hiding, sign-out during a request, other tabs, idle and absolute expiry. Verify sign-in and reloading the viewer never request a screenshot. Verify invalidated sessions cannot fetch new images.
8. [ ] Check restart and reboot, permissions and logs. Record owner acceptance before packaging or publication.

## Isolated test results

- macOS and Debian 13 ARM passed the protocol suite and 15 unit tests.
- Chrome on macOS used a disposable profile pinned to the generated test key.
  Login, secure cookie, synthetic JPEG, stale status, denial and logout passed.
  This did not test a user's browser trust settings.
- An isolated Debian guest used apt dependencies and a test harness for
  ScreenaDoro's staging, deployment and readiness functions. The service ran
  as screenadorod on loopback. File modes, sudo restrictions, no-session failure,
  upgrade and recovery after deliberately breaking startup passed. Configuration,
  certificate and key checksums remained unchanged.
- With simulated seat selection the helper switched to two real guest UIDs
  (1000 and 1001). Neither could read the TLS key. The test stopped before
  opening a desktop session.
- CachyOS preflight, pacman, interactive setup, UFW, uninstall, Windows and
  a real KDE session remain pending. The test guest was deleted.


## Timeline and message acceptance on KDE

- [ ] Inform the desktop user about local screenshot retention and downloads.
- [ ] Verify Gentle, Important and Grandpa Shark. Check plain text, button
  acknowledgment, closing without accepting, timeout and lock during a dialog.
- [ ] Verify an ineligible session receives no message, and a different active
  desktop account does not inherit a pending dialog.
- [ ] Compare latest and saved JPEG downloads. Pin, reload, filter, open,
  delete and unpin. Verify 24-hour cleanup preserves pins.
- [ ] Confirm that sign-out clears the visible timeline and that the same
  browser profile and URL restore its history after a fresh login.

### Messaging build checks

The 23 unit tests and protocol suite passed on macOS and Debian ARM.
Chrome passed inline composer and timeline checks at desktop and mobile
widths, including original JPEG downloads, simulated acknowledgments,
24-hour cleanup and pin retention. The desktop dialogs passed offscreen
Qt checks for acceptance and dismissal on both platforms. The disposable
Debian guest also passed staging, service upgrade, no-session rejection
and sudo argument checks. A real KDE desktop is still required to verify
notification presentation, Wayland window placement and session changes.
