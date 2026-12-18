# Connect MPVpaper Hub to Engine

[Français](CONNEXION_ENGINE.md) · [English](CONNEXION_ENGINE.en.md)

MPVpaper Hub is a separate web application. MPVpaper Engine no longer bundles the Hub: its **Discover** page offers a WebKit browser and local **For you** recommendations. The Hub remains available on its website.

## Engine contract

Engine does not expose the `hub.v1.*` RPC methods. The `mpvpaper-enginectl hub` command can provide the site with a local preference profile. `mpvp://` is an Engine import scheme, separate from the retired bundled Hub.

## Open the Hub with local preferences

The command `mpvpaper-enginectl hub` opens the web Hub in a browser with a local preference summary. To export the optional JSON profile instead:

```bash
mpvpaper-enginectl hub --json > mpvp-profile.json
```

Import this JSON under **Connect Engine** in the Hub. Automatic transfer uses the `#mpvp_profile=` URL fragment, with JSON encoded by `encodeURIComponent` (Python `quote`). The fragment is not sent in HTTP requests and is removed from the address after it is consumed. The profile remains only in the current tab's state; it is not saved on the server, in a cookie, in browser storage, or as a raw library. Reloading or disconnecting clears it.

The version 1 profile contains `version: 1`, `source: "mpvpaper-engine"`, and `preferences: [{tag, weight}]`. The allowed themes and weights are validated by `lib/recommendations.ts`. Profiles over 4 KB, duplicate or extra fields, and incompatible versions are rejected. Engine analyzes local titles and tags with a fixed vocabulary. It does not send filenames, paths, personal identifiers, dates, or detailed history.

Engine summarizes up to 1,000 non-missing rows from its SQLite database without scanning media or starting the playback service. A wallpaper counts once; favorites receive a four-point bonus and usage gets a logarithmic bonus capped at five. Totals are normalized by the maximum. A missing library or no recognized themes produces an empty profile. This is keyword matching, not visual analysis.

In **My tastes + discovery**, filters are applied before mixing. The `floor(N/2)` best theme matches fill half the results and alternate with Hub discoveries, without duplicates. An odd slot is a discovery. If too few matches exist, discoveries replace the missing matches and the actual ratio is shown. Community sorts and favorites are unchanged; the public score does not include the local profile.

## Privacy

- The profile is transferred only when you open the Hub from Engine or explicitly import the JSON.
- The URL fragment is consumed and removed before regular requests; it is never posted to the Hub API.
- The Hub keeps the profile only in the current tab's memory and clears it on reload or disconnect.
- Local file names, paths, and detailed playback history remain on the computer.
- No Engine account, local playback service, or Hub server-side profile is required for recommendations.
