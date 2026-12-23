-- Facts built for the school dashboard (prefix school_).

-- People living in each school's zone (or nearby suburbs when there is no zone),
-- from census SA1s.
CREATE TABLE school_zone_population (
    school_id               integer PRIMARY KEY
                            REFERENCES school_directory (id) ON DELETE CASCADE,
    census_year             smallint NOT NULL,
    area_kind               text NOT NULL DEFAULT 'zone' CHECK (area_kind IN ('zone', 'nearby')),
    area_names              text[],          -- the suburbs used, for 'nearby'
    age_from                smallint NOT NULL,
    age_to                  smallint NOT NULL,
    children                real NOT NULL,   -- children of the school's ages
    residents               real,
    school_age_children     real,            -- aged 5–17
    sa1_count               integer NOT NULL,
    suppressed_sa1          integer NOT NULL,
    adults_income           real,
    median_income           real,            -- adults' personal income, $ a year
    households              real,
    median_household_income real,
    computed_at             timestamptz NOT NULL DEFAULT now()
);

-- Rent inside vs outside the zone: one row per SA2 touched by a school's zone area.
CREATE TABLE school_rent_areas (
    school_id  integer NOT NULL REFERENCES school_directory (id) ON DELETE CASCADE,
    sa2_id     integer NOT NULL REFERENCES area_sa2 (id) ON DELETE CASCADE,
    side       text NOT NULL CHECK (side IN ('inside', 'outside')),
    zone_share real NOT NULL,
    rent       integer,
    bonds      integer,
    PRIMARY KEY (school_id, sa2_id)
);
CREATE INDEX school_rent_areas_sa2_idx ON school_rent_areas (sa2_id);

-- The result shown on the dashboard: "+5% · $732 inside vs $699 outside".
CREATE TABLE school_rent_premium (
    school_id       integer PRIMARY KEY REFERENCES school_directory (id) ON DELETE CASCADE,
    rent_from       date NOT NULL,
    rent_to         date NOT NULL,
    inside_suburbs  integer NOT NULL,
    outside_suburbs integer NOT NULL,
    inside_rent     integer,
    outside_rent    integer,
    premium         real,               -- inside / outside - 1
    computed_at     timestamptz NOT NULL DEFAULT now()
);

-- ERO reports per school, and the judgements parsed from new-format reports.
CREATE TABLE school_ero_reviews (
    id            integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    school_id     integer NOT NULL REFERENCES school_directory (id) ON DELETE CASCADE,
    format        text NOT NULL CHECK (format IN ('school_report', 'older')),
    title         text NOT NULL,
    report_month  date,
    report_date   date,
    url           text NOT NULL,
    health_safety text,
    parse_status  text NOT NULL DEFAULT 'not_applicable'
                  CHECK (parse_status IN ('ok', 'failed', 'not_applicable')),
    area_count    smallint,
    UNIQUE (school_id, url)
);
CREATE INDEX school_ero_reviews_school_idx ON school_ero_reviews (school_id);

CREATE TABLE school_ero_judgements (
    review_id  integer NOT NULL REFERENCES school_ero_reviews (id) ON DELETE CASCADE,
    area       text NOT NULL,
    area_group text NOT NULL CHECK (area_group IN ('conditions', 'outcomes')),
    judgement  text NOT NULL
               CHECK (judgement IN ('excelling', 'doing_well', 'working_towards',
                                    'improvement_required')),
    reason     text,
    label      text,
    "position" smallint,
    PRIMARY KEY (review_id, area)
);

-- National NCEA / UE results by EQI group (fewer / moderate / more barriers).
CREATE TABLE school_ncea_by_eqi_group (
    year          smallint NOT NULL,
    qualification text NOT NULL CHECK (qualification IN ('ncea_l2', 'ncea_l3', 'ue')),
    year_level    smallint NOT NULL,
    eqi_group     text NOT NULL CHECK (eqi_group IN ('fewer', 'moderate', 'more')),
    attained      integer NOT NULL,
    students      integer NOT NULL,
    rate          real NOT NULL,
    PRIMARY KEY (year, qualification, eqi_group)
);

-- The EQI range of each group, per funding year.
CREATE TABLE school_eqi_group_ranges (
    funding_year smallint NOT NULL,
    eqi_group    text NOT NULL CHECK (eqi_group IN ('fewer', 'moderate', 'more')),
    min_eqi      smallint NOT NULL,
    max_eqi      smallint NOT NULL,
    CHECK (min_eqi <= max_eqi),
    PRIMARY KEY (funding_year, eqi_group)
);
