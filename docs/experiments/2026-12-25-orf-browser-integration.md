# ORF browser adapter experiment

## Scope

The dashboard's `browser` source uses Firefox's official ORF page through a local geckodriver session. Firefox owns the authorized profile, provider page, advertisements, Widevine and playback policy. tv-formic opens and closes one provider tab and reads only the visible page's HTML video state. If ORF displays its autoplay prompt, tv-formic tabs until the actual video element has focus, presses F to enter player fullscreen, then Space to start playback. It reports success only after video time advances and fullscreen is observed. Simulation remains independent of Firefox.

While that tab is active, an X11 key grab translates Home, Escape, M and Page Up/Down into application actions. Home closes the provider tab and returns focus to the still-open dashboard. Browser failures are not automatically reloaded, avoiding repeated pre-roll ads. If the keyboard sequence does not start the player or fullscreen cannot be confirmed, the failure appears briefly and returns automatically to the dashboard.

## Automated and local checks

- `python3 -m unittest discover -s tests -q`: 59 tests passed. Browser adapter tests use a simulated Firefox session to verify tab ownership, ORF's F/Space sequence, video and fullscreen confirmation, focus failure handling, engine switching and stale-key rejection.
- `python3 -m compileall -q tvformic tests` and `git diff --check` passed.
- Firefox Snap with a temporary profile and Marionette attached through geckodriver. The adapter found the dashboard tab, opened the official ORF live page in a second tab, inspected its HTML video element, closed only its tab, and returned to the dashboard. The headless page had a video element at `readyState=0`; this did not test Widevine or live playback.
- `X11RemoteKeys` captured a Home key on the Futro's X11 display while Firefox had focus.

## Real Futro provider check

- Tested on the Fujitsu FUTRO S740 with the attached display at 1280×800, using the existing Firefox Snap profile with Marionette and the local tv-formic dashboard.
- ORF 1 and ORF 2 both displayed ORF's “Ihr Browser hat die automatische Wiedergabe von Videos deaktiviert” prompt. The adapter tabbed to the actual `<video>` element, then sent F and Space through Firefox WebDriver. The page-wide custom wrapper is deliberately not treated as player focus.
- Both channels reached tv-formic `playing` and `available` in about seven seconds after selection. A local 1280×800 screenshot showed the ORF 1 and ORF 2 programme pictures fullscreen, with the ORF site layout gone. The user noted that ORF may show a pre-roll advertisement before the live programme; no reload or retry was needed. Home closed the provider tab and returned to the dashboard.
- An initial implementation attempt did not start playback because the focus check mistakenly accepted ORF's page-wide custom frame. The focus check was narrowed to the actual video element before the successful Futro checks.
- Selecting France 24 started its configured HLS source in MPV. The player reached `playing`, and a live news picture was visible at 1280×800. Home stopped MPV, returned Firefox to the dashboard, and left no MPV process running. The ORF provider tab had been closed before the MPV source started.
- Dashboard Home and channel selection were exercised through the local action API. After the stream checks, Home stopped playback and returned the display to the French channel dashboard. Screenshots containing programme video remain in `/tmp` because they capture time-sensitive content.
- Follow-up behavior test on the Futro: with the user-facing cooldown implementation, selecting ORF 1 returned to the dashboard automatically after the provider autoplay prompt. The API reported `view=menu`, `playback_state=stopped`, and ORF 1 `unavailable`; its one-hour cooldown was stored in the test state directory. A WebDriver screenshot confirmed the ORF 1 tile is dimmed and labeled **« Indisponible »**, while the other tiles show no availability label. The dashboard-only screenshot is [available here](images/2026-12-25-dashboard-unavailable.png); screenshots containing programme video remain in `/tmp`.

## Limits

This experiment does not verify audio output, hardware decode, long-duration recovery, boot-time application startup, current service terms, or geographic availability. The checks were short observations on one device and one Firefox profile; ORF can change its focus order or player controls. Firefox and ORF continue to control Widevine, advertisements, autoplay, authentication and geographic restrictions. Marionette must be enabled when Firefox starts; it cannot be enabled by passing the flag to an already-running browser.

## Input responsiveness follow-up

Player startup, status checks and teardown now run in a serialized worker so the controller can accept input while provider operations are pending. The dashboard refreshes its state more frequently while playback is active, and browser remote-key capture starts before the provider page is opened. Stale state from a cancelled operation is ignored; the browser adapter checks cancellation before presenting a prepared player window.

On the Futro, the local Enter request returned the loading state in about 6 ms. Escape during browser startup returned the menu state in about 2 ms, and the menu state persisted for a five-second observation. In a separate run, ORF playback began after about 20 seconds and Escape brought the dashboard window forward in about 200 ms. These are short local measurements; provider stalls, audio output, and long-duration behavior were not verified. Firefox may still take time to close a provider window if its automation interface is blocked.

A France 24 direct-stream check also returned the loading state in about 2 ms, reached MPV playback, and returned the controller to the menu about 2 ms after an Escape key event. The focused window subsequently reported the dashboard and no MPV process remained.
