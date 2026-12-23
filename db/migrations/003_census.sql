-- Census 2023 facts (prefix census_). NULL = Stats NZ suppressed the number ('c').

-- People by age, per SA1. Import-only.
CREATE TABLE census_sa1_ages (
    sa1_code    text NOT NULL,
    census_year smallint NOT NULL,
    population  integer,
    age_05_09   integer,
    age_10_14   integer,
    age_15_19   integer,
    age_0_14    integer,
    age_15_29   integer,
    age_30_64   integer,
    age_65_up   integer,
    PRIMARY KEY (sa1_code, census_year)
);

-- Income, qualifications, ethnicity, birthplace, tenure and crowding, per SA1.
-- Each *_stated column is the base for its topic (people who answered). Import-only.
CREATE TABLE census_sa1_profile (
    sa1_code           text NOT NULL,
    census_year        smallint NOT NULL,
    -- adults' personal income
    income_stated      integer,
    income_0_10k       integer,
    income_10_20k      integer,
    income_20_30k      integer,
    income_30_50k      integer,
    income_50_70k      integer,
    income_70_100k     integer,
    income_100k_up     integer,
    -- highest qualification (adults 15+)
    qual_stated        integer,
    qual_degree        integer,
    -- household income
    households_stated  integer,
    hh_income_0_20k    integer,
    hh_income_20_30k   integer,
    hh_income_30_50k   integer,
    hh_income_50_70k   integer,
    hh_income_70_100k  integer,
    hh_income_100_150k integer,
    hh_income_150_200k integer,
    hh_income_200k_up  integer,
    -- ethnicity (people can choose more than one, so shares add up to more than 100%)
    eth_stated         integer,
    eth_european       integer,
    eth_maori          integer,
    eth_pacific        integer,
    eth_asian          integer,
    eth_melaa          integer,
    eth_other          integer,
    -- birthplace and years since arrival
    birth_stated       integer,
    birth_overseas     integer,
    arrived_0_4        integer,
    -- households: owned vs rented, crowding
    tenure_stated      integer,
    tenure_owned       integer,
    crowd_stated       integer,
    crowded            integer,
    PRIMARY KEY (sa1_code, census_year)
);

-- The suburb summary: SA1 facts added up per suburb (by each SA1's inside point).
CREATE TABLE census_suburb_profile (
    area_id                 integer PRIMARY KEY
                            REFERENCES area_boundaries (id) ON DELETE CASCADE,
    census_year             smallint NOT NULL,
    sa1_count               integer NOT NULL,
    residents               integer,
    school_age              real,
    households              integer,
    median_household_income real,
    qual_stated             integer,
    qual_degree             integer,
    eth_stated              integer,
    eth_european            integer,
    eth_maori               integer,
    eth_pacific             integer,
    eth_asian               integer,
    eth_melaa               integer,
    eth_other               integer,
    birth_stated            integer,
    birth_overseas          integer,
    arrived_0_4             integer,
    tenure_stated           integer,
    tenure_owned            integer,
    crowd_stated            integer,
    crowded                 integer,
    age_total               integer,
    age_0_14                integer,
    age_15_29               integer,
    age_30_64               integer,
    age_65_up               integer
);
