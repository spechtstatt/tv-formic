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
2. The current recovery command can be run from the tv-formic checkout as the
   same Linux user that owns the running tv-formic process and Firefox profile:

   ```sh
   python3 -m tvformic magenta login
   ```

   It asks for the Mein Magenta username and password in the SSH terminal; the
   password is not echoed. Do not put credentials in shell arguments, the
   channel mapping file, environment variables, or logs. tv-formic submits
   them only to the visible official `https://tv.magenta.at/` sign-in form.
   The command requires the direct-mode tv-formic service to be running on its
   default local port and Firefox to be attached with Marionette.
3. If Firefox's Password Manager asks whether to save or update the login,
   accept that prompt on the TV screen. tv-formic does not write Firefox's
   password database itself. Firefox stores passwords in its profile, and
   session cookies remain sensitive even when the password is not saved. The
   profile must be the same persistent profile used by the TV service.
4. If the automatic form flow cannot continue, the official Magenta sign-in
   page remains visible so a person can finish the login or any extra
   verification there. When done, return to tv-formic over SSH with:

   ```sh
   python3 -m tvformic magenta home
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
   A future launch may require signing in again; expiry and persistence across
   restarts have not been verified here.

The CLI holds the entered values only while submitting the form and does not
persist them. Firefox can retain its own saved login and session in its
owner-only profile; the browser can make one submit attempt when that profile
autofills the official sign-in form. The CLI uses a short-lived, owner-only
local control token, and the control API listens on loopback only. These flows
have not yet been validated against an eligible Magenta account. Provider
changes, extra verification, account eligibility and Firefox's save-password
prompt may require on-screen interaction.

Ordinary playback failures must return to the simple tv-formic dashboard and
show the localized unavailable state. They must not leave the TV displaying
the Magenta sign-in page. Opening the provider page is reserved for an
administrator who explicitly starts a login flow from the CLI. The intended
general CLI will let that administrator bring Firefox forward to sign in
manually, use Firefox's saved login, or complete an extra provider challenge;
after successful sign-in it returns to the dashboard. These general CLI
commands are proposed behavior and are not yet implemented by the current
`python3 -m tvformic` interface:

- `tvf channels status` reports each affected tile's state, observed reason,
  and remaining cooldown.
- `tvf doctor` summarizes service, browser, configuration and provider issues
  with their impact and a suitable next action.

Playback on Linux, DRM behavior, browser keyboard controls, session
persistence, channel reordering effects, and account-specific entitlements
remain unverified. See the [browser experiment](../experiments/2026-12-25-magenta-tv-browser.md)
for the public guide observations and manual account validation checklist.
