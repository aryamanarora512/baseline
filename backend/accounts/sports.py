"""Sport selection rules.

A user picks sports for navigation personalization. Triathlon is a combined
view, not a raw activity type: selecting it shows the swim, bike, and run
views alongside the combined triathlon timeline.
"""

SPORTS = ("cycling", "running", "strength", "triathlon")

# Views each selected sport makes visible, in display order.
_VIEW_EXPANSION = {
    "cycling": ("cycling",),
    "running": ("running",),
    "strength": ("strength",),
    "triathlon": ("triathlon", "swimming", "cycling", "running"),
}


def normalize_additional_sports(primary: str, additional: list[str]) -> list[str]:
    """Drop the primary sport and duplicates; keep the canonical sport order."""
    chosen = set(additional) - {primary}
    return [sport for sport in SPORTS if sport in chosen]


def visible_views(primary: str, additional: list[str]) -> list[str]:
    """Return the sport views to show, primary sport's views first, without repeats."""
    selected = ([primary] if primary else []) + normalize_additional_sports(primary, additional)
    views: list[str] = []
    for sport in selected:
        for view in _VIEW_EXPANSION[sport]:
            if view not in views:
                views.append(view)
    return views
