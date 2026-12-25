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

- Tested on the Fujitsu FUTRO S740 with the attached display at 1280×800, using the existing Firefox Snap profile with Marionette and the local tv-formic dashboard.
- ORF 1 and ORF 2 both opened the official live page in Firefox. Each displayed ORF's “Ihr Browser hat die automatische Wiedergabe von Videos deaktiviert” prompt. Before user action, the HTML video was not ready; tv-formic now detects that visible prompt and reports `manual / play_action_required` instead of remaining indefinitely at `unknown / video_not_ready`.
- After activating ORF 1's on-page Play control, Firefox started the provider pre-roll. The video element advanced and tv-formic reported `playing`. The local app process exited during the subsequent wait, so this run did not confirm the transition from that pre-roll to ORF's live programme or sustained unattended playback. ORF 2 was verified through page load and manual-play prompt, but its Play control was not activated in this run.
- Selecting France 24 started its configured HLS source in MPV. The player reached `playing`, and a live news picture was visible at 1280×800. Home stopped MPV, returned Firefox to the dashboard, and left no MPV process running. The ORF provider tab had been closed before the MPV source started.
- Dashboard Home and channel selection were exercised through the local action API. The display returned to the French channel dashboard after stopping MPV. Screenshots were inspected during the run; they remain in `/tmp` and are not committed because they capture time-sensitive programme content.

## Limits

This experiment does not verify ORF 2 playback after the Play action, the ORF 1 transition from pre-roll to the live programme in this adapter session, audio output, hardware decode, long-duration recovery, current service terms, or geographic availability. Firefox and ORF continue to control Widevine, advertisements, autoplay, authentication and geographic restrictions. The local tv-formic server exited during the ORF pre-roll wait; the reason is not yet known and needs investigation before unattended operation can be considered validated. Marionette must be enabled when Firefox starts; it cannot be enabled by passing the flag to an already-running browser.
