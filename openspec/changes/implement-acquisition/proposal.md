# Change: Implement track acquisition (Phase 2)

## Why
The daily mix (Phases 0–1) selects new tracks but does not download them. Phase 2
makes the mix concrete: for selected tracks not in the library, download the audio
from a chain of free sources, tag it, land it in the Navidrome music root, and
trigger a scan so the track becomes playable.

## What Changes
- Add an acquisition module (`src/rekandwave/acquire/`): a pluggable source chain
  (YouTube → JioSaavn → SoundCloud → Yandex Music → VK Music free tiers;
  optional flag-gated: Bandcamp, Internet Archive, Free Music Archive, Jamendo,
  Chinese sources). Hitmos was in the original design but dropped — no stable
  pip-installable client exists (see design).
- Each source is an adapter `search(artist, title) -> SourceHit` +
  `download(hit, dest) -> Path`; the acquirer walks the chain until a verified
  match (duration/album check), skipping failures.
- Download, tag (ID3), land in the landing subfolder inside the Navidrome music
  root, and trigger a Navidrome scan.
- Wire acquired tracks into the daily mix (selected new tracks get downloaded).
- Account-based source credentials (Yandex Music, VK Music) are read from the
  environment (populated by the deployment's Clan vars in the friends-clan repo).
- Make the Subsonic client (`src/rekandwave/subsonic.py`) compatible with the
  Navidrome 0.64.0 Subsonic surface (`.view` transport, `subsonic-response`
  parsing, artist-index library enumeration) so the mix can read the library.
- Replace the no-op Subsonic `updatePlaylist` with a direct SQLite write to
  Navidrome's DB (`navidrome_db.py`) so the "Rekandwave Daily Mix" playlist is
  actually populated (best-effort; a DB error never fails the mix).

## Impact
- Affected spec: `rekandwave` (adds the acquisition requirement).
- New files under `src/rekandwave/acquire/`; `pyproject.toml` gains the source
  dependencies (yt-dlp, SaavnAPI, yandex-music, vkpymusic, mutagen).
- Deployment (the friends-clan repo) must provide the source credentials, the
  landing folder, and the scan trigger — tracked there, not in this repo.
