# Futro display and ORF live playback experiment

Date: 2026-12-23

## Goal

Check whether the Futro can display an internet video and ORF 1 live on a small HDMI monitor, without installing a full desktop environment. This is an exploratory test, not yet a tv-formic implementation.

## Setup

- Futro running Ubuntu, operated remotely over SSH as the local TV-session user.
- 10.1-inch Beumons HDMI touchscreen monitor. The display identifies itself as `MPI107`; the product description states a native resolution of 1280 × 800. The connection reported 1280 × 800 and 1920 × 1080 modes.
- HDMI video worked. Touch input was not tested. The monitor was reported to have no speakers, so audio was not verified.
- Installed MPV, Xorg, xinit, Openbox and Firefox (Ubuntu Snap). KDE and GNOME were not installed.
- Firefox used a dedicated test profile under `~/snap/firefox/common/tv-formic-test`. DRM playback was enabled and Firefox downloaded Widevine.
- PipeWire, pipewire-pulse and WirePlumber were installed and started during troubleshooting. The system detected an audio device but reported no output sink with this monitor attached.

## Results

1. MPV played the [Sintel trailer](https://media.w3.org/2010/05/sintel/trailer.mp4) from a remote URL directly on the display using DRM video output, without a desktop session. The user confirmed the picture. This is a video file, not a live stream.
2. Firefox in an Xorg/Openbox session opened [ORF 1 live](https://on.orf.at/live?channel=orf1). Before DRM was enabled, ORF reported error A-4004 and no compatible DRM system. After enabling DRM in Firefox, the user started playback, saw an advertisement and then saw the ORF 1 live stream.
3. The ORF player could be focused with Tab and started with Space. With the player focused, `f` toggled full screen and `u` toggled subtitles; both were confirmed by the user. ORF also [documents its keyboard controls](https://der.orf.at/orfon-hilfe/on-hilfe-tastatursteuerung100.html).
4. After restarting Firefox, ORF reported that the browser had disabled autoplay. The Firefox test profile's default autoplay setting was configured to allow audio and video; the user confirmed the default in settings and found no site-specific ORF blocking entry. Reloading and starting PipeWire did not resolve the message. Playback still required a user action; the cause remains unknown.

## Remote launch test

Starting Xorg directly from SSH failed because the SSH session did not own the active virtual terminal. A transient systemd service with a PAM login session did successfully run Xorg, Openbox and Firefox as the local TV-session user when the virtual-terminal getty was stopped first. The launch script lived in `/tmp`, and the service was transient: neither constitutes a persistent installation or boot configuration. Stopping the getty and switching virtual terminals affect the local console; a durable startup design needs separate testing.

The initial launch script used a profile in `/tmp`, which Firefox Snap could not load. Moving the profile into `~/snap/firefox/common/` resolved that problem. Closing the original Firefox instance also ended the X session; the final launch script made the working Firefox instance the session's main application.

## Integration observations

- A request to the official ORF live page returned `X-Frame-Options: SAMEORIGIN`, so a browser should not embed that page in an iframe served from a different origin. No publicly documented ORF 1 live embed or third-party integration was found during this investigation; this is not proof that none exists.
- A possible prototype is to launch and control the official ORF page in Firefox, keeping its normal DRM, advertising and playback flow. A controller would need to find and focus the player, initiate playback, request full screen and handle failures. Such automation depends on ORF's page and needs repeated testing; fixed Tab counts are likely fragile.
- A custom player would require a supported integration and authorized access to the stream and license. Browser playback alone does not establish that one is available.

## Open questions

- Why does ORF show the autoplay warning despite Firefox's configured default, and can startup be made reliable without manual input?
- Can the official player be focused and controlled reliably across reloads, advertisements, errors and changes to ORF's page?
- Does playback remain smooth over time, and is hardware video decoding active? Neither was measured.
- Do HDMI audio, volume control and video output work with the intended Sony TV? Is the correct HDMI input selectable using available hardware?
- How do other desired channels, location restrictions, programme rights and later Magenta integration affect the design?
- What is the simplest reliable graphical startup and recovery mechanism, including a way to control the system remotely without physical keyboard access?
