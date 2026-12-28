# FUTRO S740 Ubuntu test setup

Status: a record of the development machine as observed on 2026-12-23, not a tested installer or a production image. The machine identifies itself as a Fujitsu FUTRO S740. Hardware, interface names, Ubuntu packages, Snap behavior and user accounts may differ on another installation.

## Purpose

Make the initial playback and agent-operated test setup reproducible without assuming that today's machine is the only one. Application deployment, unattended remote control and reliable recovery still need a separately tested installation process. Do not copy credentials, Wi-Fi secrets, Firefox profiles or screenshots into the repository.

## What was installed and tested

- Ubuntu with SSH access as an unprivileged local user; Xorg, xinit, Openbox and Firefox Snap for a minimal graphical session; MPV for media playback. A full desktop environment was not required.
- The optional Ubuntu `unclutter` package supplies `unclutter-classic`, which tv-formic starts in direct mode to hide the mouse pointer after two seconds of inactivity. It reappears on mouse movement; the helper is stopped when the application shuts down. On this test Futro, the package binary was extracted into `~/.local/bin`, rather than installed system-wide.
- PipeWire, pipewire-pulse and WirePlumber were installed; the user services were enabled during investigation. The 10.1-inch test monitor did not provide a verified audio output. Audio on the target Sony TV remains untested.
- Firefox uses a dedicated local test profile at `~/snap/firefox/common/tv-formic-test`; DRM playback was manually enabled and Widevine downloaded through Firefox. The profile also holds cookies and any login state. The startup script restricts its top-level permissions to the owner, and Firefox—not tv-formic—handles sign-in. Do not copy the profile into source control. The later tv-formic browser experiment started ORF 1 and ORF 2 using the official player's keyboard controls. ORF's normal access and DRM restrictions apply.
- Host Intel VA-API drivers were not installed. An Intel driver extracted temporarily was used for a successful headless MPV H.264 hardware-decoding test. This was not an installed configuration and Firefox hardware decoding remains unconfirmed. See [the video decoding experiment](../experiments/2026-12-23-video-decoding.md).

## Graphical test session

A systemd service was installed as `/etc/systemd/system/futro-test-lab.service` and enabled. The repository's current session script starts tv-formic in direct mode, waits for its local dashboard, then starts Firefox with Marionette in the persistent profile and opens the dashboard rather than opening ORF directly. The dashboard does not auto-play a channel after reboot. The script can be pointed at another checkout using `TVFORMIC_APP_ROOT`; its default is `~/src/tv-formic`. Its optional Magenta tiles use explicitly marked EPG-number candidates from `config/magenta-channels.experimental.json`, not verified player numbers. The service starts Xorg on a configured virtual terminal and Openbox as the selected local user. This machine's installed unit conflicts with an earlier transient test service and the virtual-terminal login prompt; switching it on interrupts any session currently using that terminal.

The [test lab files](../../tools/futro-test-lab/) are a snapshot of the setup used on this machine. The `futro-test-lab.service.in` file is a template with placeholders for the local user, home directory and application root; it also assumes a configured virtual terminal. It is not an installer and must be rendered and reviewed for the target machine before use. To install the updated session, point the rendered unit's `ExecStart` at `tools/futro-test-lab/session.sh` in the checkout, reload systemd, then restart the service. This interrupts the current graphical session. Test boot and recovery on the new machine before relying on it.

To move this test machine to the installer's `/opt/tv-formic` deployment, run the installer from the desired checkout with the same graphical user and terminal currently used by the test service. For this setup that is tty2. The installer initializes `/etc/tv-formic` from the checkout when those files do not exist, leaves the new service disabled, and uses the existing per-user Firefox profile. Review the rendered unit before switching services:

```sh
sudo ./install.sh install --user "$USER" --tty 2
sudo systemctl cat tv-formic.service
sudo systemctl disable --now futro-test-lab.service
sudo systemctl enable --now tv-formic.service
```

The last two commands interrupt and replace the current display session. After future source updates, rerun the installer from the updated checkout and restart `tv-formic.service`; the installer preserves existing `/etc/tv-formic` configuration. This install path has passed the Futro's installer preflight and dry run, but boot, display and provider playback still need verification after the switch.

For Magenta sign-in, run `python3 -m tvformic magenta login` over SSH from the
same checkout and as the same user that runs the graphical service. It prompts
for the username and hidden password, then submits them through Firefox to the
official Magenta page. Firefox may ask on the attached display whether to save
the login; accept there to store it in Firefox's own Password Manager. Use
`python3 -m tvformic magenta home` over SSH to restore the dashboard afterward.
The CLI does not store credentials itself, and a provider challenge or save
prompt can still need interaction on the attached screen. Do not copy the
Firefox profile or its cookies into the repository.

The local `display.py` uses locally extracted Ubuntu `xdotool` and `libxdo3` packages under `local/`, plus X11 access as the display user. It can inspect the focused window, send keys, wake the screen and capture a screenshot. The original machine's extracted binaries, profile and screenshots are not included. Display access is powerful: it can reveal on-screen information and control the active session. Do not expose X11 over the network; use authorized SSH access. The simple screenshot implementation assumes a 24-bit RGB X11 display, and protected or overlay video may not be capturable.

The Futro test session activates the preferred mode reported by the connected display and disables X11 screen blanking and DPMS for the full TV session. This keeps both the dashboard and active playback visible. When browser playback ends or fails, tv-formic removes its virtual staging monitor and restores the physical display geometry so the dashboard remains on-screen. These settings apply to the tv-formic X session only; they do not change power management for other logins or the operating system outside that session. Run `python3 tools/futro-test-lab/display.py wake` to wake the display manually, or `keep-awake` to reapply the session setting.

## Boot observations and machine-specific changes

After reboot, the machine connected using Wi-Fi, but `systemd-networkd-wait-online` waited for a disconnected Ethernet interface and timed out after two minutes. A Netplan override was installed at `/etc/netplan/90-futro-optional-ethernet.yaml` using the [example file](../../tools/futro-test-lab/90-futro-optional-ethernet.yaml). `netplan generate` completed. **The override has not yet been verified by reboot.** Inspect the actual network configuration and connectivity before adapting it. An optional Ethernet interface should not prevent later use of Ethernet, but this too needs testing. Avoid applying network changes remotely without a recovery plan, as a mistake can sever SSH access.

`thermald` repeatedly failed with `Non mobile platform` and was disabled on this machine. Linux exposed CPU thermal sensors, but thermal behavior and cooling under sustained load have not been verified. This is a machine-specific diagnostic decision, not a general instruction to disable thermal management. Verify platform, firmware, kernel thermal protection and temperatures before deciding what another device needs.

## Work needed for a reusable setup

1. Turn the verified pieces into parameterized, idempotent scripts or packages with explicit user, device, display and network choices; do not hardcode a username, home directory, virtual terminal or network interface.
2. Test installation, reboot, an unavailable network, service restart and rollback on a fresh machine. Preserve unrelated network settings and existing user data.
3. Set up audio and hardware decoding and measure them on the actual TV and target workload. Do not claim that a capability query proves browser decoding uses the GPU.
4. Provide a way to manage the service and run diagnostics remotely with least privilege; avoid running the AI agent as root or adding blanket passwordless sudo.
5. Keep provider accounts and authentication local and secure, and validate display sleep, playback recovery and startup separately.
