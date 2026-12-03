"""Docket size groups, by number of comments.

On the dev set one call and the per-comment readers tie on small dockets and
the readers pull ahead on large ones, so results are reported per group.
"""
GROUPS = {"small": (8, 40), "medium": (41, 99), "large": (100, 10**9)}


def group_of(comments: int) -> str | None:
    """The size group a docket with this many comments falls in. None below the smallest group."""
    return next((name for name, (low, high) in GROUPS.items() if low <= comments <= high), None)


def label(name: str) -> str:
    low, high = GROUPS[name]
    return f"{name} ({low}-{high})" if high < 10**9 else f"{name} ({low}+)"
