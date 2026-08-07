from __future__ import annotations

from datetime import datetime

LABEL_OVERRIDES = {
    "image_led_family": "Image-led",
    "video_led_family": "Video-led",
    "mixed_media_family": "Mixed media",
    "multi_creative_landing_family": "Multi-creative",
    "multi_landing_family": "Multi-landing",
    "single_landing_creative_family": "Single landing",
    "landing_topic": "Landing topic",
    "legacy_matched": "Legacy matched",
    "semantic_candidate": "Semantic candidate",
}


def human_datetime(value: datetime | None) -> str:
    if not value:
        return "-"
    local_value = value.astimezone() if hasattr(value, "astimezone") else value
    formatted = local_value.strftime("%d-%b-%Y, %I:%M %p")
    return formatted.lstrip("0").replace(", 0", ", ")


def human_machine_label(value: object) -> str:
    if value is None or value == "":
        return "-"
    raw = str(value)
    if raw in LABEL_OVERRIDES:
        return LABEL_OVERRIDES[raw]
    words = raw.replace("-", "_").split("_")
    return " ".join(word.capitalize() for word in words if word) or raw


def count_label(value: object, singular: str, plural: str | None = None) -> str:
    try:
        count = int(value or 0)
    except (TypeError, ValueError):
        count = 0
    label = singular if count == 1 else (plural or f"{singular}s")
    return f"{count} {label}"
