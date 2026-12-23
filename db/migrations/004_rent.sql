-- Rent (prefix rent_): MBIE bond data, quarterly, per SA2.

CREATE TABLE rent_bonds (
    id             integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sa2_id         integer NOT NULL REFERENCES area_sa2 (id),
    quarter        date NOT NULL,     -- first day of the quarter
    dwelling_type  text NOT NULL
                   CHECK (dwelling_type IN ('all', 'house', 'apartment', 'flat', 'room',
                                            'boarding_house')),
    bedrooms       text NOT NULL CHECK (bedrooms IN ('1', '2', '3', '4', '5+', 'all')),
    bond_count     integer,
    median_rent    integer,           -- $ a week
    lower_quartile integer,
    upper_quartile integer,
    imported_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (sa2_id, quarter, dwelling_type, bedrooms)
);
