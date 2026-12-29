-- Sign in with Google: user accounts and their sessions.
-- Shared by every app on this API (KiwiTrail now, others later): the same
-- Google account is the same user in every app.

CREATE TABLE user_accounts (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    -- Google's id for the account ("sub" in the ID token): never changes and
    -- is the same in every app. The email can change, so it is not the key.
    google_sub    text NOT NULL UNIQUE,
    email         text NOT NULL,
    name          text,
    picture_url   text,
    created_at    timestamptz NOT NULL DEFAULT now(),
    last_login_at timestamptz NOT NULL DEFAULT now()
);

-- One row per signed-in browser. The browser holds a random token in an
-- httpOnly cookie; we keep only its SHA-256 hash, so someone who reads this
-- table still can't sign in as anyone. Sign out = delete the row.
CREATE TABLE user_sessions (
    token_hash bytea PRIMARY KEY CHECK (length(token_hash) = 32),
    user_id    bigint NOT NULL REFERENCES user_accounts (id) ON DELETE CASCADE,
    app        text NOT NULL,  -- which app it was signed in from (e.g. 'kiwitrail')
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL
);
CREATE INDEX user_sessions_user_id ON user_sessions (user_id);
