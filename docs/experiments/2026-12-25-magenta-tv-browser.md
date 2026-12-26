# Magenta TV Austria browser experiment

## Scope and result

Investigated [issue #27](https://github.com/spechtstatt/tv-formic/issues/27) on 25 December 2026 on the Futro, without a Magenta TV account or Magenta Internet connection. The aim was to find out what can be prepared for browser playback, not to obtain or bypass access to a stream. No application behavior was changed. Page behavior, channel order, and third-party integrations can change.

The public guide is useful for discovering channel names and numbers, including without login. The direct player URL instead led to sign-in/onboarding in a fresh browser session. Playback, authentication persistence, player controls, and Linux/Widevine compatibility remain unverified.

## Local checks

- `curl -L https://tv.magenta.at/epg` returned HTTP 200 and a page titled `Magenta TV | Programm`. The initial HTML contained no `/player/live` links; the guide loads through JavaScript, so scraping only the initial response is insufficient.
- Used geckodriver 0.37.1 and Firefox 162.0.2 in a **new headless browser profile**, separate from the running tv-formic session. After loading the EPG and waiting for the page to render, the guide showed program data and channel buttons without sign-in. Examples of the buttons' accessible labels were `Kanalnummer: 11, Kanalname: ORF 1 HD`, `12, ... ORF 2 Wien HD`, and `13, ... ATV HD`. The labels also said `Nicht im TV-Paket enthalten` in this unauthenticated session; this is not evidence that an account lacks entitlement. The page reported 315 total channels, but only five channel buttons were present in the rendered DOM at that moment; do not assume all rows are simultaneously available for extraction.
- In the same fresh session, opening `https://tv.magenta.at/player/live?channelNumber=13` led to `#onboarding`, with buttons for sign-in, username/password, registration, and continuing as a guest. There was no video element on that screen. This establishes navigation to onboarding, not what happens after an authorized login or whether a particular network caused the result.
- A second fresh headless session opened the same player URL and clicked `Als Gast fortfahren` using WebDriver. It landed at the site home page, with no video element; it did not retain the player URL or start the channel in this test.
- No account credentials, cookies, or program video were recorded. Headless results may differ from the visible browser used on the TV.

## Channel discovery

The rendered EPG's accessible button labels give a promising way to map a channel's displayed name to its current number. Use the user's authenticated guide where practical, and treat labels and DOM structure as changeable: parse and validate defensively, handle virtualization/scrolling, duplicate or regional names, missing data and unavailable channels, and retain an explicit configurable override. Do not equate the order of rendered elements with channel numbers. The observed guide agrees with the example URL for channel 13, but we did **not** establish that the URL plays ATV or how numbers behave after reordering.

Magenta publishes a [numbered channel list](https://www.magenta.at/content/dam/magenta_at/pdfs/consumer/senderliste/Senderliste_Magenta_TV.pdf), useful as a reference or manually verified fallback. A user-provided [senderinfo.de PDF](https://www.senderinfo.de/SenderlisteID4.pdf), branded Magenta TV and dated October 2026, lists Magenta HD 10, ORF 1 HD 11, ORF 2 Wien HD 12, ATV HD 13, and PULS 4 HD 14 on page 3. All five agree with the unauthenticated EPG labels observed above. It is hosted by a third party, not Magenta; the server certificate could not be verified on the Futro, and its nine pages appear image-based in Firefox, which makes automatic extraction fragile. This comparison does not establish that the player URL uses the same mapping after login or reordering. Magenta says [channel ordering and favorites are customizable and stored in the account](https://www.magenta.at/faq/entry/~magenta-tv~einstellungen/~TV_Profile_und_Favoriten~master). Whether this changes the `channelNumber` URL parameter still needs an account experiment. Package and regional differences also require validation.

The independent [iptv-org Magenta Austria EPG adapter](https://github.com/iptv-org/epg/tree/master/sites/tv.magenta.at) contains a channel catalog with numeric `station_id` values and names. These are EPG identifiers, **not demonstrated to be player channel numbers**. Its [open issue reports 403/500 failures](https://github.com/iptv-org/epg/issues/3306), so it is evidence of prior EPG work and fragility, not a supported or reliable integration API. No official browser automation or channel lookup API was identified in this research.

## Login and remote control

Magenta documents signing in using [Mein Magenta credentials](https://www.magenta.at/tv/so-funktioniert-magenta-tv). A promising approach is interactive sign-in in a dedicated, persistent Firefox profile owned by the tv-formic user, leaving session and password handling to the browser. Restrict profile access and provide a clear reauthentication and logout/reset path; do not put passwords, tokens or cookies in channel configuration, logs or command-line arguments. Whether Magenta keeps the session across browser restarts and whether the existing tv-formic Firefox profile architecture can accommodate this must be tested. A persistent profile holds sensitive session data even if no password is saved.

Magenta's [web TV guide instructions](https://www.magenta.at/faq/entry/~technische-anfrage~fernsehen~magentatv-tipps/~tvguide~master) describe selecting live TV from the guide, while its [TV Box update notes](https://www.magenta.at/faq/entry/~magenta-tv~allgemein/~MagentaTV-Update~master) describe full keyboard navigation **for the TV Box**. Those box instructions do not establish browser keyboard shortcuts. No verified third-party remote-control implementation or official browser keyboard shortcut list was found. Test browser focus order, accessible controls, actual play/fullscreen interaction and Home recovery separately; do not assume ORF's F/Space sequence applies to Magenta. Avoid repeated automated retries and handle sign-in, unavailable channels and player errors visibly.

The [official FAQ](https://www.magenta.at/tv/tv-faq) lists recent Firefox, Chrome, Edge and Safari for PC/Mac, but lists Windows and macOS rather than Linux. Firefox on this Linux Futro may work, but is not confirmed as officially supported. The same FAQ specifies a qualifying Magenta Internet connection or mobile tariff, with channel availability depending on the package. The browser remains responsible for playback policy and any DRM; do not infer playback support from a loaded EPG.

## Follow-up with an eligible account

1. Sign in interactively on the actual TV browser and establish whether the direct URL plays channel 13 and whether startup needs an explicit action.
2. Compare the signed-in EPG labels, displayed order and player URLs before and after changing channel order; check a regional channel and an unavailable channel. Restore any changed preferences.
3. Restart the browser and device to test session persistence and reauthentication; verify logout and profile removal.
4. Observe keyboard focus, play/pause, fullscreen, browser playback state, Home recovery and long-running behavior in the actual visible session. Test video and audio on the Futro; record the specific failure if Linux, network, entitlement or DRM prevents playback.
5. If feasible, build fixture-based tests for mapping and URL handling, then repeat against the real account. Avoid treating the EPG's public list as proof of entitlement.
