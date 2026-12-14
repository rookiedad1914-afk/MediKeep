"""Resolve the chart sex for a patient."""

from typing import Optional

from app.growth.tables import Sex

_MALE = {"m", "male", "boy", "man"}
_FEMALE = {"f", "female", "girl", "woman"}


def resolve_sex(gender: Optional[str], profile_sex: Optional[str]) -> Optional[Sex]:
    """Profile sex wins; otherwise map recognizable free text; else None."""
    for value in (profile_sex, gender):
        if value is None:
            continue
        key = str(value).strip().lower()
        if key in _MALE:
            return "M"
        if key in _FEMALE:
            return "F"
    return None
