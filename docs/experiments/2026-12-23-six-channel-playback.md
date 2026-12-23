# Six-channel playback experiment

Date: 2026-12-23, approximately 20:45–21:00 UTC. These observations apply to the Futro's connection and the programmes available at that time; they are not guarantees of future availability or legal permission to redistribute streams.

## Method and limitations

The Futro ran Firefox Snap in the existing Xorg/Openbox session and MPV on the same display. The agent controlled the session over SSH and inspected local screenshots. For direct streams, MPV also ran a bounded 60-video-frame check with null audio and video outputs. This confirms short decoding progress, not sustained playback. France 24 and 3sat were subsequently displayed full-screen with MPV and screenshots were inspected. ORF 1 and ORF 2 were inspected in the official browser player. No screenshot is included in the repository.

The attached monitor has no verified speakers. Audio tracks were detected by MPV, but audible sound was not tested. No sustained stability, power consumption, Firefox hardware decoding, startup time benchmark or actual television output was measured. Several probes ran concurrently, so their timings are not clean performance measurements. Screenshot evidence cannot by itself prove uninterrupted motion. The user watched during the experiment and reported that playback looked smooth; the observation was not attributed to a specific channel or measured over a prolonged period.

## Results

| Channel | Route and observation | Status at test time |
| --- | --- | --- |
| ORF 1 | [Official ORF Live page](https://on.orf.at/live?channel=orf1), Firefox with the existing Widevine-enabled profile. The autoplay warning appeared; after interacting with Play and a pre-roll advertisement, a screenshot showed live ORF 1 video. A loading indicator appeared briefly and later disappeared. | Picture confirmed; automatic startup and stability remain open. |
| ORF 2 | From the same ORF Live page, selected the channel 2 control. A screenshot showed ORF 2-branded video and the current programme. | Picture confirmed after an interactive switch; unattended switching remains open. |
| ARTE Français | [Official French live page](https://www.arte.tv/fr/direct/) showed “Direct non disponible”, including after declining optional cookies. A separately discovered [French HLS URL](https://artesimulcast.akamaized.net/hls/live/2031003/artelive_fr/index.m3u8) returned HTTP 403 to MPV. | Unavailable by the two tested paths at this moment; cause not established. |
| France 24 Français | [HLS stream on the France 24 domain](https://live.france24.com/hls/live/2037179/F24_FR_HI_HLS/master_5000.m3u8), discovered through a public directory. MPV decoded 60 frames; its log reported H.264 1920 × 1080 at 25 fps and an AAC audio track. A separate full-screen screenshot showed the France 24 logo and French text. The broadcaster displayed an on-screen notice that an incident affected its usual programming. | Picture confirmed through MPV; broadcaster content was affected by its own reported incident. |
| ZDF | The [direct HLS URL](https://zdf-hls-15.akamaized.net/hls/live/2016498/de/high/master.m3u8), discovered in a public playlist, returned HTTP 403 to MPV. On the [official live page](https://www.zdf.de/live-tv), after declining optional cookies and selecting live playback, ZDF explicitly reported that the current content could only be shown in Germany for rights reasons. | Current tested content unavailable from this connection; other programmes or authorized sources may differ. |
| 3sat | [ZDF-hosted HLS endpoint](https://zdf-hls-18.akamaized.net/hls/live/2016501/dach/high/master.m3u8), discovered in a public playlist. MPV decoded 60 frames; the selected video was H.264 1280 × 720 at 50 fps, with an AAC German audio track. A separate full-screen screenshot showed the 3sat logo and video. | Picture confirmed through MPV; sound and long-term reliability untested. |

ARTE, ZDF and 3sat URLs were discovered through public directories such as [IPTV-org](https://github.com/iptv-org/iptv/blob/master/streams/fr.m3u) and [Free-TV](https://github.com/Free-TV/IPTV/blob/master/lists/germany.md). A URL hosted on a broadcaster-named delivery domain and a successful response do not by themselves establish a supported public integration or future rights. The France 24 domain URL was likewise discovered in a public listing, not supplied by an official integration API. Confirm provider terms before using any direct endpoint in the application. No geographical or access restriction was bypassed.

## Follow-up: ARTE Deutsch

The German-language [official ARTE live page](https://www.arte.tv/de/live/) showed “Live-TV nicht verfügbar” on the Futro. The tested [German HLS URL](https://artesimulcast.akamaized.net/hls/live/2030993/artelive_de/index.m3u8) returned HTTP 403 to MPV. The page did not state a reason, so neither result establishes why playback failed or whether it will fail for other programmes or at other times.

## Follow-up: Windows comparison

The user initially reported that ARTE appeared to work in Microsoft Edge on a Windows 11 notebook on the same Wi-Fi, but subsequently clarified that the notebook was playing an on-demand movie rather than the live stream. The user then tested the live stream on the notebook and reported the same unavailable message. The two devices therefore produced the same visible result on the live page; the reason is not established. A new, separate Firefox profile on the Futro also showed “Direct non disponible” at `https://www.arte.tv/fr/direct/`, after declining optional cookies. A locally extracted Chrome could not start because its sandbox helper was not installed with the required privileges; no comparison result can be inferred from that failure. Further investigation should respect provider restrictions and consider programme-dependent availability. The tested HLS URL returned HTTP 403 over IPv4; that observation is not proof of the reason or of the path used by the browser.

ARTE Boutique's [Linux offline-player instructions](https://support.boutique.arte.tv/hc/fr/articles/18215643981596-Utilisation-du-lecteur-hors-ligne-sous-Linux) describe its separate offline VOD player; they do not establish support for ARTE live.

## Implications for tv-formic

- Four of the six candidates produced identifiable pictures in this short test: ORF 1 and 2 through Firefox, France 24 and 3sat through MPV. ARTE and ZDF need further investigation or another authorized source; a 403 alone must not be labelled definitively as geoblocking.
- Browser startup and advertising can require interaction and delay playback. Successful switching within ORF's current browser page does not establish a stable automation API.
- The UI should distinguish observed unavailability from unknown or stale results and permit later retries; a single programme-specific restriction should not permanently mark an entire channel unavailable.
- Direct MPV streams provide useful candidates for the first UI, but need audio on the Sony TV, longer runs, restarts, changing programmes and recovery tests. Channel source selection must remain replaceable.
