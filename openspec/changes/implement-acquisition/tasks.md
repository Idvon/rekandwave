# Tasks — Acquisition (Phase 2)

## 1. Source adapters
- [x] 1.1 Define the `SourceHit` type + `Source` adapter interface in `acquire/`.
- [x] 1.2 YouTube adapter (yt-dlp, pinned).
- [x] 1.3 JioSaavn adapter (SaavnAPI).
- [x] 1.4 SoundCloud adapter.
- [x] 1.5 ~~Hitmos adapter~~ — **dropped**: the `hitmos` PyPI package is an
      unrelated AI terminal assistant; no pip-installable Hitmos music client
      exists. Chain runs without it (see design decision).
- [x] 1.6 Yandex Music adapter (env tokens, access-token auto-refresh).
- [x] 1.7 VK Music adapter (env credentials).
- [x] 1.8 Source-chain runner (ordered, skip-on-failure, match verification).

## 2. Download, tag, land
- [x] 2.1 Download to the landing folder with a stable, collision-free filename.
- [x] 2.2 Tag ID3 (title/artist/album/genre/cover where available).
- [x] 2.3 Trigger a Navidrome scan after landing.

## 3. Wire into the mix
- [x] 3.1 Acquire the selected new tracks of the daily mix (those not in the library).
- [x] 3.2 Record acquisition results per track (source, quality, status).

## 4. Dependencies + config
- [x] 4.1 Add source deps to `pyproject.toml` (yt-dlp, SaavnAPI, yandex-music, vkpymusic, mutagen).
- [x] 4.2 Read source credentials from the environment (`config.py`).

## 5. Validate
- [x] 5.1 End-to-end: a selected new track is downloaded, tagged, landed, and appears in Navidrome after the scan.
- [x] 5.2 A failing source is skipped and the chain continues.

## 6. Navidrome 0.64.0 Subsonic compatibility
- [x] 6.1 `_call`: serve at `/rest/<method>.view` + require `v`; parse `status`/`error` inside `subsonic-response` (top-level read is always `None`).
- [x] 6.2 `get_songs`: enumerate via `getIndexes → getArtist → getAlbum` (`getMusicDirectory`/`getSongs`/`getAlbumList2` are broken on 0.64.0).
- [x] 6.3 taste.py: read the track title as `title` (with `name` fallback) to match the new song shape.

## 7. Navidrome playlist writes (direct SQLite)
- [x] 7.1 `navidrome_db.py`: `populate_playlist(playlist_id, song_ids, db_path)` — one transaction (clear + insert tracks + update `song_count`/`updated_at`), `PRAGMA busy_timeout = 5000`; the `db_path` (the `NAVIDROME_DB` value) is passed in by the caller, the module does not import `Settings`.
- [x] 7.2 `config.py`: add the `navidrome_db` setting.
- [x] 7.3 `mix.py`: call `populate_playlist` instead of the no-op `sub.update_playlist`; best-effort (log on error, still return the mix).
