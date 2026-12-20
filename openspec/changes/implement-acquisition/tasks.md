# Tasks — Acquisition (Phase 2)

## 1. Source adapters
- [ ] 1.1 Define the `SourceHit` type + `Source` adapter interface in `acquire/`.
- [ ] 1.2 YouTube adapter (yt-dlp, pinned).
- [ ] 1.3 JioSaavn adapter (SaavnAPI).
- [ ] 1.4 SoundCloud adapter.
- [ ] 1.5 Hitmos adapter.
- [ ] 1.6 Yandex Music adapter (env tokens, access-token auto-refresh).
- [ ] 1.7 VK Music adapter (env credentials).
- [ ] 1.8 Source-chain runner (ordered, skip-on-failure, match verification).

## 2. Download, tag, land
- [ ] 2.1 Download to the landing folder with a stable, collision-free filename.
- [ ] 2.2 Tag ID3 (title/artist/album/genre/cover where available).
- [ ] 2.3 Trigger a Navidrome scan after landing.

## 3. Wire into the mix
- [ ] 3.1 Acquire the selected new tracks of the daily mix (those not in the library).
- [ ] 3.2 Record acquisition results per track (source, quality, status).

## 4. Dependencies + config
- [ ] 4.1 Add source deps to `pyproject.toml` (yt-dlp, SaavnAPI, hitmos, yandex-music, vkpymusic).
- [ ] 4.2 Read source credentials from the environment (`config.py`).

## 5. Validate
- [ ] 5.1 End-to-end: a selected new track is downloaded, tagged, landed, and appears in Navidrome after the scan.
- [ ] 5.2 A failing source is skipped and the chain continues.
