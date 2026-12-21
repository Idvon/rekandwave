# Design — Acquisition (Phase 2)

## Context
The mix pipeline (Phases 0–1) selects ~60% new tracks. Phase 2 downloads the
selected new tracks so the mix is actually playable. See the app spec
(`openspec/specs/rekandwave/spec.md`) for the mix behavior.

## Source chain (ordered by quality/coverage)
1. **YouTube / YouTube Music** — `yt-dlp` (pinned). Up to 320/opus, no account.
2. **JioSaavn** — `SaavnAPI` (async). 320 kbps free, no account.
3. **SoundCloud** — yt-dlp (`scsearch1:` extractor).
4. **Yandex Music** — `yandex-music`. Free account (OAuth Device Flow), 128 kbps.
   **Experimental** (internal API). Access + refresh tokens from env; the app
   auto-refreshes the access token so the user never re-authenticates.
5. **VK Music** — `vkpymusic`. Free account, 64 kbps. **Experimental** (internal
   API; HLS+AES-128, the library decrypts).

Optional (flag-gated, not in the default chain): Bandcamp, Internet Archive,
Free Music Archive, Jamendo (legal/CC), Chinese sources via `pymusic-dl`
(high risk: frequent API blocks). Excluded: paid tiers (no subscription),
Telegram channels (a firehose), torrents (a separate pipeline).

## Decisions
- **Hitmos dropped from the chain:** the original design listed a `hitmos` PyPI
  package (RU aggregator). On inspection, the `hitmos` package on PyPI is an
  unrelated AI terminal assistant, and no `hitmos-music`/`hitmospy` music
  library exists on PyPI. There is no stable pip-installable Hitmos client, so
  the chain runs YouTube → JioSaavn → SoundCloud → Yandex → VK without it.
  (A future change could add Hitmos as a direct-HTTP scraper if needed.)
- **Adapter interface:** each source implements `search(artist, title) -> SourceHit`
  and `download(hit, dest) -> Path`. The acquirer tries sources in order, skipping
  on failure, and verifies a match (duration within tolerance, album where
  available) before accepting a hit.
- **Landing:** files are written to the landing folder (a subfolder inside the
  Navidrome music root), tagged with ID3 (title/artist/album/genre/cover where
  available), then a Navidrome scan is triggered.
- **Isolation:** acquisition is a separate module with its own worker; a source
  failure never breaks the recommendation core.
- **Credentials:** account-based sources read tokens from the environment
  (populated by the deployment's Clan vars). Missing credentials disable that
  source and the chain continues.

## Navidrome 0.64.0 Subsonic compatibility
The mix reads the library through a minimal async Subsonic client
(`src/rekandwave/subsonic.py`). Navidrome 0.64.0's Subsonic surface is heavily
broken, so the client is built around the few endpoints that actually work:

- **Transport:** the API is served at `/rest/<method>.view` (the legacy `.json`
  suffix 404s) and every call requires the `v` (API version) query param. The
  client sends `v=1.12.0` (accepted by the server) plus `f=json` for the format.
- **Response parsing:** Subsonic wraps every payload in a `subsonic-response`
  object; `status` and `error` live *inside* it. `_call` must read
  `subsonic-response.status` / `subsonic-response.error` — reading them at the
  top level is always `None`, which turns every call (even a success) into an
  error.
- **Library enumeration:** `getSongs` and `getIndex` are route-404,
  `getMusicDirectory` always returns error 70 (Directory not found) for every id,
  and `getAlbumList2` only implements `type=random`. The only reliable path is
  the artist index: `getIndexes → getArtist → getAlbum`. `get_songs()` walks
  that tree and returns flat song dicts.
- **Field shape:** `getAlbum` songs expose the track title as `title` (not
  `name`). `get_songs()` emits `title`; the taste builder reads the track title
  as `title` with a `name` fallback so favorites (from `getStarred`) still work.

## Risks
- Source fragility / ToS / quality varies (320 → 64 kbps). Isolated module; pin
  and update yt-dlp deliberately; every source is independent.
- Wrong-version matches: verify by duration/album; skip ambiguous matches rather
  than land a wrong file.
