# Changelog

## Unreleased

- Keep the dashboard at the physical display size when the television is connected after startup; use normal browser playback if staging was not prepared before Firefox started.
- Allow the Ubuntu installer to run on 26.10, while documenting that release as not yet validated on a clean install.
- Add a lightweight installer update command that skips APT and restarts the TV service only when active.
- Link the installed `tvf` CLI into `/usr/local/bin` and remove only that link on uninstall.
- Separate Magenta credential storage (`tvf magenta credentials set`) from explicit browser login (`tvf magenta login`); reuse saved credentials for one automatic attempt when a channel requires sign-in.
- Activate Magenta sign-in with WebDriver clicks, retry the home-page transition once after late page hydration, and wait between onboarding choices before typing credentials.
- Recognize the Magenta username/password form while its confirmation button is disabled, then wait for the button to enable after filling fields before submitting.
- Scope Magenta credential detection to the password form, avoid mistaking unrelated text inputs for usernames, and verify both fields are populated before confirmation.
- Pace the visible Magenta sign-in flow, then return to the dashboard five seconds after submitting the confirmation.
- Report redacted Magenta sign-in failure stages through the CLI without exposing credentials or page contents.
- Identify the exact Magenta browser step that failed using safe stage labels, without logging page or credential values.
- Keep provider pages staged off-screen until their initial document is ready, avoiding a visible blank Firefox window during login startup.

## v0.1.2

- Add the `tvf` administration CLI for channel health, local diagnostics, service actions, redacted logs, provider login, explicit retries and playback recovery.
- Escalate repeated channel failures to a persistent needs-attention state with a reason and retry window available to the CLI.
- Add a first Ubuntu Server installer backend and package entry points; keep service activation opt-in and preserve local configuration on uninstall.
- Bound channel startup with an independent controller timeout and restart the app server if it exits while Firefox remains open.
- Keep the dashboard at the connected display geometry during browser staging, refresh its state before repaint on Back/Menu/Home, and raise it while provider cleanup continues.
- Preallocate the virtual browser staging area for the full TV session so channel changes do not resize Xorg's framebuffer.
- Keep the connected television output primary before Firefox starts, so its kiosk dashboard stays on the physical display.
- Keep the Futro display in its preferred connected mode and disable X11 screen blanking and DPMS during the TV session.
- Add a secure Magenta sign-in and session recovery path through the persistent Firefox profile.

## v0.1.1

- Move the selected-channel position counter to the bottom-right of the dashboard footer.
- Updated the dashboard with the blue tv-formic wordmark and dark navy visual style, and removed the redundant mode subtitle.
- Separated provider channel lookup and browser interaction policies from playback engines, while keeping direct URL sources and existing saved channel IDs compatible.
- Added Magenta TV Austria's explicit channel mapping adapter and an access-needed status for the observed onboarding page; account playback remains unverified.
- Added experimental ATV and second ORF 1 Magenta tiles using clearly marked, unverified public-EPG number candidates.
- Added optional local dashboard thumbnails and smaller channel symbols, retaining compatibility with existing channel icons.
- Added original, configurable name cards to the dashboard and loading view, replacing the supplied example artwork.
- Display channel thumbnails as larger dashboard tiles without repeating the channel name beside them.
- Show only the channel card on the loading view, with an accessible loading status.
- Added optional titles and smaller subtitles to generated channel thumbnails.
- Added configurable channel numbers on thumbnails and numeric keyboard selection during the dashboard and playback.
- Corrected the loading view height to avoid an unnecessary scrollbar on the Futro display.
- Hide the idle mouse pointer in direct mode when the optional `unclutter-classic` utility is available.
- Keep MPV fullscreen playback on the connected display when the browser staging monitor is present.
- Stage the loading view: show the selected channel art first, then dim it, reveal an overlaid progress circle, and fade in the localized connection message below the thumbnail.

- Added an opt-in MPV playback mode for configured direct streams; the offline simulator remains the default.
- Added a simple dashboard failure state: channels are presumed available, confirmed playback failures dim the channel for one hour, and the cooldown survives application restarts. No routine channel probing is run.
- Added automatic return to the dashboard after a brief unavailable message, bounded retry backoff, and Home recovery.
- Added an opt-in Firefox/ORF path that opens official live pages in the authorized browser session, focuses the video with keyboard navigation, enters fullscreen, and starts playback when ORF's autoplay prompt appears.
- Added experimental automatic virtual display setup based on the connected TV's geometry for browser playback, with a regular browser fallback.
- Moved player operations off the input path so loading and dashboard actions respond without waiting for browser or MPV startup.

## v0.1.0

- Added a configurable, translated channel dashboard and offline playback simulator for development without TV hardware. Live playback is not yet implemented.
