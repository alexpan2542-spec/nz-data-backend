"""Unit tests for the median read from census income bands (no database needed)."""

from etl.census.bands import HOUSEHOLD_BANDS, INCOME_BANDS, median_from_bands


def test_median_inside_a_band():
    # 70 people evenly over 7 bands: the 35th person is in the middle of $30–50k
    assert median_from_bands([10] * 7, INCOME_BANDS) == 40000


def test_median_in_the_open_top_band_is_its_lower_limit_plus_one():
    counts = [0, 0, 0, 0, 0, 0, 0, 10]  # every household earns over $200,000
    assert median_from_bands(counts, HOUSEHOLD_BANDS) == 200001


def test_no_people_means_no_median():
    assert median_from_bands([0] * 7, INCOME_BANDS) is None
