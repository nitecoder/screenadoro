# Web v3 baseline review

The eight release files match the supplied ZIP. The first Git commit contains only those files. The handoff includes local account and network details and stays outside version control.

## Follow-up after owner review

The findings below describe the original archive. Installer preflight, backups, attempted rollback, bounded capture pipes and helper timeout, lock-error recovery tests and persistent stale labeling are now implemented. Keep the existing network checks without adding CIDR detection. The hidden-tab first request is deferred as a product change. Use Refresh if needed. No new session-transition tracking was added. Browser expiry still takes effect on the next request. Packaging and publishing follow supervised acceptance.

## Baseline evidence

Run these separately from the source root. The original protocol script runs its assertions only when executed directly.

    python3 -B test_protocol.py
    python3 -B -m unittest -v test_m1
    python3 -m py_compile screenadorod.py screenadoro.py web_ui.py test_protocol.py test_m1.py
    bash -n install.sh
    sh -n screenadoro-capture

All passed locally on macOS with Python 3.15.3. Both embedded scripts parsed in JavaScriptCore. The protocol test exercises actual scrypt verification and mocked capture. The six additional tests cover absolute expiry, cross-origin rejection, contention and logout during capture, adapter errors, malformed or oversized output, and timeouts or missing executables. They use fabricated bytes and mocks. Uvicorn was unavailable locally. No HTTPS listener, live browser, installer, systemd, sudo, firewall or KDE session was tested.

Keep the fixed adapter, non-root service, portal-only capture, notification, checks before and after frame acquisition, session recheck before delivery, no-store responses and single-password browser flow. The implementation uses salted scrypt, constant-time comparison, secure cookie flags, idle and absolute expiration, and a required custom POST header. Missing Origin is accepted, mismatched Origin is rejected. Login throttling is global, so five failures can delay every viewer.

## Proposed order before deployment

1. **Constrain configuration and make upgrades recoverable.** The daemon accepts public and IPv6 addresses and a wider port range than the installer (screenadorod.py 40–47, 253–263). Share validation at creation, upgrade and startup. Check for a dedicated service identity and group, an eligible desktop UID and an assigned private IPv4 or loopback. Validate the verifier, certificate/key pairing, validity, intended hostname or IP and service readability before stopping the old service. install.sh 14–28, 48–95 changes packages and paths before upgrade confirmation, replaces the standalone capture command even without a prior web config, and checks only certificate expiry before installing sudoers. Stage changes, preserve prior files and enablement, verify HTTPS readiness, and roll back on failure. Test a declined upgrade, mismatched key, partial TLS pair and failed restart in isolation. README's v2 preservation claim needs a tested migration fixture.
2. **Bound capture and test transitions.** screenadorod.py 72–91 buffers both pipes before applying the JPEG limit. Its 125-second timeout covers the sudo invocation while screenadoro.py 61–113 allows three separate 90-second portal waits. Bound reads, coordinate a single deadline, and verify child and portal cleanup. Reject an empty restore token before starting capture. The seat checks at screenadoro.py 30–46, 183–213 sample state and do not detect an intervening suspend/resume or lock/unlock that ends in the same session. Test those transitions with synthetic events and on KDE. Discard interrupted results. Preserve normal portal reauthorization and indicators.
3. **Fix viewer lifecycle and reporting.** A JavaScriptCore simulation loaded /view hidden and then dispatched visibilitychange while visible. It produced zero requests and zero timers with auto-refresh off (web_ui.py 61–66, 87–94). Defer the first request until visible exactly once. A failed refresh only marks the status line, which changing the interval overwrites (79–86). Keep a stale label by the original receipt time until success. Expiry is detected only on another request. Clear expired images and synchronize logout across tabs. Align the 60-second Retry-After with the five-second screenshot cooldown (screenadorod.py 115–116, 230–231). Add browser tests using a decodable synthetic JPEG.
4. **Run supervised acceptance** after fixes and owner approval. Defer packaging and publishing until acceptance.
