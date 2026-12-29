"""Settings, read from environment variables."""

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """EvalRelay settings that change between environments."""

    model_config = SettingsConfigDict(env_prefix="EVALRELAY_")

    # No default, so a deployment that forgets it fails at startup.
    # SecretStr keeps the password out of logs.
    database_url: SecretStr
