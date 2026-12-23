"""Census age and income bands, and the median read from banded counts.

Used by the suburb profile (step 3) and the school zone facts (step 4).
"""

# School age is 5–17: all of 5–9 and 10–14, and 3 of the 5 years in 15–19
AGE_15_17 = 3 / 5

# Income bands in the census files: (from $, to $); None = open-ended.
# A median in the open top band is stored as its lower limit + 1 ("more than ...").
INCOME_BANDS = [
    (0, 10000), (10000, 20000), (20000, 30000), (30000, 50000),
    (50000, 70000), (70000, 100000), (100000, None),
]  # fmt: skip
HOUSEHOLD_BANDS = [
    (0, 20000), (20000, 30000), (30000, 50000), (50000, 70000),
    (70000, 100000), (100000, 150000), (150000, 200000), (200000, None),
]  # fmt: skip


def median_from_bands(
    counts: list[float], bands: list[tuple[int, int | None]] = INCOME_BANDS
) -> float | None:
    """Median $ from counts per income band: the band holding the middle person (or
    household), straight line inside it. [10] * 7 -> 40000 (middle of $30–50k).
    In the open top band: its lower limit + 1 (100001 = "more than $100,000")."""
    total = sum(counts)
    if total <= 0:
        return None
    half, below = total / 2, 0.0
    for (low, high), count in zip(bands, counts, strict=True):
        if below + count >= half:
            if high is None:
                return low + 1
            return low + (half - below) / count * (high - low)
        below += count
    return bands[-1][0] + 1
