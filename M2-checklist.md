# Owner-supervised CachyOS acceptance

Use a benign test desktop and consenting local users. No live tests have
been performed. Record results without passwords, tokens or screenshots.

1. [ ] In an isolated test system, check fresh install, declining an upgrade, failed startup, rollback, successful retry and removal. Verify that a migration from HTTPS asks for a new password and preserves the old TLS files.
2. [ ] Before target changes obtain owner approval for replacement paths, the fixed no-argument root helper, plain HTTP and the firewall scope. Inventory the service, CLI, rules and backups. Agree on recovery.
3. [ ] Run `sudo bash install.sh`. Verify `visudo -c`, root ownership of both executables, non-root daemon, listener with `sudo ss -lntp`, and trusted sources with `sudo ufw status verbose`. Check that no desktop account is configured.
4. [ ] Use the printed HTTP address on macOS and Windows. Check anonymous rejection, wrong password and successful sign-in. Deny the first KDE request, then manually retry and approve locally. Verify the notification, indicator and image. Check reuse if persistence is granted.
5. [ ] Switch to a second consenting desktop account. Verify its own authorization is required and the prior account's token is never used. Test a one-time grant, revocation, forgetting a token and cancellation. Confirm denial stops auto-refresh.
6. [ ] Check login screen, lock, logout, inactive account and suspend. Confirm no new image while ineligible, graceful failure on detected changes during capture, and an authorized retry after unlock or resume without a daemon restart.
7. [ ] Test manual refresh, stale label, all auto-refresh intervals, tab hiding, sign-out during a request, other tabs, idle and absolute expiry. A hidden initial load may require manual Refresh. Verify invalidated sessions cannot fetch new images.
8. [ ] Check restart and reboot, permissions and logs. Record owner acceptance before packaging or publication.
