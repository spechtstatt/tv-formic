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
2. Open the official Magenta TV web app and sign in interactively with Mein
   Magenta credentials. Do not put credentials in the tv-formic mapping file,
   source URL, shell arguments, or logs.
3. If the eventual browser integration uses a dedicated persistent profile,
   keep that profile private to the application user. Magenta session cookies
   are sensitive even when the password is not saved. This standalone helper
   does not create or manage browser profiles or sessions.
4. Verify one channel at a time: find its exact EPG label, select it in the
   official player, confirm picture and audio, then record the player URL's
   `channelNumber` as an explicit mapping. Do not infer the player number from
   guide order or the guide label alone. Check regional variants, package
   entitlement, and any customized ordering before adding mappings.
5. To end the session, use Magenta's logout control in the same browser
   profile. To remove the app's local session data, close the browser and
   remove that dedicated profile using the browser's profile-management tools.
   A future launch may require signing in again; expiry and persistence across
   restarts have not been verified here.

tv-formic does not accept or store a Magenta username/password, and there is no
dedicated `magenta login` command yet. The Futro startup uses the same
owner-only Firefox profile on each launch, so Firefox can retain its own
cookies/session. Enter credentials only in Magenta's official sign-in page and
decline Firefox's password-save prompt if you do not want its password manager
to store them. An interactive command that opens the official login page and
returns to the dashboard is tracked in milestone `v0.1.2` (#64); it still needs
real-account validation.

Playback on Linux, DRM behavior, browser keyboard controls, session
persistence, channel reordering effects, and account-specific entitlements
remain unverified. See the [browser experiment](../experiments/2026-12-25-magenta-tv-browser.md)
for the public guide observations and manual account validation checklist.
