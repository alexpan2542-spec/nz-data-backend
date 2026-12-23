-- Map areas (prefix area_). All geometry is stored in NZTM (EPSG:2193, metres).

-- Stats NZ SA2 areas (2019 boundaries): the unit MBIE rent data is published for.
CREATE TABLE area_sa2 (
    id             integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sa2_code       text NOT NULL UNIQUE,
    name           text NOT NULL,
    geom           geometry(MultiPolygon, 2193) NOT NULL,
    geom_display   geometry(MultiPolygon, 2193) NOT NULL,  -- simplified, for the map
    source_version text NOT NULL,
    imported_at    timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX area_sa2_geom_idx ON area_sa2 USING gist (geom);
CREATE INDEX area_sa2_geom_display_idx ON area_sa2 USING gist (geom_display);

-- Suburbs (LINZ localities) and districts (Stats NZ territorial authorities).
CREATE TABLE area_boundaries (
    id             integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    level          text NOT NULL
                   CHECK (level IN ('region', 'district', 'local_board', 'suburb')),
    code           text NOT NULL,
    name           text NOT NULL,
    kind           text,               -- LINZ locality type (suburb, town, ...)
    town_city      text,               -- the council that holds most of it
    parent_id      integer REFERENCES area_boundaries (id),
    geom           geometry(MultiPolygon, 2193) NOT NULL,
    geom_display   geometry(MultiPolygon, 2193) NOT NULL,
    source         text NOT NULL CHECK (source IN ('statsnz', 'linz')),
    source_version text NOT NULL,
    imported_at    timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (level, code)
);
CREATE INDEX area_boundaries_geom_idx ON area_boundaries USING gist (geom);
CREATE INDEX area_boundaries_geom_display_idx ON area_boundaries USING gist (geom_display);
CREATE INDEX area_boundaries_level_idx ON area_boundaries (level);
CREATE INDEX area_boundaries_parent_idx ON area_boundaries (parent_id);

-- Which SA2s overlap each suburb, and how much (used to give a suburb its rent).
CREATE TABLE area_suburb_sa2 (
    area_id       integer NOT NULL REFERENCES area_boundaries (id) ON DELETE CASCADE,
    sa2_id        integer NOT NULL REFERENCES area_sa2 (id),
    overlap_share real NOT NULL CHECK (overlap_share > 0 AND overlap_share <= 1),
    PRIMARY KEY (area_id, sa2_id)
);
CREATE INDEX area_suburb_sa2_sa2_idx ON area_suburb_sa2 (sa2_id);

-- Stats NZ SA1 areas (2023): the smallest census unit. Import-only: used to build
-- zone and suburb facts, never sent to the live server.
CREATE TABLE area_sa1 (
    sa1_code       text PRIMARY KEY,
    geom           geometry(MultiPolygon, 2193) NOT NULL,
    source_version text NOT NULL,
    imported_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX area_sa1_geom_idx ON area_sa1 USING gist (geom);
