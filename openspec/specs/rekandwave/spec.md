# rekandwave

Taste-aware music discovery as a self-hosted FastAPI service. It builds a per-user
taste profile from Navidrome (Subsonic) + ListenBrainz and generates a daily
"Mix of the Day" published as a real Navidrome playlist. New tracks are acquired
from a chain of free audio sources (Phase 2) and an interactive, session-adaptive
wave is served (Phase 3). Existing Subsonic clients (Tempus, the Navidrome web UI)
consume the results with no changes.

## Requirements

### Requirement: The service exposes a health endpoint and a JWT-protected API
The service SHALL be a FastAPI application that answers an unauthenticated health
endpoint (`GET /healthz`) and protects its operational API (`/api/v1/*`) with a
JWT Bearer token (HS256). Configuration SHALL be environment-driven; state SHALL be
persisted to a data directory as atomic JSON.

#### Scenario: Health check
- **WHEN** a client requests `GET /healthz`
- **THEN** the service responds `200` without authentication

#### Scenario: Operational API requires a token
- **WHEN** a client requests `/api/v1/*` without a valid Bearer token
- **THEN** the service responds `401`

### Requirement: A per-user taste profile is built from Navidrome and ListenBrainz
The service SHALL build and persist a stable taste profile per user. Library and
favorites SHALL come from Navidrome Subsonic (`getSongs` / `getStarred`), and
listening history SHALL come from **ListenBrainz stats** (Navidrome exposes no
Subsonic history endpoint). The profile SHALL capture preferred artists, genre
distributions, a favorite set, a recent set, and a forgotten set, and SHALL be
refreshed on a schedule and on demand.

#### Scenario: Profile reflects history
- **WHEN** a user has listening history in ListenBrainz and a library in Navidrome
- **THEN** their taste profile lists preferred artists and genre distributions derived from that history

#### Scenario: Profile is refreshed
- **WHEN** the scheduled refresh runs after new listening activity
- **THEN** the taste profile is updated to reflect the new activity

### Requirement: A daily 50-track mix is published as a Navidrome playlist
The service SHALL generate a daily mix of 50 tracks targeting a 40% familiar /
60% new ratio. Candidates SHALL come from the library (favorites and
long-forgotten tracks) and from **ListenBrainz** (collaborative-filtering
recommendations and similar artists/recordings, with a fallback chain for cold
start). The mix SHALL exclude duplicates, explicit dislikes, recently
played/served tracks, and unwanted versions (live/remix/karaoke/cover). Tracks
SHALL be scored by taste similarity, source, and novelty, and arranged for smooth
adjacency with a limit on consecutive same-artist. The result SHALL be published
as a real Navidrome playlist, idempotent by date.

#### Scenario: Daily mix is created
- **WHEN** the daily mix job runs
- **THEN** a "Mix of the Day" Navidrome playlist exists with 50 tracks at approximately the 40/60 familiar/new ratio

#### Scenario: Disliked and recent tracks are excluded
- **WHEN** a track is explicitly disliked or was played/served recently
- **THEN** it is not selected into the mix

#### Scenario: Arrangement avoids abrupt changes and artist repeats
- **WHEN** the mix is arranged
- **THEN** adjacent tracks are genre-continuous and the same artist is not repeated beyond the configured limit in a row
