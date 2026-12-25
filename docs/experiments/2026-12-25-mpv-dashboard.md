# MPV dashboard integration test

Date: 2026-12-25. Initial short test on the FUTRO S740; not a long-term reliability or audio test.

## Setup

The existing Xorg/Openbox/Firefox test session was running on the display. The agent started `python3 -m tvformic --mode direct` as the same user with access to that X session, opened the local dashboard in Firefox and controlled it remotely with keyboard events. The test did not change the existing boot service. The dashboard's default mode remains an offline simulation; direct mode must be selected explicitly.

## Results

- Selecting France 24 Français from the dashboard opened a full-screen MPV window. The application reported `playing`, and an inspected screenshot showed the France 24 logo and video. Pressing Home while MPV had focus stopped its player and returned to the dashboard.
- Selecting 3sat likewise opened full-screen MPV, and a screenshot showed 3sat-branded video. Home returned to the dashboard.
- In a separate run, Page Up while France 24 was playing selected 3sat and the application reported it playing. Home again returned to the menu. The key events were received by MPV and routed to the shared controller through its private IPC connection.
- A deliberately unreachable local HTTP source produced an `unavailable` application state. Its MPV process exited and the French dashboard showed “Indisponible”; Home returned to the menu. No external provider restriction was involved in that failure test.
- ORF is configured as a browser source and is explicitly shown as unsupported in direct mode until its separate integration is implemented. No provider DRM, advertising or access restriction was bypassed.

The test used the previously discovered public stream URLs and took screenshots only for local inspection. Screenshots are not included in the repository. It did not verify audible sound on a television, uninterrupted playback over time, hardware video decoding, network recovery or provider terms for embedding. Sources and rights may change. Playback state reports evidence of a video output, not proof of sustained or smoothly advancing frames.
