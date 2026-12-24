# tv-formic

A small, accessible television interface for Linux. The first development slice is a **simulation**: it displays channel names and interaction states, but does not play live streams or check real channel availability. The [system specification](docs/SPECIFICATION.md) describes the longer-term goal.

## Get the prototype

The simulator is currently in [PR #15](https://github.com/spechtstatt/tv-formic/pull/15), targeting the `v0.1.0` milestone branch; it is not yet on `main`. To try the PR from a fresh clone while it is under review:

```sh
git clone https://github.com/spechtstatt/tv-formic.git
cd tv-formic
git fetch origin pull/15/head:try-simulator
git switch try-simulator
```

GitHub access requires an account with repository access if the repository is private. Once the prototype is merged, check out the branch containing it instead of the PR head. Running `git switch main` only gives you the prototype after the milestone itself reaches `main`.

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

The server listens only on the local loopback interface and is a development tool, not an authenticated remote administration service. Don't expose it to other devices or the internet. Real MPV and browser playback, audio, unattended startup, live availability checks and state persistence are not yet implemented.

Use arrow keys to navigate the menu, Enter to select or retry, Page Up/Down to change channels, and Home, Escape or M to return to the menu. The screen clearly identifies simulated playback. Some keys need focus in the browser window.

## Configuration and translation

Edit a copy of [config/channels.json](config/channels.json) and pass it with `--config`. `language` is `fr` or `de`; missing or unsupported values fall back to French, with a warning for unsupported values. Interface strings are in [tvformic/i18n.py](tvformic/i18n.py); channel names and provider pages are not translated automatically. Restart the server after changing the file.

Each entry has a stable `id`, a `name`, an optional local `icon` (such as `icons/orf1.png`, relative to the configuration file; PNG, JPEG and WebP files under its `icons` directory only; initials are used as fallback) and a `source`. The included source URLs are metadata from the Futro experiment and are **not opened in simulation mode**. They may change or require provider permission. Do not put credentials in configuration or source control. For a simulated unavailable channel use, for example:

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
