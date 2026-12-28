# Agent-operated Futro test environment

Date: 2026-12-23. This is a local experiment, not a deployment procedure or a completed tv-formic component.

## Goal and result

Operate and inspect the Futro's television test display from SSH without asking someone at the display to type commands for each test. The existing Xorg/Openbox/Firefox session runs as an unprivileged local user on a virtual terminal, and a separate SSH session as that same user can access its X11 display (`:0`). A private local test lab was prepared under that user's home directory, outside this repository.

The lab locally extracts Ubuntu's `xdotool` and its library without installing them system-wide. Its `display.py` can report the focused window, send X11 keyboard input, request display wake-up and capture an X11 screenshot. The agent confirmed the active window was ORF Live, captured a 1280 × 800 screenshot showing the live ORF 1 picture, and sent a harmless modifier key. A headless MPV test also decoded a frame of the previously tested Sintel file without taking over the screen. These observations are specific to this session and do not establish that all protected videos or display paths can be captured.

A snapshot of the lab scripts and service configuration is in `tools/futro-test-lab`; the extracted binaries, profile and screenshots remain local machine state. The [setup record](../setup/futro-s740-ubuntu.md) describes the setup and its limits. Screenshots and keystrokes may expose or change private information, so the lab directory is private to the user; use the controls only for authorized testing and coordinate actions that interrupt viewing. X11 access permits broad control of the session and must not be exposed over a network.

## Startup and remaining work

The initial `tv-formic-test.service` and `/tmp` launch script were transient. A replacement system service was subsequently installed and started successfully after one reboot. It uses machine-specific paths and is not yet a portable installer. Service restart, failure recovery and provider autoplay remain to be tested; setup needs administrator privileges but the agent does not need unrestricted root access.

Tests still need a repeatable, isolated way to launch and stop alternative streams, inspect playback status, identify relevant errors and restore the prior viewing session. No channel availability or long-term playback claims follow from the lab setup alone. Browser authentication and DRM must continue through supported provider flows.
