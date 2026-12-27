# Native timer preview

From the repository root, create a development environment once per worktree.

    python3 -m venv .venv
    .venv/bin/python -m pip install -r requirements-dev.txt

Run the preview directly, without activating the environment.

    .venv/bin/python -m pomodoro --demo
    .venv/bin/python -m pomodoro

Alternatively run `source .venv/bin/activate` in a new shell and use `python`.
The environment is ignored by Git. Recreate it after moving the worktree or replacing the underlying Python installation.

The demo runs a 25-minute focus in 25 seconds and a 5-minute break in 5 seconds. Transitions run at their normal speed. Use the second command for real time. The timer starts Off. Click **Start focus**, pause or resume, and **End session** to return to the beach. When a break finishes the timer waits for you.

Close hides the window when a system tray is available. Use the icon or its menu to reopen the timer. Quit ends the preview. Without a tray, closing the window offers to quit during a session. Launch one instance manually. No installation, web login or capture permission is needed. The preview does not talk to the daemon.

Sound uses the handoff WAVs via pw-play on Linux or afplay on macOS. The checkbox and volume slider apply to upcoming cues. Timing and the digit fade are set in timer.py. The preview has only one focus and break preset. Long breaks, lock and suspend handling, session supervision and parent integration are future work.

## Checks

    .venv/bin/python -m unittest test_pomodoro
    .venv/bin/python -m pomodoro.smoke

The smoke check uses the offscreen Qt platform with a simulated tray and muted sound. On Plasma, verify the real tray at 22 and 32 pixels, hover time, hide and restore, pinning, sound, and quitting while active. Check CPU use with the window hidden.

## Artwork

The [browser reference](../docs/pomodoro/prototype.html) contains the source drawing routines. The checked-in transparent layers in art/ keep Chrome out of the runtime. Qt paints the animated parts, including the liquid boundary, sun, morph, rays and countdown. To regenerate only the static layers with Playwright and Chrome installed, run the following from the repository root and review the resulting image changes.

    .venv/bin/python pomodoro/export_art.py
