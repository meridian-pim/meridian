"""Client Profile matching from User-Agent.

Profile may only affect output projection and request tolerance,
never stored ``raw_data`` (ADR 0003).
"""

from __future__ import annotations

from dataclasses import dataclass

APPLE = "apple"
KORGANIZER = "korganizer"
ANDROID_GENERIC = "android_generic"
LEGACY = "legacy"
DEFAULT = "default"

PROFILES = (APPLE, KORGANIZER, ANDROID_GENERIC, LEGACY, DEFAULT)


@dataclass(frozen=True)
class Profile:
    name: str
    inline_vtimezone: bool = True


_SPECS: dict[str, Profile] = {
    APPLE: Profile(APPLE, inline_vtimezone=True),
    KORGANIZER: Profile(KORGANIZER, inline_vtimezone=True),
    ANDROID_GENERIC: Profile(ANDROID_GENERIC, inline_vtimezone=True),
    LEGACY: Profile(LEGACY, inline_vtimezone=True),
    DEFAULT: Profile(DEFAULT, inline_vtimezone=True),
}


def profile_spec(name: str) -> Profile:
    return _SPECS.get(name, _SPECS[DEFAULT])


def match_profile(user_agent: str | None) -> str:
    if not user_agent:
        return DEFAULT
    ua = user_agent.lower()
    if _is_apple(ua):
        return APPLE
    if "korganizer" in ua or "kde" in ua:
        return KORGANIZER
    if "android" in ua or "davdroid" in ua or "opencalendar" in ua:
        return ANDROID_GENERIC
    if "windows-ce" in ua or "outlook" in ua:
        return LEGACY
    return DEFAULT


def _is_apple(ua: str) -> bool:
    if "dataaccessd" in ua:
        return True
    if "mac os x" in ua:
        return True
    if "ios/" in ua:
        return True
    if "ical/" in ua:
        return True
    if "corefoundation" in ua:
        return True
    return "cfnetwork" in ua and "calendar" in ua
