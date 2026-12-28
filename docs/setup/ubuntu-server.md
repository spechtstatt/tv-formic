# Ubuntu Server installation

This is the first installer backend. It supports Ubuntu 22.04, 24.04 and 26.04 LTS, plus Ubuntu 26.10, identified by `ID=ubuntu` and `VERSION_ID` in `/etc/os-release`; other distributions and Ubuntu versions are rejected. Ubuntu 26.10 is an interim release and the installer has not yet been validated on a clean installation of that release. The same `install.sh` entry point is intended to dispatch to additional distribution backends later.

## Before installation

- Start from a checked out tv-formic source tree on a supported Ubuntu Server installation with systemd and APT.
- Choose an existing, unprivileged local user for the TV session. The service runs as that user, not as root.
- Confirm the attached TV/display and choose a virtual terminal that can be taken over. The default is tty7. Starting the service replaces the login prompt on that terminal.
- Ensure the host can install packages from its configured Ubuntu repositories. The installer does not change networking, boot targets, user accounts, Firefox profiles, or provider credentials.
- Review the provider lineup and local channel configuration before enabling the unit. The included experimental Magenta mapping is copied locally but its candidate channel numbers and playback are unverified.

## Commands

```sh
./install.sh check
sudo ./install.sh install --user <tv-user> --tty 7
sudo ./install.sh update
```

Use `sudo ./install.sh install --user <tv-user> --tty 7 --enable-service` only after deciding that the service should start immediately and take over the selected terminal. After pulling code changes into the checkout, use `sudo ./install.sh update`; it does not run APT, modify `/etc/tv-formic`, or change the service unit. It restarts `tv-formic.service` only when that service is active. `--dry-run` prints the planned install, update or uninstall actions. `./install.sh check` reports the supported distribution and required host tools without making changes.

The preflight reports the supported OS release, whether APT/systemd tools are present, whether root privileges are available, and the planned package, configuration, application, and service changes. Missing packages are installed during `install`; preflight does not run APT or alter the host.

Installation creates `/opt/tv-formic/venv`, installs the checked out project into it, copies the session helpers into `/opt/tv-formic/tools/futro-test-lab`, links `/usr/local/bin/tvf` to the virtual environment's CLI, and installs a systemd unit at `/etc/systemd/system/tv-formic.service`. The unit template is rendered with the selected local user's name and virtual terminal; systemd supplies that user's home directory at runtime. Both install and update build from a temporary copy of the checkout, avoiding root-owned packaging artifacts in the source tree. An existing unrelated `/usr/local/bin/tvf` is left untouched and causes installation/update to stop with an error.

The installer installs Python, Xorg, xinit, Openbox, Firefox, MPV, xrandr utilities and curl from APT. Ubuntu's package index does not currently list a standard `geckodriver` package, so the installer does not add an unverified repository or fetch a binary. Install a trusted geckodriver release compatible with the installed Firefox and make it available on the session user's `PATH` before using Firefox provider playback. The graphical stack and browser playback have not been verified by this installer on a fresh machine.

Configuration is initialized at `/etc/tv-formic/channels.json` and the optional Magenta mapping at `/etc/tv-formic/magenta-channels.json`. Existing configuration is preserved on reinstall. The service runs with those paths and a private persistent Firefox profile owned by the selected user. Provider sessions remain in Firefox. When an administrator uses `tvf magenta login`, Magenta credentials are stored separately in the selected user's owner-only local state directory; they are not copied into configuration or source control.

After installation, inspect the unit and run diagnostics as the TV session user:

```sh
sudo systemctl cat tv-formic.service
sudo -u <tv-user> /opt/tv-formic/venv/bin/tvf config validate
sudo -u <tv-user> /opt/tv-formic/venv/bin/tvf doctor
sudo systemctl enable --now tv-formic.service
```

The `tvf` command is available to all users through `/usr/local/bin/tvf`; the
link targets the application virtual environment. Run it as the TV session
user so it can access the private control token and provider credentials.

Remote service operations may require administrator privileges. For day-to-day inspection and recovery, use `tvf status`, `tvf channels status`, `tvf doctor`, `tvf logs`, `tvf provider login <name>`, `tvf magenta login`, `tvf magenta home`, `tvf magenta forget`, `tvf channel retry <id>`, and `tvf playback recover` as the session user.

For `tvf status`, `tvf channels status`, and `tvf config validate`, exit code `0` means the request completed successfully and `1` means the app or local validation returned an error. `tvf doctor` returns `0` when all reported checks are healthy and `1` when a check needs attention. `tvf service` returns systemd's exit code; command-line usage errors return `2`.

Uninstall with `sudo ./install.sh uninstall`. It removes the service unit and `/opt/tv-formic`; it preserves `/etc/tv-formic`, the selected user's Firefox profile, and the local Magenta credential file. Run `/opt/tv-formic/venv/bin/tvf magenta forget` before uninstalling if the credential file should also be removed. No automatic rollback of installed APT packages is attempted.

## Current limitations

The installer has not been run on a clean Ubuntu Server VM. Package availability, unit startup, boot recovery, display geometry, audio, DRM, remote sign-in and provider playback still need target-system verification. It does not configure audio services or hardware decoding, alter Netplan, create users, grant passwordless sudo, or install other distributions.
