-- Bookkeeping tables (prefix meta_).
-- meta_migrations is created by db/migrate.py itself, before any file runs.

CREATE EXTENSION IF NOT EXISTS postgis;

-- Where each dataset comes from: shown in the app's "Where the data comes from" page
-- and updated by every import script (version, time, row count).
CREATE TABLE meta_data_sources (
    id               integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    key              text NOT NULL UNIQUE,      -- e.g. 'schools', 'census_2023'
    name             text NOT NULL,
    publisher        text NOT NULL,
    licence          text NOT NULL,
    url              text NOT NULL,
    source_version   text,
    last_imported_at timestamptz,
    row_count        integer
);
