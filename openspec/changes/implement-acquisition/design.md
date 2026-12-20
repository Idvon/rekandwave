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

## Risks
- Source fragility / ToS / quality varies (320 → 64 kbps). Isolated module; pin
  and update yt-dlp deliberately; every source is independent.
- Wrong-version matches: verify by duration/album; skip ambiguous matches rather
  than land a wrong file.
