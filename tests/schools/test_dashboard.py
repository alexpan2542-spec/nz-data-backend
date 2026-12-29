"""/api/schools/{id}/dashboard: every section of the school panel."""

import pytest

from tests.conftest import first_id, school_id


def dashboard(client, db, name: str) -> dict:
    response = client.get(f"/api/schools/{school_id(db, name)}/dashboard")
    assert response.status_code == 200
    return response.json()


def test_unknown_school(client):
    assert client.get("/api/schools/999999/dashboard").status_code == 404


@pytest.mark.needs_data
def test_facts_only_no_made_up_scores(client, db):
    """Alex's rule (2026-12-22): show facts, not an index we calculate ourselves."""
    data = dashboard(client, db, "Auckland Grammar School")
    assert "demand" not in data
    assert "similar_schools_with_less_growth_percent" not in data["rolls"]["change_5y"]
    assert "similar_schools_with_lower_premium_percent" not in data["rent_premium"]


# --------------------------------------------------------------------- community
@pytest.mark.needs_data
def test_community_facts(client, db):
    c = dashboard(client, db, "Macleans College")["community"]
    assert c["roll"] > 1000
    assert c["international_students"] > 0
    assert c["donations"] in ("may_request", "camp_only", "not_applicable")


@pytest.mark.needs_data
def test_ethnicity_is_total_response(client, db):
    c = dashboard(client, db, "Macleans College")["community"]
    groups = c["ethnicity"]
    assert groups[0]["group"] == "asian"  # biggest group first
    assert groups == sorted(groups, key=lambda g: g["students"], reverse=True)
    # Students can be in several groups: the shares may add up to more than 100%
    assert sum(g["percent"] for g in groups) >= 100
    assert "more than one ethnic group" in c["ethnicity_note"]


@pytest.mark.needs_data
def test_asian_percent(client, db):
    c = dashboard(client, db, "Macleans College")["community"]
    asian = next(g for g in c["ethnicity"] if g["group"] == "asian")
    assert c["asian_percent"] == asian["percent"]


@pytest.mark.needs_data
def test_eqi_position_is_against_all_schools(client, db):
    low = dashboard(client, db, "Macleans College")["community"]["eqi"]
    high = dashboard(client, db, "Silverdale Normal School")["community"]["eqi"]
    assert low["value"] < high["value"]
    assert low["schools_with_fewer_barriers_percent"] < high["schools_with_fewer_barriers_percent"]
    assert low["schools_with_more_barriers_percent"] > high["schools_with_more_barriers_percent"]
    for eqi in (low, high):
        fewer = eqi["schools_with_fewer_barriers_percent"]
        assert 0 <= fewer <= 100
        assert fewer + eqi["schools_with_more_barriers_percent"] <= 100  # ties count in neither
    assert "not the quality of teaching" in low["note"]


@pytest.mark.needs_data
def test_private_school_has_no_eqi(client, db):
    sid = first_id(
        db,
        "SELECT id FROM school_directory WHERE status = 'open' AND eqi IS NULL "
        "AND donations = 'not_applicable' ORDER BY id LIMIT 1",
    )
    c = client.get(f"/api/schools/{sid}/dashboard").json()["community"]
    assert c["eqi"] is None
    assert c["donations"] == "not_applicable"


@pytest.mark.needs_data
def test_sources_listed(client, db):
    sources = dashboard(client, db, "Macleans College")["sources"]
    assert sources[0]["publisher"] == "Ministry of Education"
    assert sources[0]["licence"] == "CC BY 4.0"


# --------------------------------------------------------------------- rolls
@pytest.mark.needs_data
def test_roll_history(client, db):
    data = dashboard(client, db, "Silverdale Normal School")
    r = data["rolls"]
    years = [y["year"] for y in r["history"]]
    assert years == sorted(years) and years[0] == 2010 and len(years) >= 17
    assert {"year": 2026, "roll": 379} in r["history"]
    assert "1 July" in r["note"]
    assert "Student rolls by school (1 July)" in [s["name"] for s in data["sources"]]


@pytest.mark.needs_data
def test_roll_change_over_5_years(client, db):
    c = dashboard(client, db, "Silverdale Normal School")["rolls"]["change_5y"]
    assert c == {"from_year": 2021, "to_year": 2026, "from_roll": 361, "to_roll": 379, "percent": 5}


@pytest.mark.needs_data
def test_school_without_roll_returns(client, db):
    data = dashboard(client, db, "Taranaki Activity Centre")
    assert data["rolls"] is None
    assert [s["name"] for s in data["sources"]] == ["Schools Directory"]


# --------------------------------------------------------------------- rent premium
@pytest.mark.needs_data
def test_rent_premium(client, db):
    data = dashboard(client, db, "Auckland Grammar School")
    r = data["rent_premium"]
    assert r["enough_data"] is True
    assert r["inside_rent"] > r["outside_rent"]  # a wanted zone: rent is higher inside
    # percent comes from the unrounded medians, so allow 1 point of rounding
    assert abs(r["percent"] - 100 * (r["inside_rent"] / r["outside_rent"] - 1)) <= 1
    assert len(r["inside_suburbs"]) >= 1 and r["outside_suburb_count"] >= 3
    assert r["rent_from"] < r["rent_to"]
    assert "3-bedroom" in r["note"]
    names = [s["name"] for s in data["sources"]]
    assert "Rental bond data (detailed quarterly, by SA2)" in names


@pytest.mark.needs_data
def test_rent_premium_not_enough_data(client, db):
    r = dashboard(client, db, "Invercargill Middle School")["rent_premium"]
    assert r["enough_data"] is False
    assert r["percent"] is None


@pytest.mark.needs_data
def test_no_zone_no_rent_premium(client, db):
    sid = first_id(
        db,
        "SELECT id FROM school_directory s WHERE status <> 'closed' AND NOT EXISTS "
        "(SELECT 1 FROM school_zones z WHERE z.school_id = s.id) ORDER BY id LIMIT 1",
    )
    assert client.get(f"/api/schools/{sid}/dashboard").json()["rent_premium"] is None


# --------------------------------------------------------------------- NCEA context
@pytest.mark.needs_data
def test_ncea_context_for_a_secondary_school(client, db):
    data = dashboard(client, db, "Macleans College")
    n = data["ncea"]
    assert n["eqi_group"] == "fewer"  # EQI 385
    assert n["group_label"] == "schools with fewer barriers"
    assert [m["key"] for m in n["measures"]] == ["ncea_l2", "ncea_l3", "ue"]
    ue = n["measures"][2]["history"]
    assert ue[0]["year"] == 2019 and ue[-1]["year"] == n["latest_year"] == 2025
    assert ue[-1]["group_percent"] == 73 and ue[-1]["all_percent"] < 73
    assert "not this school's own results" in n["note"]
    assert "not an indicator of the school's quality" in n["group_warning"]
    names = [s["name"] for s in data["sources"]]
    assert "NCEA attainment by School Equity Index group" in names


@pytest.mark.needs_data
def test_no_ncea_for_primary_schools(client, db):
    assert dashboard(client, db, "Silverdale Normal School")["ncea"] is None


@pytest.mark.needs_data
def test_private_school_has_ncea_but_no_group(client, db):
    sid = first_id(
        db,
        "SELECT id FROM school_directory WHERE status <> 'closed' AND eqi IS NULL "
        "AND school_type = 'Composite' ORDER BY id LIMIT 1",
    )
    n = client.get(f"/api/schools/{sid}/dashboard").json()["ncea"]
    assert n["eqi_group"] is None
    assert all(y["group_percent"] is None for y in n["measures"][0]["history"])
    assert n["measures"][0]["history"][-1]["all_percent"] > 0


# --------------------------------------------------------------------- ERO
@pytest.mark.needs_data
def test_ero_new_format_report(client, db):
    data = dashboard(client, db, "Ōtūmoetai College")  # MoE 120: the sample report
    e = data["ero"]
    r = e["latest_report"]
    assert r["parsed"] is True and r["title"].startswith("School Report")
    assert r["areas"][0]["area"] == "assessment" and len(r["areas"]) == 14
    assert sum(r["counts"].values()) == 14
    equity = next(a for a in r["areas"] if a["area"] == "equity")
    assert equity["judgement"] == "working_towards" and equity["group"] == "outcomes"
    assert r["health_safety"] == "Meets expectation"
    assert e["school_page_url"] == "https://www.ero.govt.nz/institution/120/otumoetai-college"
    assert all(o["title"] for o in e["older_reports"])
    assert "can't be compared" in e["note"]
    assert "ERO school reports" in [s["name"] for s in data["sources"]]


@pytest.mark.needs_data
def test_ero_older_reports_only(client, db):
    e = dashboard(client, db, "Silverdale Normal School")["ero"]  # MoE 1940
    assert e["latest_report"] is None
    assert e["older_reports"][0]["title"].endswith("2023")


@pytest.mark.needs_data
def test_ero_area_school_has_more_areas(client, db):
    r = dashboard(client, db, "Taipa Area School")["ero"]["latest_report"]  # MoE 2
    labels = [a["label"] for a in r["areas"]]
    assert r["parsed"] is True and len(labels) > 14
    assert {"Reading", "Writing", "Mathematics"} <= set(labels)
    assert sum(r["counts"].values()) == len(labels)


@pytest.mark.needs_data
def test_ero_includes_the_report_shown_on_the_page(client, db):
    # ERO shows a school's latest older-format report ON its page, not in "Past Reports"
    ero = dashboard(client, db, "Hillcrest Normal School")["ero"]
    assert ero["latest_report"] is None  # no 2026-format report yet
    assert ero["older_reports"][0]["title"] == "School Evaluation Report April 2024"


# --------------------------------------------------------------------- zone population
@pytest.mark.needs_data
def test_zone_population_uses_the_real_year_levels(client, db):
    # "Restricted Composite (Year 7-10)" by type, but only Years 7–8 in its roll
    z = dashboard(client, db, "Berkley Normal Middle School")["zone_population"]
    assert z["area_kind"] == "zone" and z["area_names"] == []
    assert (z["age_from"], z["age_to"]) == (11, 12)
    assert z["census_year"] == 2023 and z["children"] > 0
    # worked out from the unrounded children count, so allow for the rounding to 10
    assert abs(z["roll_per_child"] - z["roll"] / z["children"]) < 0.02
    assert "2023 Census" in z["note"]


@pytest.mark.needs_data
def test_zone_population_primary(client, db):
    data = dashboard(client, db, "Silverdale Normal School")
    z = data["zone_population"]
    assert (z["age_from"], z["age_to"]) == (5, 10)
    assert z["children"] % 10 == 0
    names = [s["name"] for s in data["sources"]]
    assert "2023 Census totals by topic for individuals and households, SA1" in names


@pytest.mark.needs_data
def test_school_without_a_zone_uses_its_suburb_and_neighbours(client, db):
    z = dashboard(client, db, "St John's College (Hillcrest)")["zone_population"]
    assert z["area_kind"] == "nearby"
    assert "Hillcrest East (Hamilton City)" in z["area_names"]
    assert len(z["area_names"]) >= 3 and z["children"] > 0
    assert z["residents"] > z["children"]


@pytest.mark.needs_data
def test_area_income(client, db):
    z = dashboard(client, db, "Hillcrest High School")["zone_population"]
    assert 20_000 < z["median_income"] < 100_000
    assert z["median_income"] % 100 == 0 and z["income_over_100k"] is False
    assert "households" in z["income_note"]
    # households earn more than one adult: the median is well above the personal one
    assert z["median_household_income"] > z["median_income"]
    assert 40_000 < z["median_household_income"] < 200_000
    assert z["household_income_over_200k"] is False


@pytest.mark.needs_data
def test_household_income_position(client, db):
    rich = dashboard(client, db, "Macleans College")["zone_population"]
    other = dashboard(client, db, "Hillcrest High School")["zone_population"]
    assert rich["median_household_income"] > other["median_household_income"]
    assert (
        rich["household_income_higher_than_percent"] > other["household_income_higher_than_percent"]
    )
    assert 0 <= other["household_income_higher_than_percent"] <= 100
