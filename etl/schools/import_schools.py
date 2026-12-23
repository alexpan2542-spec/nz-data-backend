"""Import the MoE Schools Directory CSV into school_directory.

Usage:
    .venv/bin/python -m etl.schools.import_schools data/raw/schools-directory.csv

How it works (safe to run again with a newer file):
1. Read and clean the CSV in Python.
2. Load the rows into a temporary staging table.
3. In ONE transaction:
   - upsert on moe_number (insert new schools, update existing ones),
   - mark schools that are no longer in the file as closed (never delete).
A safety check stops the import if the file looks much smaller than the data
already in the database (for example, a broken download).
"""

import csv
import os
import sys
from datetime import date

from etl.common import connect, update_data_source

MIN_RATIO = 0.8  # stop if the file has < 80% of the current schools

STATUS_MAP = {"Open": "open", "Proposed": "proposed"}

# School_Donations text -> our short code (migration 005)
DONATIONS_MAP = {
    "Donations may be requested": "may_request",
    "Donations should not be requested, unless for a school camp": "camp_only",
    "Not applicable": "not_applicable",
}

# Ethnicity columns, total response (a student can be in several groups)
ETHNICITY_COLUMNS = ["European", "Māori", "Pacific", "Asian", "MELAA", "Other"]


def school_level(school_type: str) -> str:
    """Simple level for UI filters. Same rules as migration 002."""
    if school_type in ("Full Primary", "Contributing"):
        return "primary"
    if school_type == "Intermediate":
        return "intermediate"
    if school_type.startswith("Secondary"):
        return "secondary"
    if "Composite" in school_type:
        return "composite"
    return "other"


def clean(value: str | None) -> str | None:
    """Trim spaces; turn empty strings into None."""
    if value is None:
        return None
    value = value.strip()
    return value or None


def to_int(value: str | None) -> int | None:
    """'569' -> 569. Text such as 'not applicable' or 'not calculated' -> None."""
    value = clean(value)
    if value is None or not value.isdigit():
        return None
    return int(value)


def to_date(value: str | None) -> date | None:
    """'2026-11-01 00:00:00.0000000' -> date(2026, 11, 1)"""
    value = clean(value)
    return date.fromisoformat(value[:10]) if value else None


def donations(value: str | None, moe: int, name: str | None, problems: list[str]) -> str | None:
    """School_Donations text -> 'may_request' / 'camp_only' / 'not_applicable' (or None)."""
    value = clean(value)
    if value is None:
        return None
    code = DONATIONS_MAP.get(value)
    if code is None:
        problems.append(f"{moe} {name}: unknown donations text {value!r}, left empty")
    return code


def read_rows(path: str) -> tuple[list[tuple], set[int], list[str]]:
    """Return (rows to load, every MoE number in the file, problems)."""
    rows, all_ids, problems = [], set(), []
    # utf-8-sig removes the BOM at the start of the file
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            moe = int(r["School_Id"])
            all_ids.add(moe)
            name = clean(r["Org_Name"])

            status = STATUS_MAP.get(clean(r["Status"]) or "")
            if status is None:
                problems.append(f"{moe} {name}: unknown status {r['Status']!r}, skipped")
                continue
            lat, lng = clean(r["Latitude"]), clean(r["Longitude"])
            if lat is None or lng is None:
                problems.append(f"{moe} {name}: no coordinates, skipped")
                continue

            rows.append(
                (
                    moe,
                    status,
                    name,
                    clean(r["Org_Type"]),
                    school_level(clean(r["Org_Type"]) or ""),
                    clean(r["Authority"]),
                    clean(r["CoEd_Status"]),
                    to_int(r["EQi_Index"]),
                    to_int(r["Total"]),
                    to_date(r["Roll_Date"]),
                    clean(r["Enrolment_Scheme"]) == "Yes",
                    clean(r["Add1_Line1"]),
                    clean(r["Add1_Suburb"]),
                    clean(r["Add1_City"]),
                    clean(r["Territorial_Authority"]),
                    clean(r["Telephone"]),
                    clean(r["Email"]),
                    clean(r["URL"]),
                    clean(r["Statistical_Area_2_Code"]),
                    to_date(r["DateSchoolOpened"]),
                    *(to_int(r[c]) for c in ETHNICITY_COLUMNS),
                    to_int(r["International"]),
                    donations(r["School_Donations"], moe, name, problems),
                    float(lng),
                    float(lat),
                )
            )
    return rows, all_ids, problems


def main(path: str) -> None:
    rows, all_ids, problems = read_rows(path)
    print(f"Read {len(all_ids)} schools from the file; {len(rows)} to load.")
    for p in problems:
        print("  WARNING:", p)

    with connect() as conn:  # one transaction; commits at the end
        current = conn.execute(
            "SELECT count(*) FROM school_directory WHERE status <> 'closed'"
        ).fetchone()[0]
        if current and len(all_ids) < current * MIN_RATIO:
            sys.exit(
                f"STOP: file has {len(all_ids)} schools, database has {current}. "
                "Is the download broken?"
            )

        conn.execute("""
            CREATE TEMP TABLE stg_schools (
                moe_number int, status text, name text, school_type text, level text,
                authority text,
                gender text, eqi smallint, roll int, roll_date date,
                has_enrolment_scheme bool, street text, suburb text, city text,
                territorial_authority text, phone text, email text, website text,
                sa2_code text, opened_on date,
                ethnicity_european int, ethnicity_maori int, ethnicity_pacific int,
                ethnicity_asian int, ethnicity_melaa int, ethnicity_other int,
                international_students int, donations text,
                lng float8, lat float8
            ) ON COMMIT DROP;
            CREATE TEMP TABLE stg_all_ids (moe_number int) ON COMMIT DROP;
        """)
        with conn.cursor() as cur:
            with cur.copy("COPY stg_schools FROM STDIN") as copy:
                for row in rows:
                    copy.write_row(row)
            with cur.copy("COPY stg_all_ids FROM STDIN") as copy:
                for moe in all_ids:
                    copy.write_row((moe,))

        upserted = conn.execute("""
            INSERT INTO school_directory AS s (
                moe_number, status, name, school_type, level, authority, gender, eqi, roll,
                roll_date, has_enrolment_scheme, street, suburb, city,
                territorial_authority, phone, email, website, sa2_code, opened_on,
                ethnicity_european, ethnicity_maori, ethnicity_pacific, ethnicity_asian,
                ethnicity_melaa, ethnicity_other, international_students, donations, geom)
            SELECT moe_number, status, name, school_type, level, authority, gender, eqi, roll,
                   roll_date, has_enrolment_scheme, street, suburb, city,
                   territorial_authority, phone, email, website, sa2_code, opened_on,
                   ethnicity_european, ethnicity_maori, ethnicity_pacific, ethnicity_asian,
                   ethnicity_melaa, ethnicity_other, international_students, donations,
                   ST_Transform(ST_SetSRID(ST_MakePoint(lng, lat), 4326), 2193)
            FROM stg_schools
            ON CONFLICT (moe_number) WHERE status <> 'closed' DO UPDATE SET
                status = EXCLUDED.status, name = EXCLUDED.name,
                school_type = EXCLUDED.school_type, level = EXCLUDED.level,
                authority = EXCLUDED.authority,
                gender = EXCLUDED.gender, eqi = EXCLUDED.eqi, roll = EXCLUDED.roll,
                roll_date = EXCLUDED.roll_date,
                has_enrolment_scheme = EXCLUDED.has_enrolment_scheme,
                street = EXCLUDED.street, suburb = EXCLUDED.suburb, city = EXCLUDED.city,
                territorial_authority = EXCLUDED.territorial_authority,
                phone = EXCLUDED.phone, email = EXCLUDED.email, website = EXCLUDED.website,
                sa2_code = EXCLUDED.sa2_code, opened_on = EXCLUDED.opened_on,
                ethnicity_european = EXCLUDED.ethnicity_european,
                ethnicity_maori = EXCLUDED.ethnicity_maori,
                ethnicity_pacific = EXCLUDED.ethnicity_pacific,
                ethnicity_asian = EXCLUDED.ethnicity_asian,
                ethnicity_melaa = EXCLUDED.ethnicity_melaa,
                ethnicity_other = EXCLUDED.ethnicity_other,
                international_students = EXCLUDED.international_students,
                donations = EXCLUDED.donations,
                geom = EXCLUDED.geom, updated_at = now()
        """).rowcount

        # Schools missing from the file are closed. Use every ID in the file,
        # including skipped rows, so a school without coordinates isn't "closed".
        closed = conn.execute("""
            UPDATE school_directory
            SET status = 'closed', closed_at = now(), updated_at = now()
            WHERE status <> 'closed'
              AND moe_number NOT IN (SELECT moe_number FROM stg_all_ids)
        """).rowcount

        file_date = date.fromtimestamp(os.path.getmtime(path)).isoformat()
        update_data_source(conn, "moe_schools", f"file date {file_date}", len(rows))

    print(f"Done: {upserted} inserted or updated, {closed} marked as closed.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
