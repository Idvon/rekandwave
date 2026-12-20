"""Source adapters for the acquisition chain.

``build_sources`` assembles the ordered chain from the settings: every
adapter is independent, and a missing credential simply drops that source
from the chain (the rest continues).

Order (quality/coverage): YouTube -> JioSaavn -> SoundCloud -> Yandex -> VK.
"""

from __future__ import annotations

import logging

from .base import Source, SourceHit
from .saavn import SaavnSource
from .soundcloud import SoundCloudSource
from .vk import VkSource
from .yandex import YandexSource
from .youtube import YouTubeSource

log = logging.getLogger("rekandwave.acquire.sources")

__all__ = [
    "Source",
    "SourceHit",
    "build_sources",
    "YouTubeSource",
    "SaavnSource",
    "SoundCloudSource",
    "YandexSource",
    "VkSource",
]


def build_sources(settings, http) -> list[Source]:
    """Ordered source chain; sources without credentials are skipped."""
    sources: list[Source] = [
        YouTubeSource(),
        SaavnSource(http),
        SoundCloudSource(),
    ]
    if settings.ym_access_token:
        sources.append(YandexSource(settings.ym_access_token, settings.ym_refresh_token, http))
    else:
        log.info("yandex source disabled (no ym_access_token)")
    if settings.vk_token:
        sources.append(VkSource(settings.vk_token, http))
    else:
        log.info("vk source disabled (no vk_token)")
    return sources
