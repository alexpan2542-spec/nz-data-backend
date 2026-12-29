"""App settings, read from environment variables (or a .env file).

Why: the same code runs on the Mac and on the server; only the settings change.
Spring equivalent: application.properties + @ConfigurationProperties.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # SQLAlchemy URL. "postgresql+psycopg" = PostgreSQL through the psycopg 3 driver.
    # Locally, an empty host means the Unix socket and your macOS user name.
    database_url: str = "postgresql+psycopg:///nzgeo"
    # Frontends allowed to call this API from a browser (Vite dev server by default).
    cors_origins: list[str] = ["http://localhost:5173"]
    # How long browsers may reuse an API answer, in seconds. 1 hour on a real
    # server (the data changes a few times a year); 0 while developing.
    cache_max_age: int = 3600
    # Print every SQL statement (useful for learning, too noisy for normal use).
    sql_echo: bool = False
    # Show DOC photos with a non-commercial (CC BY-NC...) licence. Fine while KiwiTrail
    # is a free portfolio app; set to false if it ever earns money (ads, payments).
    show_non_commercial_photos: bool = True

    # Sign in with Google: each app's OAuth client ID (Google Cloud Console), by app
    # name. One client ID per app, so a token says which app it was made for (its
    # "aud"). In .env: GOOGLE_CLIENT_IDS={"kiwitrail": "1234-abc.apps.googleusercontent.com"}
    # Empty = sign-in is off (every token is refused).
    google_client_ids: dict[str, str] = {}
    # How long a sign-in lasts (the session cookie and its database row)
    session_days: int = 30
    # Send the session cookie over HTTPS only. Browsers treat http://localhost as
    # secure, so this can stay on while developing.
    session_cookie_secure: bool = True

    @property
    def psycopg_dsn(self) -> str:
        """The same URL for plain psycopg (migrations, ETL bulk COPY): no "+psycopg" part."""
        return self.database_url.replace("postgresql+psycopg://", "postgresql://", 1)


settings = Settings()
