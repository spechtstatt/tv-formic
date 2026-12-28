# tv-formic

A small, accessible television interface for Linux. Development defaults to an **offline simulation**; an opt-in mode can play configured MPV streams and official browser-provider pages. The [system specification](docs/SPECIFICATION.md) describes the longer-term goal.

## Get the prototype

The current prototype is being developed in the [v0.1.2 milestone](https://github.com/spechtstatt/tv-formic/pulls), which is not yet merged into `main`. To try the milestone from a fresh clone, fetch and check out the milestone branch:

```sh
git clone https://github.com/spechtstatt/tv-formic.git
cd tv-formic
git switch --track origin/milestones/v0.1.2
```

GitHub access requires an account with repository access if the repository is private. While a change is still in a separate PR, check out that PR's head to try it; the milestone contains the change only after its PR is merged. Once the milestone reaches `main`, use the default branch instead.

## Run the simulated dashboard

From the repository directory, you need Python 3.10 or later and a current browser on the same computer. The development slice has been tested on Ubuntu; Windows and macOS have not yet been verified. Downloading the repository needs network access; after that, simulation needs no television, remote, provider account, network access or third-party Python packages.

On Linux or macOS:

```sh
python3 -m tvformic
```

On Windows, if the Python launcher is installed:

```powershell
py -3 -m tvformic
```

Use the same Python executable with `--version` to check that it is at least 3.10. On systems where `python3` or `py` is not available, use the appropriate Python 3 executable instead.

Open the printed address, normally `http://127.0.0.1:8765/`. Alternatively use `python3 -m tvformic --open` to ask the operating system to open a browser. Use `--port 0` to choose an available port and `--config /path/to/channels.json` to load a different configuration. Stop the server with Ctrl+C in the terminal.

The server listens only on the local loopback interface and is a development tool, not an authenticated remote administration service. Don't expose it to other devices or the internet. The default mode does not start MPV or a browser provider. The app remembers the last selected channel ID and any active one-hour unavailable cooldowns in `$XDG_STATE_HOME/tv-formic/state.json` (or `~/.local/state/tv-formic/state.json`) and restores them on restart; it does not automatically start the last channel. Provider credentials are never stored in channel configuration; the explicit Magenta CLI flow stores them in a separate owner-only file.

Use arrow keys to navigate the menu, Enter to start the selected channel, Page Up/Down to change channels, and Home, Escape or M to return to the menu. The loading view appears while player operations run in the background; Back and Home can cancel a pending selection. A failed channel returns to the accessible dashboard with an unavailable status and reason held in private local state. Retryable failures expire after one hour. Repeated failures escalate to a persistent needs-attention state that an operator clears with `tvf channel retry <id>`. No background probes are run across the channel list. A brief failure message returns automatically to the dashboard. For ORF, tv-formic tabs to the official player's video control, enters fullscreen, and sends Space to start playback; it reports success only after video advances. Home stops playback and returns to the dashboard. The screen clearly identifies simulated playback. Some keys need focus in the browser window.

## Install on Ubuntu Server

The initial installer supports Ubuntu Server only. From a checked out source tree, run `./install.sh check`, then review [the Ubuntu Server installation guide](docs/setup/ubuntu-server.md). Installation needs root access and the name of an existing, unprivileged user who owns the local graphical session:

```sh
sudo ./install.sh install --user <tv-user>
```

The service is installed disabled. Review the rendered unit and display configuration before enabling it with `sudo systemctl enable --now tv-formic.service`. Add `--enable-service` to the install command only when the chosen virtual terminal and attached display are ready for the service to take over. Configuration is kept in `/etc/tv-formic`; uninstall preserves it and the user's Firefox profile.

After pulling source changes into the checkout, run `sudo ./install.sh update` to install the code into `/opt/tv-formic`. This skips APT operations, preserves `/etc/tv-formic`, and restarts `tv-formic.service` only when it is already active. The command requires an existing `/opt/tv-formic` installation.

## Manage a running TV session

The `tvf` command is installed with the application and uses a private, per-user local control token. Run it as the same user as the TV service, including over SSH:

```sh
tvf status
tvf channels status
tvf doctor
tvf logs --since '30 minutes ago'
tvf provider login magenta
tvf magenta credentials set
tvf magenta login
tvf playback recover
```

`tvf provider login <name>` intentionally opens the provider page in the existing Firefox session so a person can complete sign-in or verification there. Magenta credential storage and browser login are separate: `tvf magenta credentials set` prompts and stores credentials without opening Firefox; `tvf magenta login` explicitly submits the saved values to the official page. Normal Magenta playback may make one automatic sign-in attempt when needed. Use `tvf magenta forget` to remove the local copy. When a visible manual provider page is open, `playback recover` closes it and returns Firefox to the dashboard. `tvf channel retry <id>` explicitly retries a tile requiring operator attention. `tvf config validate` checks the local channel and provider mapping configuration.

## Test direct streams with MPV (Linux)

The optional direct mode starts a separate full-screen MPV window for configured `mpv` sources. Install MPV and run the command inside the authorized graphical session, or from an SSH session configured to access that session's display and audio. For example:

```sh
python3 -m tvformic --mode direct
```

Open the printed local address in the same graphical session and select France 24 Français or 3sat. While MPV has focus, Page Up/Down changes channel; Home, Escape or M stops the player and returns to the dashboard. MPV and the dashboard run as the current user. Direct mode has been developed on Linux and depends on a working graphical and audio session; it is not an authenticated remote administration interface.

ORF browser sources use the official provider page in a second tab of the **already running, authorized Firefox profile**. To enable them, Firefox must be launched at session startup with Marionette, for example:

```sh
firefox --no-remote --marionette --profile /path/to/authorized/firefox-profile \
  --kiosk http://127.0.0.1:8765/
```

Install `geckodriver` and keep it available on `PATH`. Start tv-formic in the same X11 session with `python3 -m tvformic --mode direct`; use the actual local URL printed by the server. Firefox must be started with `--marionette` before selecting an ORF channel, and the dashboard must be open in that Firefox window. tv-formic attaches geckodriver to Firefox on the loopback interface, opens and closes only its own provider tab, and leaves Firefox running. When ORF shows its autoplay prompt, tv-formic tabs to the video element, presses F to enter player fullscreen, then Space to start it. It confirms advancing video before reporting playback. If focus or playback fails, the channel is marked temporarily unavailable and tv-formic returns to the dashboard automatically. A pre-roll advertisement may play before the live programme; tv-formic does not reload the provider page or replay ads. Home, Escape, M and Page Up/Down are captured as tv-formic actions while the provider tab is active. The provider remains responsible for ads, Widevine, sign-in and geographic restrictions. Browser playback needs a local X11 display for remote keys. Simulation remains the default and does not access configured URLs. Playback availability, audio, hardware decoding and recovery can vary by machine, programme and network. Errors are reported generically in the UI and local diagnostics; source URLs are not intentionally logged.

Magenta TV Austria has a separate provider adapter and two clearly marked experimental tiles, ATV and a second ORF 1. Their candidate numbers (13 and 11) come from observed public EPG labels, not verified player mappings. The Futro session passes `config/magenta-channels.experimental.json` with `--magenta-mapping` so these URLs can be tried; playback still requires an eligible account/network and may reject the candidates. Use an empty mapping or a verified local mapping for other setups. See [Magenta setup and current validation limits](docs/providers/magenta-tv.md). Magenta playback and persistent sign-in have not yet been verified on Linux or on an eligible Magenta connection.

For a single X11 display, install `x11-xserver-utils` to provide `xrandr`. When a browser channel is selected, tv-formic attempts to create a virtual monitor matching the connected display, prepares playback there and moves the player to the real display. It removes its virtual monitor and restores the original framebuffer on normal shutdown. If XRandR is unavailable, the configuration is unsupported, or multiple physical displays are connected, it uses the regular browser view. The staging approach remains experimental; changing display connections while tv-formic runs and unclean termination have not been verified.

For automatic mouse pointer hiding on X11, install Ubuntu's `unclutter` package, which provides `unclutter-classic`. In direct mode tv-formic starts it for the local display and stops its own process on shutdown. The pointer disappears after two seconds without movement and returns when moved. MPV uses the same idle timeout. If the utility is unavailable, playback continues normally and the pointer may remain visible.

## Configuration and translation

Edit a copy of [config/channels.json](config/channels.json) and pass it with `--config`. `language` is `fr` or `de`; missing or unsupported values fall back to French, with a warning for unsupported values. Interface strings are in [tvformic/i18n.py](tvformic/i18n.py); channel names and provider pages are not translated automatically. Restart the server after changing the file.

Each entry has a stable `id`, a `name`, an optional local `icon` (such as `icons/orf1.png`, relative to the configuration file; PNG, JPEG and WebP files under its `icons` directory only; initials are used as fallback) and a `source`. Keep channel IDs as lowercase ASCII slugs such as `orf1`; use a regional suffix like `orf2-tirol` when editions materially differ. IDs belong to tv-formic and remain stable across provider, name, URL or ordering changes. The optional dashboard `number` is not a provider lineup number. A source may use a direct URL as before or name a provider channel, such as `{"engine":"browser","provider":"orf","channel":"orf1"}`. Provider channel IDs are resolved by that provider; unknown or ambiguous IDs fail as unsupported instead of guessing. Existing direct URLs, including older ORF URLs, remain supported. The included stream URLs are metadata from the Futro experiment and are **not opened in simulation mode**. They may change or require provider permission. Do not put credentials or access tokens in configuration or source control: MPV receives configured URLs as process arguments, which may be visible to local users. For a simulated unavailable channel use, for example:

Dashboard images are optional. Place PNG, JPEG or WebP files (up to 2 MB each) in an `icons` folder beside your configuration file, then set `thumbnail` to a larger image and `symbol` to a smaller logo, for example:

```json
"thumbnail": "icons/france24.jpg",
"symbol": "icons/france24-logo.png"
```

The thumbnail fills the channel tile with the symbol overlaid; the name is not repeated beside it. An optional `number` (unique integer from 1 to 999) appears on the tile and can be typed on the keyboard to start that channel from the dashboard or switch to it during playback. Numbers are assigned explicitly and do not change when channels are reordered. For a number that is also the prefix of another configured number, wait 1.2 seconds to select the shorter number, or enter the remaining digits. An unknown number has no effect; configurations without numbers continue to work. Choose images that make the channel recognizable. The loading view shows the selected artwork at full brightness briefly, then dims it, fades in a progress circle over the image, and fades in the localized connection message below it; assistive technology receives the loading status immediately. It uses the symbol, thumbnail, legacy icon, or an app-designed name card, in that order. Existing `icon` settings continue to work as the tile image when no thumbnail is configured. The name card also appears when an image fails to load. Set `tile_style` to `red`, `blue`, `dark`, or `slate`. Optionally set `tile_title` and `tile_subtitle` for the larger title and smaller subtitle on generated cards. The title falls back to the existing `tile_label`, then to the channel's display name; the subtitle is optional. Channel names identify their respective channels and do not imply affiliation, sponsorship or endorsement. See [optional image guidance](config/icons/README.md).

```json
{"id": "test", "name": "Test", "icon": null,
 "source": {"engine": "simulated", "simulate": "unavailable"}}
```

Select it, wait for the failure, then press Enter to retry or Home to return to the menu. A simulator result is not a real channel availability measurement.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

On Windows, use `py -3 -m unittest discover -s tests -v` if `python3` is not available.

The controller, configuration, simulator and local HTTP boundary have offline tests. Tests against actual providers and the target TV are separate and have their own limitations; see [experiments](docs/experiments/).
