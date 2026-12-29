# Magenta TV Austria provider mapping

The provider helper in `tvformic.magenta` parses rendered EPG accessibility
labels and turns an explicitly configured player channel number into
Magenta's official web-player URL. A candidate may be marked experimental when
it is not confirmed in an authenticated player. It does not sign in, fetch
streams, inspect private endpoints, or decide that a public EPG number is a
valid player number. No channel catalog or number is enabled by default.

## Mapping file

The loader expects a provider-specific JSON file with this shape:

```json
{
  "channels": {
    "<tv-formic-channel-id>": {
      "guide_name": "<exact displayed name, optional>",
      "player_channel_number": 1,
      "experimental": false
    }
  }
}
```

Replace the example placeholders with a channel ID already used by tv-formic,
the exact name shown by the current account's EPG if useful for operator
reference, and a player number verified by actually playing that channel on an
eligible account and network. The number above is illustrative syntax only.
Store this file in a user-owned configuration directory with permissions
restricted to that user. It contains channel preferences, not credentials.
The optional `experimental` boolean records that a player number is only a
candidate. It does not change resolution behavior; it makes the reason for
trying the number explicit in the configuration. The repository's
`config/magenta-channels.example.json` intentionally contains an empty channel
map. The separate `config/magenta-channels.experimental.json`
contains two candidate mappings from the public EPG observations (ATV HD 13,
ORF 1 HD 11), with `experimental: true`. They are deliberately not called
verified player numbers: the EPG's displayed numbers may not be accepted by
the player, especially with a different package or customized channel order.
Use the candidate file only to try the two marked dashboard tiles.

`MagentaProvider.from_json(path)` validates the file. `resolve(channel_id)`
fails with `UnmappedMagentaChannel` until an explicit number is configured.
It returns a `ProviderSource` containing only
`https://tv.magenta.at/player/live?channelNumber=<number>`. To enable a
candidate mappings at runtime, start direct mode with
`python3 -m tvformic --mode direct --config /path/to/channels.json --magenta-mapping /path/to/magenta-channels.json`.
A channel entry refers to the app-owned ID and provider-owned key separately:

```json
{
  "id": "orf1",
  "name": "ORF 1",
  "source": {"engine": "browser", "provider": "magenta", "channel": "orf1"}
}
```

This example shows configuration shape only. With the optional experimental
mapping file, the two candidate player URLs are tried. Without a local mapping,
the channel reports unsupported. The runtime
policy recognizes the Magenta onboarding route observed during the public test
and reports provider access as required; it does not identify whether the cause
is sign-in, subscription, or account eligibility. EPG labels can be
parsed with `parse_epg_accessible_label(s)` and matched exactly with
`resolve_guide_channel`; an explicit guide-number override is available for
ambiguous display names. Guide discovery is kept separate from player mapping
on purpose.

## Sign-in and session setup

1. Use a supported desktop browser and an eligible Magenta Internet
   connection or Magenta mobile tariff. Channel availability also depends on
   the active TV package.
2. Store credentials using the Magenta-specific CLI as the same Linux user
   that owns the running tv-formic process and Firefox profile:

   ```sh
   tvf magenta credentials set
   ```

   The installer links `tvf` into `/usr/local/bin`; run it as the TV session
   user so it can access the private local control token.

   It asks for the Mein Magenta username and password in the SSH terminal; the
   password is not echoed. This command only stores the values; it does not
   open Firefox or submit them. Do not put credentials in shell arguments, the
   channel mapping file, environment variables, or logs.
3. tv-formic stores the credentials in
   `~/.local/state/tv-formic/provider-credentials.json`, with directory mode
   `0700` and file mode `0600`. The file is readable by the TV session user and
   root; it is not encrypted at rest. Firefox may also offer to save the login
   in its profile; session cookies and the Firefox profile remain sensitive.
   The profile must be the same persistent profile used by the TV service.
4. Start the visible login only when you want it:

   ```sh
   tvf magenta login
   ```

   This opens the official `https://tv.magenta.at/` home page in the existing
   Firefox session, focuses and presses Enter on **Anmelden**, then does the
   same for **Benutzername und Passwort**. It fills the saved values, waits for
   **Bestätigen** to become enabled, and submits only to Magenta. The service
   must be running
   with Firefox attached through Marionette. The page remains visible if a
   person needs to finish sign-in or extra verification. When done, return to
   tv-formic over SSH with:

   ```sh
   tvf magenta home
   ```

   Home/Back from the provider browser also returns to the dashboard when a
   Magenta tile is active. The CLI `home` command is the recovery route for a
   sign-in launched directly over SSH.
5. Verify one channel at a time: find its exact EPG label, select it in the
   official player, confirm picture and audio, then record the player URL's
   `channelNumber` as an explicit mapping. Do not infer the player number from
   guide order or the guide label alone. Check regional variants, package
   entitlement, and any customized ordering before adding mappings.
6. To end the session, use Magenta's logout control in the same browser
   profile. To remove the app's local session data, close the browser and
   remove that dedicated profile using the browser's profile-management tools.
   Use `tvf magenta forget` to remove tv-formic's saved password separately.
   A future launch may require signing in again; expiry and persistence across
   restarts have not been verified here.

`tvf magenta credentials set` stores the entered values with owner-only
permissions without starting a browser login. `tvf magenta login` explicitly
submits them. During ordinary Magenta playback, tv-formic makes one automatic
sign-in attempt when it detects the observed authentication page.
`tvf magenta forget` removes the stored credentials. The CLI uses a short-lived,
owner-only local control token, and the control API listens on loopback only.
These flows have not yet been validated against an eligible Magenta account.
Provider changes, extra verification and account eligibility may require
on-screen interaction.

Ordinary playback failures must return to the simple tv-formic dashboard and
show the localized unavailable state. They must not leave the TV displaying
the Magenta sign-in page. During ordinary playback, tv-formic makes one
automatic submission attempt with the saved credentials, then reports the tile
unavailable if access is still required. Opening the provider page for manual
completion is an explicit administrator action through `tvf provider login
magenta`; it does not change the generic browser path:

- `tvf channels status` reports each affected tile's state, observed reason,
  and remaining cooldown.
- `tvf doctor` summarizes service, browser, configuration and provider issues
  with their impact and a suitable next action.

Playback on Linux, DRM behavior, browser keyboard controls, session
persistence, channel reordering effects, and account-specific entitlements
remain unverified. See the [browser experiment](../experiments/2026-12-25-magenta-tv-browser.md)
for the public guide observations and manual account validation checklist.
