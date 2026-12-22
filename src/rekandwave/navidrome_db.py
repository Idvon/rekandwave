"""Direct SQLite access to the Navidrome database.

Navidrome 0.64.0's Subsonic ``updatePlaylist`` is a no-op (returns ok but adds
no tracks) and its web API requires a JavaScript-set JWT cookie the service
cannot reproduce. The reliable way to populate a playlist is a direct write to
Navidrome's SQLite DB: Navidrome re-reads playlists from the DB on every request
(WAL mode), so no cache invalidation is needed.

The container runs rootful with Navidrome's data dir mounted read-write and
``NAVIDROME_DB`` pointing at the DB file.
"""

from __future__ import annotations

import sqlite3


def populate_playlist(playlist_id: str, song_ids: list[str], db_path: str) -> None:
    """Replace the tracks of ``playlist_id`` with ``song_ids``.

    Subsonic song ids are the same base62 ``media_file.id`` values Navidrome
    stores in ``playlist_tracks.media_file_id``, so they can be written
    directly. Runs in a single transaction: clear the playlist, insert the new
    tracks, then update the denormalized ``playlist.song_count`` / ``updated_at``.

    ``db_path`` is the Navidrome SQLite DB path (the ``NAVIDROME_DB`` value,
    passed in by the caller). Raises on DB error; the caller treats the write
    as best-effort.
    """
    if not db_path:
        raise RuntimeError("NAVIDROME_DB is not configured")
    conn = sqlite3.connect(db_path)
    try:
        # Navidrome holds the DB in WAL mode; wait up to 5s for its locks.
        conn.execute("PRAGMA busy_timeout = 5000")
        with conn:  # commits on success, rolls back on error
            conn.execute(
                "DELETE FROM playlist_tracks WHERE playlist_id = ?", (playlist_id,)
            )
            conn.executemany(
                "INSERT INTO playlist_tracks (id, playlist_id, media_file_id) VALUES (?, ?, ?)",
                [(i, playlist_id, sid) for i, sid in enumerate(song_ids, start=1)],
            )
            conn.execute(
                "UPDATE playlist SET song_count = ?, updated_at = current_timestamp "
                "WHERE id = ?",
                (len(song_ids), playlist_id),
            )
    finally:
        conn.close()
