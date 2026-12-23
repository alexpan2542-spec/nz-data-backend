-- Schools (prefix school_): the MOE directory, zones and rolls.

-- One row per school from the MOE Schools Directory. A closed school keeps its row
-- (status = 'closed'); MOE numbers can be reused, so only one open row per number.
CREATE TABLE school_directory (
    id                     integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    moe_number             integer NOT NULL,
    status                 text NOT NULL DEFAULT 'open'
                           CHECK (status IN ('open', 'proposed', 'closed')),
    name                   text NOT NULL,
    school_type            text NOT NULL,     -- MOE type, e.g. 'Full Primary'
    level                  text NOT NULL
                           CHECK (level IN ('primary', 'intermediate', 'secondary',
                                            'composite', 'other')),
    authority              text,              -- State, State: Integrated, Private, ...
    gender                 text,
    eqi                    smallint,          -- Equity Index: higher = more barriers
    roll                   integer,
    roll_date              date,
    has_enrolment_scheme   boolean NOT NULL DEFAULT false,
    donations              text
                           CHECK (donations IN ('may_request', 'camp_only', 'not_applicable')),
    international_students integer,
    ethnicity_european     integer,
    ethnicity_maori        integer,
    ethnicity_pacific      integer,
    ethnicity_asian        integer,
    ethnicity_melaa        integer,
    ethnicity_other        integer,
    street                 text,
    suburb                 text,
    city                   text,
    territorial_authority  text,
    phone                  text,
    email                  text,
    website                text,
    sa2_code               text,
    opened_on              date,
    geom                   geometry(Point, 2193) NOT NULL,
    imported_at            timestamptz NOT NULL DEFAULT now(),
    updated_at             timestamptz NOT NULL DEFAULT now(),
    closed_at              timestamptz
);
COMMENT ON COLUMN school_directory.donations IS
    'may_request = "Donations may be requested"; camp_only = the school gets extra funding '
    'and should not ask for donations, except for school camps; not_applicable = private '
    'schools (they charge fees)';
CREATE UNIQUE INDEX school_directory_moe_current_uq
    ON school_directory (moe_number) WHERE status <> 'closed';
CREATE INDEX school_directory_geom_idx ON school_directory USING gist (geom);
CREATE INDEX school_directory_level_idx ON school_directory (level);
CREATE INDEX school_directory_ta_idx ON school_directory (territorial_authority);

-- Enrolment zones (MOE). A school can have more than one polygon.
CREATE TABLE school_zones (
    id             integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    moe_poly_id    integer NOT NULL UNIQUE,
    school_id      integer NOT NULL REFERENCES school_directory (id),
    name           text NOT NULL,
    approved_on    date,
    effective_from date,
    geom           geometry(MultiPolygon, 2193) NOT NULL,
    source_version text NOT NULL,
    imported_at    timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX school_zones_geom_idx ON school_zones USING gist (geom);
CREATE INDEX school_zones_school_idx ON school_zones (school_id);

-- Roll history (1 July each year): total, international students and ethnicity.
-- Keyed by MOE number, so years before a school's current directory row still count.
CREATE TABLE school_rolls (
    moe_number             integer NOT NULL,
    year                   smallint NOT NULL CHECK (year BETWEEN 2000 AND 2100),
    roll_date              date NOT NULL,
    total                  integer,
    international_students integer,
    ethnicity_european     integer,
    ethnicity_maori        integer,
    ethnicity_pacific      integer,
    ethnicity_asian        integer,
    ethnicity_melaa        integer,
    ethnicity_other        integer,
    PRIMARY KEY (moe_number, year)
);

-- Students per year level (Year 1–13, plus 14–15 for special cases), per year.
CREATE TABLE school_roll_year_levels (
    moe_number integer NOT NULL,
    year       smallint NOT NULL,
    year_level smallint NOT NULL CHECK (year_level BETWEEN 1 AND 15),
    students   integer NOT NULL,
    PRIMARY KEY (moe_number, year, year_level)
);

-- Which year levels a school teaches, e.g. Years 1–8: from the school type, or from
-- the roll when the type is too vague.
CREATE TABLE school_years_taught (
    moe_number integer PRIMARY KEY,
    year_from  smallint NOT NULL CHECK (year_from BETWEEN 1 AND 13),
    year_to    smallint NOT NULL,
    source     text NOT NULL CHECK (source IN ('type', 'roll')),
    type_from  smallint NOT NULL,
    type_to    smallint NOT NULL,
    CHECK (year_to >= year_from AND year_to <= 13)
);
