# ScreenaDoro Pomodoro handoff

Start with [prototype.html](prototype.html). Open the local file in a browser, choose **Start focus** and watch at least two digit changes at real speed. **Try sounds** lets you audition each cue and run a short guided tour. The HTML contains the drawing code and all playback assets. It runs offline and never requests a screenshot.

**Status** — the browser reference is complete. A [native P1 preview](../../pomodoro/README.md) is available for desktop testing. The production timer, status channel and parent integration are planned. Keep these reference files out of the installation archive. The desktop application should use the packaged sounds directly once P5 adds them to the distribution.

## Design reference

- Off shows a beach, reclining person, palm on the right and sun in the upper left. Keep the sun still except for sparkles and soft radiance. Retain the sky and sea in the tray, with muted colors and simpler shapes.
- Focus fills a dull red kitchen timer from the bottom with bright red. At completion the leaves turn bright green and lines radiate out with the bell.
- Break shows a shimmering sun. Countdown rays disappear counterclockwise from the top. At zero the sun has no rays.
- Starting focus from Off brings the sun down and transforms it into the timer in flight. Aborting focus drains the current fill before reversing the flight. Ending a break retracts remaining rays and returns the sun to the beach. Only Focus ↔ Break flips. No Off → Break shortcut.
- Show digits in the window and remaining time on tray hover. The tray icon has no digits. Round remaining time up to 10 seconds and fade only changing digits in place during the final 1.2 seconds of each interval. Keep progress smooth. The colon stays fixed.
- The JavaScript `digitDisplay` block controls interval, effect and duration. Keep these together in native configuration. The 5-second setting, slow roll, speed controls, scrubber and phase shortcuts are for comparison and testing.

The [sound masters](sounds/) are 48 kHz stereo WAV files. The HTML embeds smaller mono copies. Play each cue once per applicable phase, on the real clock independent of digit rounding. Support mute and volume.

| File | Trigger |
| --- | --- |
| [Start](sounds/01-start-focus.wav) | Focus begins |
| [Five minutes](sounds/02-five-minutes.wav) | Five minutes of focus remain |
| [Complete](sounds/03-focus-complete.wav) | Focus completes naturally |
| [Thirty seconds](sounds/04-thirty-seconds.wav) | Thirty seconds of break remain |

## Lifecycle and independence

The child owns the timer. The parent can read its state. A phase describes declared intent, not observed activity.

Keep the existing manual action path independent of the optional timer. The authenticated viewer calls `screenadorod.py`, which invokes `screenadoro-capture` and then `screenadoro.py` under the active desktop account. Preserve the existing session, lock, consent and authorization checks. Neither an absent timer nor an unavailable status socket should prevent an otherwise permitted manual capture or message. Never start the timer as a side effect of either action.

Proposed desktop behavior for implementation review:

| Action | Result |
| --- | --- |
| Close window | Hide to tray. Keep the timer and sounds running. |
| End session | Return to Off. Keep the tray available. Never count incomplete focus. |
| Quit timer | Allow an explicit exit. Confirm ending an active session first. Stay exited until manual launch or the next graphical login. |
| Unexpected failure | Use a session-scoped user service with bounded restart on failure. Relaunch visibly in Off if state cannot be recovered. Do not infer completion. |
| Logout or user switch | Clear the previous desktop's live status. Stop on logout. Never restart a logged-out user's timer. |

Show **Timer unavailable** when disconnected and **Off** only when the connected timer reports it. Stop extrapolating stale time. If a break was active at disconnect, keep the interruption warning until its last known deadline or a fresh report. Allow explicit confirmation even when the timer is down. Quitting the timer does not revoke KDE capture permission.

## Build order

### P1 — Native visual prototype

Use Python and PySide6, already used for desktop messages. Start with a single user process, a system tray icon and a small movable window with optional always-on-top. Share a QPainter renderer between window and tray. Use the HTML functions `tomato`, `sun`, `trayBeach`, `fly`, `visual` and `timerText` as references. Validate the tray early on Plasma Wayland. Check 22 and 32 pixel icons, scaling, light and dark panels, hover, close and reopen. Compare stills and transitions with the HTML. Measure idle CPU usage and avoid rendering hidden windows.

### P2 — Independent timer

Use deadlines and an injectable clock. Suggested defaults are 25 minutes of focus, 5 minutes of break and 15 minutes after every fourth completed round. Allow optional subject, pause, resume, early next focus and end. Start a break after completion. At break end wait for the child to start again. Pause focus on lock or suspend and let breaks elapse. Test four rounds, skipped breaks, cancellation, sleep, clock changes and duplicate cues without real waits.

### P3 — Read-only parent status

Publish status and a bounded event buffer through a local Unix socket. Verify peer credentials and active desktop session. Ignore stale senders and bound input, waits and memory. Use a per-session event cursor and revision. Keep subjects private by default. Proposed authenticated routes are `GET /timer` and `GET /timer/events?after=…`. Return phase, pause state, round, remaining time and revision. Poll every five seconds while visible and on return without refreshing authentication idle expiry. Do not give the viewer timer controls.

### P4 — Privacy agreement and timeline

Verify the manual-only sign-in change is present before integrating. Never capture on sign-in, polling, reconnect, phase changes, message delivery or acknowledgment. During breaks show amber controls and ask separately for each capture or message. Default to Cancel and preserve drafts. Recheck at the daemon before dispatch. Bind confirmation to the action and phase revision. Never silently retry.

Merge phase changes into existing encrypted browser history. Record phase and round at capture, message and acknowledgment time separately. Preserve timestamps, links, pins, downloads and existing retention. Test a break starting during a request, delayed acknowledgments, multiple tabs, offline catch-up, account changes and idle logout.

### P5 — Installation and acceptance

Keep the development virtual environment and requirements-dev.txt out of the installer. Prefer the existing pacman-managed Python, PySide6 and PyGObject packages on CachyOS. The capture helper relies on system GStreamer and PipeWire. A virtual environment cannot resolve conflicts between those native packages. If the timer later needs incompatible Python dependencies, evaluate a timer-only environment built on the target, including upgrade and rollback tests. Keep the capture helper independent of it.

Integrate graphical login startup, manual launch and crash recovery with the installer, upgrades, rollback, removal and Makefile. Preserve existing HTTPS, password, firewall and KDE approval behavior. Package runtime assets only. Test on an isolated Linux guest and then CachyOS with KDE Wayland.

**Release check** — close, quit, crash and restart the timer while the viewer stays open. Confirm no automatic captures, accurate availability, manual screenshots and messages with the timer absent, and normal denial when locked or permission is refused. Verify no respawn after intentional Quit, bounded recovery after crashes and a single instance at the next login. Test switching desktop users without leaking state.

Defer a Plasma widget, richer preferences, schedules, rewards and long-term reporting until the tray workflow has been evaluated.
