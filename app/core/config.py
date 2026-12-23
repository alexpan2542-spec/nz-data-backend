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

    @property
    def psycopg_dsn(self) -> str:
        """The same URL for plain psycopg (migrations, ETL bulk COPY): no "+psycopg" part."""
        return self.database_url.replace("postgresql+psycopg://", "postgresql://", 1)


settings = Settings()
