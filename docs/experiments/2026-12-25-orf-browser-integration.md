# ORF browser adapter experiment

## Scope

The dashboard's `browser` source now uses Firefox's official ORF page through a local geckodriver session. Firefox owns the authorized profile, provider page, advertisements, Widevine and playback policy. tv-formic opens and closes one provider tab and reads only the visible page's HTML video state. Simulation remains independent of Firefox.

While that tab is active, an X11 key grab translates Home, Escape, M and Page Up/Down into application actions. Home closes the provider tab and returns focus to the still-open dashboard. Browser failures are not automatically reloaded, avoiding repeated pre-roll ads; Enter offers a deliberate retry. If ORF leaves the HTML video paused, the dashboard reports that the user must activate Play or focus the player and press Space.

## Automated and local checks

- `python3 -m unittest discover -s tests -q`: 55 tests passed. Browser adapter tests use a simulated Firefox session to verify tab ownership, playback states, manual Play, error reporting, engine switching, and stale-key rejection.
- `python3 -m compileall -q tvformic tests` and `git diff --check` passed.
- Firefox Snap with a temporary profile and Marionette attached through geckodriver. The adapter found the dashboard tab, opened the official ORF live page in a second tab, inspected its HTML video element, closed only its tab, and returned to the dashboard. The headless page had a video element at `readyState=0`; this did not test Widevine or live playback.
- `X11RemoteKeys` captured a Home key on the Futro's X11 display while Firefox had focus.

## Real Futro provider check

Pending. The installed `futro-test-lab.service` was using Firefox without Marionette. A temporary session launch was prepared with the existing Firefox profile and `--marionette`, but Firefox exited successfully and systemd stopped the display unit. The original session script was restored. Restarting that system service requires interactive administrator authentication, which was not available to the agent in the SSH session.

To complete this check, start `futro-test-lab.service`, then launch Firefox with `--marionette` and the same authorized profile while opening the tv-formic dashboard. Select ORF 1 and ORF 2, note whether ORF requires Play after its pre-roll, test Home and channel switching, then select France 24 and confirm the MPV process works without an orphaned ORF tab. Record the observed playback states and any manual steps here before merging the issue PR.

## Limits

The headless check does not verify Widevine, actual video or audio, hardware decode, ORF autoplay, current service terms, or geographic availability. The live test must use the authorized profile and actual X11 session. Marionette must be enabled when Firefox starts; it cannot be enabled by passing the flag to an already-running browser.
