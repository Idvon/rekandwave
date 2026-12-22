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

## Navidrome playlist writes (direct SQLite)
Navidrome 0.64.0's Subsonic `updatePlaylist` is a no-op (returns ok but adds no
tracks), and its web API (`POST /api/playlist/<id>/tracks`) requires a
JavaScript-set JWT cookie the service cannot reproduce (401 on Basic/Bearer/
token-cookie). The reliable path is a direct write to Navidrome's SQLite DB
(`src/rekandwave/navidrome_db.py`, stdlib `sqlite3`):

- **DB path** from `NAVIDROME_DB` (the container mounts Navidrome's data dir
  read-write and runs rootful). The DB is in WAL mode and held by Navidrome, so
  the connection sets `PRAGMA busy_timeout = 5000`.
- **`populate_playlist(playlist_id, song_ids, db_path)`** runs one transaction:
  `DELETE FROM playlist_tracks WHERE playlist_id = ?`, then
  `INSERT INTO playlist_tracks (id, playlist_id, media_file_id)` with `id` set
  explicitly to the 1-based track position (as Navidrome itself writes it — the
  composite `(playlist_id, id)` key collides if `id` is left to default), then
  `UPDATE playlist SET song_count = ?, updated_at = current_timestamp`. Subsonic
  song ids are the same base62 `media_file.id` values, so they map 1:1.
- **No cache invalidation** — Navidrome re-reads playlists from the DB on every
  request (a manual write appeared in the UI immediately).
- **Best-effort** — `mix.py` wraps the call in try/except: on a DB error (lock
  timeout, missing `NAVIDROME_DB`) it logs and still returns the mix; the
  playlist may stay empty but the API does not fail.

## Risks
- Source fragility / ToS / quality varies (320 → 64 kbps). Isolated module; pin
  and update yt-dlp deliberately; every source is independent.
- Wrong-version matches: verify by duration/album; skip ambiguous matches rather
  than land a wrong file.
