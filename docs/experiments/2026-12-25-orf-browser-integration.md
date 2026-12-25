# ORF browser adapter experiment

## Scope

The dashboard's `browser` source now uses Firefox's official ORF page through a local geckodriver session. Firefox owns the authorized profile, provider page, advertisements, Widevine and playback policy. tv-formic opens and closes one provider tab and reads only the visible page's HTML video state. Simulation remains independent of Firefox.

While that tab is active, an X11 key grab translates Home, Escape, M and Page Up/Down into application actions. Home closes the provider tab and returns focus to the still-open dashboard. Browser failures are not automatically reloaded, avoiding repeated pre-roll ads. The initial experiment reported ORF's autoplay prompt as a manual-play state; the follow-up availability behavior now treats that prompt as a playback failure, shows a brief unavailable message and returns to the dashboard automatically.

## Automated and local checks

- `python3 -m unittest discover -s tests -q`: 58 tests passed. Browser adapter tests use a simulated Firefox session to verify tab ownership, playback states, autoplay prompt handling, error reporting, engine switching, and stale-key rejection.
- `python3 -m compileall -q tvformic tests` and `git diff --check` passed.
- Firefox Snap with a temporary profile and Marionette attached through geckodriver. The adapter found the dashboard tab, opened the official ORF live page in a second tab, inspected its HTML video element, closed only its tab, and returned to the dashboard. The headless page had a video element at `readyState=0`; this did not test Widevine or live playback.
- `X11RemoteKeys` captured a Home key on the Futro's X11 display while Firefox had focus.

## Real Futro provider check

- Tested on the Fujitsu FUTRO S740 with the attached display at 1280×800, using the existing Firefox Snap profile with Marionette and the local tv-formic dashboard.
- ORF 1 and ORF 2 both opened the official live page in Firefox. Each displayed ORF's “Ihr Browser hat die automatische Wiedergabe von Videos deaktiviert” prompt. The browser adapter detects this prompt as `manual / play_action_required` rather than remaining at `unknown / video_not_ready`.
- After activating the on-page Play control, both channels showed a provider pre-roll and then live programme video. Firefox showed the ORF 1 and ORF 2 channel marks in the picture, and tv-formic reported `playing` for each after a 30-second wait. The application was run as a transient per-user systemd unit for this check; the unit stayed active during both waits.
- Selecting France 24 started its configured HLS source in MPV. The player reached `playing`, and a live news picture was visible at 1280×800. Home stopped MPV, returned Firefox to the dashboard, and left no MPV process running. The ORF provider tab had been closed before the MPV source started.
- Dashboard Home and channel selection were exercised through the local action API. After the stream checks, Home stopped playback and returned the display to the French channel dashboard. Screenshots containing programme video remain in `/tmp` because they capture time-sensitive content.
- Follow-up behavior test on the Futro: with the user-facing cooldown implementation, selecting ORF 1 returned to the dashboard automatically after the provider autoplay prompt. The API reported `view=menu`, `playback_state=stopped`, and ORF 1 `unavailable`; its one-hour cooldown was stored in the test state directory. A WebDriver screenshot confirmed the ORF 1 tile is dimmed and labeled **« Indisponible »**, while the other tiles show no availability label. The dashboard-only screenshot is [available here](images/2026-12-25-dashboard-unavailable.png); screenshots containing programme video remain in `/tmp`.

## Limits

This experiment does not verify audio output, hardware decode, long-duration recovery, boot-time application startup, current service terms, or geographic availability. The successful ORF playback checks required activating ORF's Play control; the follow-up test confirmed tv-formic returns automatically when autoplay requires that interaction. Firefox and ORF continue to control Widevine, advertisements, autoplay, authentication and geographic restrictions. Marionette must be enabled when Firefox starts; it cannot be enabled by passing the flag to an already-running browser.
