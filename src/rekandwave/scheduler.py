"""Background scheduler: builds the daily mix at the configured local time."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from .acquire import acquire_pending
from .mix import build_daily_mix

log = logging.getLogger("rekandwave.scheduler")


async def run_daily_mix_loop(app) -> None:
    while True:
        settings = app.state.settings
        now = datetime.now()
        hh, mm = (int(x) for x in settings.daily_mix_time.split(":"))
        target = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if target <= now:
            target += timedelta(days=1)
        delay = (target - now).total_seconds()
        log.info("next daily mix at %s (in %.0f s)", target, delay)
        await asyncio.sleep(delay)
        for user in settings.profile_users:
            try:
                result = await build_daily_mix(
                    user, settings, app.state.sub, app.state.lb, app.state.state,
                    app.state.http,
                )
                log.info(
                    "daily mix for %s: %d tracks (%d pending)",
                    user, len(result.tracks), len(result.pending),
                )
            except Exception:
                log.exception("daily mix failed for %s", user)
                continue
            # Phase 2: acquire the selected new tracks (not in the library).
            # Isolated: acquisition failures never break the mix loop.
            if result.pending and settings.acquire_after_mix:
                try:
                    await acquire_pending(
                        user, result.pending, settings, app.state.state,
                        sub=app.state.sub, http=app.state.http,
                    )
                except Exception:
                    log.exception("acquisition failed for %s", user)
