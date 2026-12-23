# Plan: School dashboard for parents

Status: **approved 2026-12-22** (all 5 decisions in section 7). Phase 0 started.

## 1. Goal

A new parent opens a school and, in one panel, sees clear answers to:

1. **What do the official reviewers say?** (ERO)
2. **How do students do?** (NCEA, secondary schools only)
3. **How much do families want this school?** (demand)
4. **Who goes there, and what does it cost?** (school community facts)

Rule: **show facts from official sources, explain them in plain English, and compare fairly.**
No single "good / bad" score (see section 3).

## 2. What parents want to know → what data answers it

| Parent question | Data | Source | Status |
|---|---|---|---|
| Is the school well run? Are kids learning? | ERO review: judgements on 14 areas, 4-point scale; new format for schools visited from Term 2 2026 | ero.govt.nz (one report per school) | 🔍 check terms and format |
| Do students pass NCEA / get UE? | NCEA L1–3, UE, endorsements | NZQA secondary school statistics | 🔍 bulk files are national/region/EQI group; **per-school file not confirmed** |
| Do kids actually attend? | Regular attendance (> 90% of a term) | Education Counts attendance | 🔍 per-school download not confirmed |
| Do families want it? | Enrolment scheme (zoned) | schools directory | ✅ have it |
| | Roll growth over 5–10 years | Education Counts school rolls (yearly, per school) | 🔍 download |
| | Rent inside the zone vs nearby | MBIE rents + zones | ✅ have both: compute it |
| | House prices in the zone | No free official per-property source (QV/CoreLogic/REINZ are paid) | ❌ use rent instead |
| Who goes there? | Roll, ethnicity mix, international students | schools directory | ✅ in the file, not imported yet |
| What challenges does the school face? | Equity Index (EQI) | schools directory | ✅ in the file, not imported yet |
| What does it cost? | Donations scheme, type (state / integrated / private) | schools directory | ✅ partly imported |

## 3. Why no single "school quality score"

- **It isn't objective.** Every weight (how much ERO vs NCEA vs demand?) is a personal opinion.
  Two honest people would get different rankings.
- **It mostly measures family income.** NCEA results and house prices follow the area's wealth.
  A school in a poorer area can teach very well and still rank low.
- **Legal and fairness risk.** A public site that labels a named school "bad" can be challenged
  (misleading claims, damage to reputation). NZ deliberately has no official league tables.
- **Ethnicity and parents' background must never be in a score.** Showing the school's
  community mix as a fact is fine (parents ask for it, and it's official data). Using it to
  rate a school is discrimination. EQI is shown with an explanation, never as "better / worse".

What we do instead:
- **Show each part separately**, with its source and date.
- **Compare fairly**: NCEA against schools in the **same EQI group** (NZQA publishes this),
  not only the national average.
- **One transparent "demand" index is OK** (it measures popularity, not quality), with its
  parts shown (section 4).

## 4. Demand index (popularity, not quality)

Shown as a 0–100 number **with its parts visible**, and the label "How much families want
this school", not "how good it is".

| Part | Measure | Why |
|---|---|---|
| Zoned | Has an enrolment scheme: yes / no | A zone means more applicants than places |
| Roll growth | Roll change over 5 years, as a percentile among similar schools (same type) | Growing = word of mouth |
| Rent premium | Median 3-bed rent of suburbs mostly inside the zone ÷ median of suburbs within 5 km but outside the zone − 1, as a percentile | Families pay more to live in a wanted zone |

**Rent premium as built (phase 2, 2026-12-22)**, `etl/build_rent_premium.py`:
- Rent per suburb (SA2 2019): 3 bedrooms, all dwelling types, last 4 quarters, quarterly medians
  weighted by new bonds; a suburb needs ≥ 10 new tenancies in the year (6 bonds gave $180/week).
- Inside = suburbs ≥ 50% inside the current zone; outside = < 10% inside with their centre
  within 5 km of the zone; partly-inside suburbs are left out.
- Needs ≥ 1 suburb with rent inside and ≥ 3 outside. Ranked within school level.
- Result: 1,243 zoned schools; 633 with a premium (median 0%, range −42% to +51%); 610 "not
  enough rent data" (mostly small-town zones). Examples: Auckland Grammar +16% (higher than
  97% of secondary schools with a zone), Macleans College +5%, Silverdale Normal 0%.
- The build is derived data: rerun after every rent or zone import.

**Zone population, built 2026-12-22** (migrations 012–013, `import_census.py`,
`build_zone_population.py`, `zone_population` section): children of the school's ages in the
zone (2023 Census SA1, area-weighted; 5-year bands spread evenly over ages). The school's ages
come from the year levels it really teaches in the latest roll (≥ 10 students and ≥ 5% of the
roll), because the MoE type can mislead (Berkley: "Year 7-10" but 372 Y7, 381 Y8, 18 Y9).
1,264 zoned schools; national median roll ÷ children 0.82. Alex's test schools: Hukanui 0.85,
Silverdale 0.82, Berkley 0.81, Hillcrest Normal 0.79 (Hillcrest High 0.72), so on its own it
does NOT separate them: most local children go to their local zoned school everywhere.
No census after 2023: the next official count is planned for 2030 (admin data); Stats NZ's
annual subnational estimates (SA2, age, June 2025) could update the totals later.

**Decision (Alex, 2026-12-22, later the same day): facts only for now.** The dashboard shows
no index or ranking the app calculates (demand index, roll growth / rent / EQI rankings, rent
premium headline). Reason: tested on four Hamilton schools Alex knows, the demand index was
wrong for two: Berkley Normal Middle (popular, full, so its roll can't grow; compared with only
~5 "Restricted Composite" schools; huge zone hides any rent premium) and Silverdale Normal
(grows from families renting near the university, not from choice). The API still computes
these (unused) for the next design. Ideas for that design: students ÷ zone children of the
school's ages (census), compared with neighbouring zones; growth relative to local child
growth; zone history; rent only as a fact (suburbs sit in several zones at once).

**Decision (Alex, 2026-12-22): "zoned" is shown as a fact beside the index, not as a part.**
A yes/no would move the index by a third on its own, and only zoned schools can have a
rent premium anyway. So the index = average of roll growth and rent premium.
✅ Built 2026-12-22 as the `demand` section of `/api/schools/{id}/dashboard`, worked out
per request from the two rankings (no extra table). Examples: Macleans College 76
(roll 79, rent 74), Silverdale Normal 64 (roll 74, rent 54).

Each part becomes a 0–100 percentile; the index is their average. Schools without a zone
or without enough rent data show "not enough data" for that part, and the index uses the rest.

**Zone density (added at Alex's request, 2026-12-22): shown, but not in the index (for now).**
Students ÷ zone area (km²), compared **only with nearby schools of the same level**
(primary / intermediate / secondary, within ~5 km), e.g. "1.8× the nearby average".
Comparing with neighbours removes most of the city-vs-rural difference. Shown in the Demand
section as its own line; after seeing real numbers we decide whether it joins the index.
Caveats shown with it: zones with farmland or parks look "less dense"; a school with many
out-of-zone students looks denser. A better later version: students ÷ school-age children
living in the zone (Stats NZ census by SA2), i.e. "what share of local kids choose it".

**Original note on "roll ÷ zone area" (kept for the record):** rejected as an index part. Zone size depends on housing density (a city zone is
small, a rural one huge), not on how wanted the school is. Roll growth and rent premium
measure demand more directly.

## 5. The dashboard (school details panel)

```
Macleans College                          Secondary · Y9–13 · State · Co-ed
─────────────────────────────────────────────────────────────────────
ERO REVIEW (Jun 2026, new format)                       [Full report ↗]
  ● Doing well in 11 of 14 areas · ● Working towards in 3
  (older-format reviews: date + link only, "not comparable")

NCEA RESULTS (2025)                   this school │ similar schools │ NZ
  Level 2   ████████████ 91%          ███████ 82% │ ██████ 78%
  UE        ██████████ 74%            █████ 55%   │ ████ 50%
  [5-year trend chart]

DEMAND  78/100  "Families want this school more than most"
  Zoned ✓ · Roll +12% in 5 yrs · Rent in zone +9% vs nearby

SCHOOL COMMUNITY (Ministry of Education, roll date Jul 2026)
  2,600 students · ethnicity bar (European / Māori / Pacific / Asian / MELAA / Other)
  International: 140 · Equity Index 405 (fewer barriers than most; this is
  about students' circumstances, not teaching quality) · Donations scheme: yes
─────────────────────────────────────────────────────────────────────
How we measure ↗   (a page explaining every number and its source)
```

## 6. Build phases

| Phase | What | Needs | Size |
|---|---|---|---|
| **0. Data check** | Download one file / report of each source and look inside: ERO report format + reuse terms (and whether ERO offers a bulk dataset); NZQA files (per-school?); attendance Excel (per-school?); school rolls by year | Alex downloads what Claude can't reach | 1 session |
| **1. Quick win: directory facts** | Import EQI, roll by ethnicity, international, donations into `schools` (migration). Panel section "School community" | Nothing: file already in `data/raw/` | Small |
| **2. Rent premium** | SQL: for each zoned school, suburbs inside vs within 5 km outside the zone (by `area_sa2` overlap), median 3-bed rent of each. New table `school_demand` (refresh after each rent import) | Nothing: have both | ✅ Done 2026-12-22 |
| **3. Roll history** | Import yearly rolls per school → `school_rolls (school_id, year, roll)`; growth + small trend chart | Rolls file | Small |
| **4. NCEA** | If per-school data exists: `ncea_results (school_id, year, measure, level, rate)` + EQI-group comparison rows; chart in panel. If not: show only the EQI-group national figures as context, and link to NZQA's school page | Phase 0 answer | ✅ Done 2026-12-22 (EQI-group context): migrations 008–009, `import_ncea.py`, `import_eqi_groups.py`, `ncea` section. School's group = current EQI in the latest funding year's ranges (2026); no group for private schools, Te Kura and the notional EQI 569. Only Composite and Secondary (Year 7/9/11–15) schools |
| **5. ERO** | `ero_reviews (school_id, report_date, format, url)` + `ero_judgements (review_id, area, rating)`. Import the report, keep the original, parse the summary table. Only after the terms check in phase 0 | Phase 0 answer | ✅ Built 2026-12-22: migrations 010–011, `fetch_ero.py` (polite download, resumable) + `import_ero.py` (local parse), `ero` section. Areas are not always 14: area schools add Reading / Writing / Mathematics and Māori-medium units add more, so labels are stored as printed and checked against the report's own count. **Full crawl (92 min):** 2,576 schools; 2,176 have at least one ERO report; 199 new-format reports, 196 parsed. The 3 not parsed are errors in ERO's PDFs (an area printed twice; a stated count that doesn't match the rows): the dashboard links to the PDF. Layout quirks handled: Overviews with no section headings, wrapped labels, rows with no blank line between them, other count wordings |
| **6. Dashboard + "How we measure" page** | Panel sections, charts, methods page, data dates everywhere | Phases 1–5 | Medium |

Suggested order: **0 → 1 → 2 → 3 → 6 (first version) → 4 → 5**. Phases 1–3 use data we
have or can get easily, so parents see something useful early; ERO and NCEA depend on what
phase 0 finds.

Charts: start with simple bars in plain SVG/CSS (no chart library); add a library only if
the NCEA trend chart needs one.

## 6b. Phase 0 results (2026-12-22)

| Source | Finding | Next step |
|---|---|---|
| **ERO** | Licence **CC BY 4.0** (reuse allowed, credit "Education Review Office"; not the logo). `robots.txt` doesn't block normal clients. ERO's institution id **= MoE school id** (`ero.govt.nz/institution/120/...` = Ōtūmoetai College, our id 120), so matching is free. Each school page links its new-format PDF ("School Report – … 120.pdf") and older HTML reports (site has reports from Oct 2019). The PDF's **Overview** table has all **14 areas** + judgement (Excelling / Doing well / Working towards / Improvement required) + one-line reason, and the report date; `pdftotext -layout` reads it cleanly. Sample: `data/raw/ero-sample-school-120.pdf` | Import script: visit each school page **slowly** (1 request / 2 s, own User-Agent), download new-format PDFs only, parse the Overview. Re-run once a term |
| **NCEA** | **No per-school data** is published. The old per-school NZQA page now redirects to the national page. Files: national, gender, ethnicity, region, **EQI group** (Fewer / Moderate / More barriers), 2019–2025. Sample: `data/raw/nzqa-ncea-by-eqi-group-2025.csv` | Show the EQI-group figures as context only ("schools like this one"). Per-school results: later, by an Official Information Act request to NZQA, or not at all |
| **Rolls by year** ✅ | `data/raw/student-rolls-by-school-2010-2026.xlsx`: one sheet per year (2010–2026), 1 July rolls, `School ID` + `Total` + ethnicity. Column order changes between years (Decile dropped 2022, gender split 2023), so the import finds columns **by header name**. `*` = suppressed value | ✅ Phase 3 done 2026-12-22: migration 006 `school_rolls` (43,194 rows, 2010–2026), `etl/import_rolls.py`, `rolls` section in `/dashboard` (5-year change ranked within school type, schools under 30 students not ranked), chart in the temporary modal |
| **Attendance** ❌ | `data/raw/attendance-2022-2026-term3.xlsx` has national, ethnicity, region, TA, EQI… sheets, **no per-school sheet** | Skip. ERO judges attendance for each school (one of the 14 areas) |
| **Directory facts** | Already in `data/raw/schools-directory.csv`: `EQi_Index`, `Total`, `European` … `International`, `School_Donations`, `CoEd_Status` | ✅ Phase 1 done 2026-12-22: migration 005, `/dashboard` endpoint (community section), temporary modal in the frontend |
| **Zone population** (Alex, 2026-12-22: children aged 5–17) ✅ data | `data/raw/census-2023-sa1-wide.csv` (118 MB, Stats NZ's static "wide" file `CEN23_TBT_012_WIDE_SA1.csv`): one row per SA1 (all **33,164**, = the boundary file), 1,379 columns = all 499 topics × 2013/2018/2023. Header: 4 rows (Variable, Category, Classification level, Subject population) + a year row. `c` = suppressed (≈1,100 tiny SA1s per age column). SA1 sums match the NZ total row within random rounding (5–9: 311,667 vs 311,736). Also has personal income, highest qualification, years at address, home ownership, birthplace … for later. The earlier 1.5 GB long-format export was cut off: don't use it | Import keeps 2023 age rows (as02–as04); zone children = Σ SA1 children × share of SA1 area in the zone; match the school's ages (primary 5–10 …) |

## 7. Decisions for Alex

1. **No single quality score**; separate sections + one **demand index**. Agree?
2. **Rent premium instead of house prices** (no free official house price data per property).
3. **Ethnicity shown as a fact, never in any score**; EQI shown with its plain-English meaning.
4. **Phase order** 0 → 1 → 2 → 3 → 6 → 4 → 5.
5. **ERO:** only automate downloading after checking ERO's terms; if unclear, ask ERO for the
   data (email or Official Information Act request) instead of scraping.
