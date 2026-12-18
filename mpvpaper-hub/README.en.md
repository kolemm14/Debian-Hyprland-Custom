# MPVpaper Hub

[Français](README.md) · [English](README.en.md)

A Linux wallpaper catalog built for Kolemm14. Creator credits and provenance are preserved; media files are not rehosted. The Hub UI supports French and English. It follows the saved language preference or the browser language, and remembers a manual choice on the current device.

## What works

- A catalog of verified publications from MotionBGS, LivelyWallpaper.app, MyLiveWallpapers, MoeWalls, Wallsflow, and Backiee.
- Optional connection to MPVpaper Engine. A local preference profile can blend up to 50% matching results with discoveries. The actual ratio is shown; the profile is not sent to Hub APIs.
- Search, categories, source and resolution filters, low-end PC filtering, direct downloads, and sorting.
- On-demand search of Wallhaven SFW and NASA's Image and Video Library, combined with local catalog listings. Each result keeps its source link; source errors and rate limits are shown separately.
- Verified public MP4 links from MotionBGS and LivelyWallpaper.app. Hub links directly to the official file when one is available; other listings link to the source's download flow.
- Video preview on demand; the catalog does not autoplay videos.
- Persistent favorites and ratings in D1, tied to the identity provided by the Sites platform. ChatGPT sign-in is required to vote or save account favorites.
- Browser-local persistent collections. Only references, remote thumbnails, and metadata are stored; media is not copied.
- Hub counters are separate from source statistics. A download launch is not reported as a completed file download.
- One editable rating per account. Interaction events are deduplicated per visitor, wallpaper, type, and day.
- Shared score: Bayesian ratings 50%, normalized logarithmic launches 25%, normalized logarithmic favorites 15%, and recent seven-day launches 10%. No activity means no score.
- `.mpvp.json` provenance export with `automatic_apply: false`.
- Responsive interface with keyboard navigation, accessible dialogs, and reduced-motion support.

## Use

1. Open a wallpaper listing in the Hub.
2. Choose **Download** when a direct link is available, or **Download from source** to use the original site's flow.
3. Import the MP4 or image into MPVpaper Engine.
4. Select a display and apply the wallpaper in the Linux client.
5. Sign in to save a favorite or rate a listing.

## Install for local development

Requirements: Node.js 22.13 or newer and pnpm 11.25.0. From the repository:

```bash
cd mpvpaper-hub
npm install --global pnpm@11.25.0
pnpm install
pnpm dev
```

Open the local address printed by the development server. Check changes with:

```bash
pnpm test
pnpm exec tsc --noEmit
pnpm build
```

The local development database is separate from the published D1 database. Local development identity is a test convenience and must not be used to authenticate a public server. A public deployment also needs the Cloudflare Workers/D1 setup and the platform identity integration; the development commands above do not publish the site.

## Current limitations

The local catalog is a reviewed selection, not a mirror of all source catalogs. External search runs only when a query contains at least two characters and currently checks Wallhaven SFW and NASA live. It does not crawl sources on a schedule. Source limits can result in partial results. No scraper bypasses advertising, account requirements, or access restrictions. Listing capabilities are explicit; unknown fields stay unknown.

Wallhaven and NASA results are not added to the community catalog. MPVpaper ratings and favorites are not persisted for those results, and their button links to the original publication. Thumbnails load from official hosts; the Hub does not copy them. Dynamic results do not claim direct download, Engine compatibility, or desktop application support.

Collections are saved in the current browser's local storage. Community D1 favorites and ratings are separate and require sign-in.

Automatic JSON import requires an adapter in MPVpaper Engine. The Hub does not assume an `mpvp://` handler is installed. Steam and VSThemes are shown as sources to connect; no integration is simulated. Pinterest is not indexed. Usage duration, real installs, and CPU/GPU performance are not collected.

Matching titles or thumbnails do not prove original authorship or duplication. Listings keep their source IDs; no unverified automatic matching is applied. Previews link to images on source sites and are not copied locally. MoeWalls previews are disabled according to the reviewed restrictions. Attribution does not grant redistribution rights. Source terms and owner details remain applicable. LivelyWallpaper.app is independent of the official Lively project.

## Connect MPVpaper Engine

The browser does not automatically detect an installed or running Engine application. Engine can open the Hub with a local preference summary using:

```bash
mpvpaper-enginectl hub
# JSON fallback if the login redirect drops the URL fragment:
mpvpaper-enginectl hub --json > mpvp-profile.json
```

Import the JSON in **Connect Engine** on the Hub. Automatic transfer uses `#mpvp_profile=` with JSON encoded by `encodeURIComponent` (Python `quote`). The fragment is not sent in HTTP requests and is removed from the address after use. The profile stays only in the current tab's state; it is not stored on a server, in a cookie, in browser storage, or as a raw library. Reloading or disconnecting clears it.

The version 1 profile contract contains `version: 1`, `source: "mpvpaper-engine"`, and `preferences: [{tag, weight}]`. The 16 allowed themes are defined in `lib/recommendations.ts`. Each weight is between 0.01 and 1. Profiles larger than 4 KB, duplicate or extra fields, and incompatible versions are rejected. Titles and tags are analyzed locally using a fixed vocabulary; filenames, paths, personal identifiers, dates, and detailed history are not sent.

Engine summarizes up to 1,000 non-missing rows from its SQLite database without scanning media or launching the service. Each local wallpaper counts once, favorites receive a four-point bonus, and usage receives a logarithmic bonus capped at five. Totals are normalized by the maximum. A missing library or no recognized themes produces an empty profile. This is keyword matching, not visual media analysis.

In **My tastes + discovery**, filters are applied before mixing results. The `floor(N/2)` best matches fill half the slots and alternate with discoveries in Hub selection order, without duplicates. An odd slot is a discovery. If too few matches exist, discoveries replace the missing matches and the actual ratio is shown. Community sorts and favorites remain unchanged; public scores do not include the local profile.

## Code map

| File | Purpose |
| --- | --- |
| `app/page.tsx` | Catalog, search, listings, favorites, and ratings |
| `app/globals.css` | Theme and responsive layout |
| `lib/i18n.ts` | French and English UI catalog |
| `data/catalog.json` | Reviewed metadata; no video files |
| `data/source-review.json` | Source terms review |
| `lib/recommendations.ts`, `components/engine-connection.tsx` | Engine profile contract, local transfer, and recommendations |
| `lib/hub.ts` | Identity, D1 access, events, and ranking |
| `lib/local-collections.ts` | Validation and local storage of collections/source listings |
| `lib/sources/wallpaper-search.ts` | Wallhaven/NASA search, normalization, bounded cache, and isolated errors |
| `app/api/search/route.ts` | Unified catalog and live-source search |
| `app/api/catalog/route.ts` | Catalog and shared statistics |
| `app/api/interactions/route.ts` | Views, favorites, and ratings |
| `app/api/download/route.ts` | Redirects to listed public files |
| `app/api/manifest/route.ts` | Provenance export |
| `db/schema.ts`, `drizzle/` | D1 schema and migrations |
| `scripts/check-hub.mjs`, `scripts/check-i18n.mjs` | Hub and translation checks |
