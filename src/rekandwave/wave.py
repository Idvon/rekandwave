"""Phase 3 — "wave": a short interactive listening session.

A wave is a 20–30 minute session of 5–10 songs generated on demand, with
follow-up suggestions while it plays and an LB recommendation-feedback
write-back (love / bad_recommendation) so the CF model learns across
sessions.

Not implemented yet (see openspec/changes/add-rekandwave, Phase 3).
"""

from __future__ import annotations


class WaveNotAvailable(RuntimeError):
    pass


async def start_wave(user: str, settings, sub, lb, state, client) -> dict:
    raise WaveNotAvailable("wave is not implemented yet (Phase 3)")


async def wave_follow_ups(session: dict, state: State) -> list[dict]:
    raise WaveNotAvailable("wave is not implemented yet (Phase 3)")
