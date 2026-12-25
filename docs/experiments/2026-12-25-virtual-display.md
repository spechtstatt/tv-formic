# Virtual display staging experiment

Issue #23 investigates hiding the ORF page while its player starts on a single physical display. The proposed approach is to prepare the provider in an off-screen area of the same X desktop and present its window on the TV when ready.

On the Futro S740, Xorg reported one connected output, HDMI-1 at 1280×800. Using a temporarily extracted `xrandr` from Ubuntu's `x11-xserver-utils` package, the running X server accepted a 2560×800 framebuffer. `xrandr --setmonitor TVFORMIC-VIRTUAL 1280/340x800/210+1280+0 none` then reported a second monitor without a physical output. Both changes were reverted after inspection; HDMI-1 was restored to 1280×800.

This confirms that X accepts the virtual monitor configuration. It does **not** establish that Openbox can keep a Firefox window there, that ORF's fullscreen player will remain on that virtual monitor, or that its DRM video can be transferred to the real display without disruption. The present browser adapter uses tabs in the same window, so it needs a separate provider window before this approach can be tested. No user-visible staging behavior is implemented yet.

The next experiment should use a disposable provider window, confirm its position and fullscreen behavior, start the official ORF player, and observe whether moving the window to the real output preserves playback and remote-key control. Restore the original X geometry and dashboard on all failure paths. Avoid logging provider credentials or committing programme screenshots.

A subsequent standalone WebDriver experiment opened ORF 1 in a separate Firefox window on the virtual monitor, focused the player, and started fullscreen video. Moving the window to x=0 preserved fullscreen and video time advanced over the following five seconds. The first attempts through the application failed while attaching to Firefox after the standalone sessions; the integration and its failure cleanup are not yet verified. The prototype uses a temporary opt-in environment variable and fixed 1280×800 geometry, so it is not suitable for general deployment. The original screen geometry and milestone application were restored after the attempt.
