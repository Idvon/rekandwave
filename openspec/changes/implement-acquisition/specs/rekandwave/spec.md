# Spec Delta

## ADDED Requirements

### Requirement: New tracks are acquired into the library
For selected mix tracks not present in the library, the service SHALL download the
audio from a **chain of free sources** (YouTube via yt-dlp, JioSaavn, SoundCloud,
Hitmos, and Yandex Music / VK Music free tiers as last-resort fallbacks; optional
flag-gated sources: Bandcamp, Internet Archive, Free Music Archive, Jamendo,
Chinese sources), tag it, place it in a dedicated subfolder inside the Navidrome
music root, and trigger a Navidrome scan so the track becomes playable. Acquisition
SHALL be isolated in its own module so a source failure does not break the
recommendation core.

#### Scenario: A new track is acquired
- **WHEN** a selected mix track is not in the library and acquisition runs
- **THEN** the audio file is downloaded from the first source in the chain with a verified match, tagged, placed in the landing subfolder, and appears in Navidrome after the scan

#### Scenario: Source failure is contained
- **WHEN** a source fails (unavailable, API/extractor breakage, no match)
- **THEN** the failure is recorded, the chain continues with the next source, and the rest of the mix/procedure is unaffected
