# tv-formic system specification

Status: working specification, 2026-12-23. This describes the desired system; it is not a claim that the features already exist. See [Futro playback experiment](experiments/2026-12-23-futro-display-and-orf-live.md) for measured results.

## Purpose and priorities

tv-formic provides simple, reliable television on a Linux device for a person who should not have to understand inputs, providers, browsers or error messages. It is designed first for the intended user's actual television and remote, including visual, motor and cognitive accessibility. A small, dependable selection of familiar channels matters more than a large catalogue.

The user interface shall support multiple languages, selectable through a simple configuration setting. French is the default and primary language for the television user interface; German is useful for administration and development. The available translations and fallback for missing translations should be defined during implementation. Text shall be large, legible and high contrast, with clear focus and predictable navigation. Normal viewing must not expose desktop controls or technical error messages. Core local control must continue to work if the remote administration service or an external directory is unavailable; individual channels still depend on their providers, connectivity and rights.

## Reference environment and scope

The initial reference device is a Fujitsu FUTRO S740 running Ubuntu Server or another compatible Linux system with a minimal graphical session, connected to a television by HDMI or an appropriate DisplayPort-to-HDMI adapter. A USB keyboard simulates a remote during development; an IR receiver, television controls and a remote are later integrations. No full desktop environment is required. Other hardware details and Full HD performance require measurement on the target device rather than assumption.

Initial channel candidates are ORF 1, ORF 2, ORF III, ARTE Français, France 24 Français, ServusTV, ZDF, 3sat, TV5MONDE, and possibly France 2 and France 3. Specific regional editions and exact TV5MONDE service remain to be selected. A candidate is not a promise of availability, licensed access, direct streaming or support in Austria. Provider authentication, geographical restrictions, DRM, changing URLs and service terms must be respected. ORF 1 has been played using the official ORF page and Firefox/Widevine; other candidates are not yet verified by this project.

## Everyday behaviour

- Start automatically and restore the last successfully selected channel, or a configured default. A failed last channel shall not trap the system in an endless startup loop.
- Provide channel up/down, a visual channel menu, navigation and confirmation, back and Home. Numeric selection may be supported when the remote has digits, but is not required for the initial remote.
- Route keyboard, future IR and web input through shared logical actions and shared state. Input handlers do not depend on a particular player. Unknown or unused keys must not cause confusing or destructive transitions.
- Treat Home as the primary recovery action: close overlays, leave transient states and return to normal viewing, restarting or selecting a configured fallback channel when needed. Other supported actions should be safe, predictable and help the user return to viewing where appropriate; do not make an arbitrary navigation or volume key unexpectedly change channels.
- The application can recover only what it controls. Physical TV power, TV volume and input selection require separately verified hardware support. Until available, clearly document that Home cannot guarantee those functions; do not claim that a DisplayPort-to-HDMI cable supplies HDMI-CEC.
- Keep the display awake throughout normal television operation, including the channel menu, loading and playback. The default television session shall not blank the screen or use DPMS power-off.

## Channels, sources and availability

A channel has a stable application-owned identifier, display name, optional number and logo, language and ordered source configurations. Use a lowercase ASCII slug such as `orf1`; add a concise regional suffix when editions materially differ (for example `orf2-tirol`). The ID identifies the service across provider, URL, display-name and ordering changes. Keep an existing ID when a provider renames a service; aliases may be recorded as metadata during a migration but do not replace saved IDs. A channel number is only the administrator-assigned dashboard/remote number, never a provider's lineup number. Source changes must not silently change channel identity or position. The administrator explicitly configures channels and any alternative sources; IPTV directories may help discover candidates but are not an authority on rights or a source of guaranteed availability.

Provider and playback engine are separate responsibilities. A provider resolves its own named channel to a URL and can supply provider-specific browser behavior; an engine implements browser, MPV or simulated playback lifecycle, staging, status and recovery. Configuration may keep a direct `url` for a source, or use `provider` plus `channel` (for example `{\"engine\":\"browser\",\"provider\":\"orf\",\"channel\":\"orf1\"}`). Unknown providers and unknown or ambiguous provider channel IDs fail closed as unsupported; no guessed URL or account lineup is used. Current direct URLs remain valid. Legacy ORF URLs are recognized at the provider resolution boundary so saved configuration keeps its behavior. Source fallback must use only configured, authorized sources for the same intended channel and edition. Prefer genuinely independent providers or delivery paths when available; several URLs sharing one provider may fail together. Avoid infinite oscillation, repeated adverts or repeated sign-in prompts. Source, authentication and DRM requirements may change.

The local television UI is intended for people with intellectual disabilities and cognitive impairments, including older adults with dementia. Keep routine interactions simple, predictable and forgiving. The normal channel dashboard shall presume configured channels are available and show no routine availability label. It shall not periodically probe every channel. A real playback failure after bounded recovery, including a provider page that requires a user gesture, marks that channel **unavailable** for one hour. Persist that cooldown across application restarts, clear it earlier after successful playback, and restore the normal presumed-available appearance when it expires. Keep diagnostic detail separate from this simple user-facing status.

The local channel dashboard shall indicate an unavailable channel using a dimmed logo or thumbnail and the localized text **« Indisponible »**, with text/icon meaning as well as color. A playback or provider failure during ordinary use shall show a brief localized message and return automatically to the dashboard; it shall not leave the TV on a provider sign-in or error page. Normal channel selection shall start playback without a separate confirmation step. Selecting an unavailable channel may retry playback only through a clear, predictable action.

An administrator shall be able to inspect channel and provider state through the CLI. For each tile, report its current state, the observed reason, consecutive confirmed failures, and the time remaining before a temporary cooldown expires. Keep provider-wide conditions, such as a login requirement, visible in diagnostics even when they affect several tiles. Describe the observed condition rather than claiming an unverified root cause. A temporary failure uses the existing one-hour cooldown. After three consecutive confirmed failed playback attempts, move the channel to a persistent **needs attention** state that is not cleared by reopening the dashboard; a successful playback clears the failure count. An administrator can explicitly retry or resolve the provider condition through the CLI.

Opening a provider sign-in page for manual interaction must be an intentional administrator action through the CLI. A provider-specific CLI may collect credentials interactively, store them in a private local credential file, and submit them only to the provider's official sign-in page. During ordinary playback, a provider adapter may make one bounded sign-in attempt using those explicitly saved credentials. If sign-in still requires a person, return to the dashboard and report the channel unavailable; never expose a provider onboarding page during normal television use. The CLI should offer a system-level `doctor` command that summarizes service, browser, configuration and provider issues with their impact and a suitable next action; it must not silently collect or persist credentials.

## Playback and recovery

Use authorized direct HLS or MPEG-DASH with a suitable player such as MPV when supported; use the provider's supported browser/DRM flow when required. An HTML player or other engine is a candidate, not an assurance of provider integration. Browser playback does not establish that a provider permits third-party embedding or a separate player. The system shall not bypass DRM, geographic controls or access restrictions.

A central controller coordinates channel selection, engine lifecycle, current state and UI without requiring input devices to understand provider internals. A channel registry, source resolver, provider adapter, playback manager and health monitor are logical responsibilities, not a mandate for separate processes. Playback engines should support start, stop, state reporting and applicable audio controls. Provider-specific authentication and error handling stay isolated. Persist last channel, settings and configuration securely; credentials, browser profiles and tokens must not enter source control or diagnostics.

Detect observable failure conditions where feasible: startup timeout, process exit, prolonged buffering or loss of advancing video. Retry with bounded backoff, reinitialize the engine if appropriate, try another authorized configured source and present a simple localized failure message if recovery fails. Distinguish user actions from recovery, avoid indefinite loops and provide administrators with detailed diagnostics. Authentication expiration or missing hardware control may require administrator intervention. Not all failures, missing audio or DRM conditions are reliably detectable.

## Local and remote operation

A remote dashboard should show the selected channel, player and source state, channel availability with freshness, and actionable diagnostics. Authorized administrators should be able to select channels, invoke recovery, inspect logs and request permitted screenshots. Audio volume may refer to application audio or television volume; label the controlled device and do not imply that one controls the other. Remote web access requires authentication and encrypted transport or a trusted encrypted access path, and must not require direct exposure to the public Internet. Avoid collecting credentials or tokens in logs or screenshots.

A development and test environment shall let an authorized agent start and inspect test sessions from SSH, send keyboard-like input, capture permitted display screenshots, run bounded source checks and inspect logs without requiring repeated physical keyboard use. Prefer an unprivileged user and narrowly scoped service management over running the agent as root. The environment shall describe its setup, persistence, lifecycle and limitations, including what happens after reboot, logout or a failed graphical session. Tests must not silently replace the user's active viewing session; communicate or isolate disruptive tests. DRM-protected frames may not be capturable, and screenshot availability must not be interpreted as a general guarantee.

## Validation and initial delivery

Begin with a small end-to-end television experience, not a general IPTV platform:

1. Establish an agent-operable test session and a curated channel list with source provenance and observed results.
2. Validate a few desired direct streams and the existing ORF browser path on the actual device. Measure real playback and startup, not just HTTP reachability or metadata.
3. Implement channel switching, a French channel menu and predictable recovery around at least one working source. Preserve stable channel identity and last-channel state.
4. Add authenticated remote status and control, availability feedback and bounded recovery; introduce additional providers and alternative sources when actually validated.
5. Integrate the actual remote, TV power/input/volume control and unattended startup after verifying the target hardware.

Phases may overlap: ORF is a priority rather than an integration deferred until after all other capabilities. Initial testing includes repeat startup, changing channels, network loss and recovery, failed or unavailable sources, keyboard-only operation and boot/restart. Use simulated engines for automated state and recovery tests, and hardware/provider tests for real playback, sound and decoding. Actual display and audio performance, including hardware decoding and Full HD, must be measured before setting guarantees.

## Current observations and unresolved questions

| Capability | Status |
| --- | --- |
| MPV remote video file on attached display | Picture confirmed in an initial test |
| Minimal Xorg/Openbox and Firefox | Initial test successful |
| ORF 1 official live stream with Widevine | Initial manual playback successful; advertisement observed |
| ORF keyboard play, full screen and subtitle control | Manually confirmed |
| ORF 1 and ORF 2 keyboard-driven start and fullscreen | Initial Futro checks passed using the official player; long-duration recovery remains unverified |
| Dashboard unavailable state, one-hour cooldown, bounded retries and automatic Home return | Implemented with automated state and persistence tests; real-provider failure recovery remains to be checked |
| Last selected channel after app restart | Menu selection is restored; playback does not start automatically |
| ORF dashboard-to-Firefox adapter | Implemented behind the playback interface; initial automatic start, fullscreen and Home return confirmed on the Futro |
| Other candidate channels and source alternatives | Not yet validated by this project |
| MPV VA-API decode of an unprotected H.264 test file | Confirmed with a temporarily extracted Intel driver; not installed system-wide |
| Firefox hardware decoding, HDMI audio and real TV control | Not yet confirmed |
| Graphical test session after reboot | Initial test successful on the current machine; portable setup and agent service management remain open |

Open design choices include native versus web UI, the smallest workable playback-engine interface, actual provider-supported access, safe browser automation and persistent authentication, player transition behaviour, and real television input and power controls. Source code is Apache-2.0; external software and services retain their own licenses and terms.
