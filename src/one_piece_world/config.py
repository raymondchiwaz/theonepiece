from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "sqlite+aiosqlite:///./one_piece_world.db"
    chopper_token: str = ""
    morgans_token: str = ""
    imu_token: str = ""
    discord_guild_id: int | None = None
    staff_role_id: int | None = None
    public_base_url: str = "http://localhost:8000"
    anime_safe_default: bool = True
    territory_threshold: float = 100
    berry_stake: int = 50
    poach_window_hours: int = 48
    davy_prepare_hours: int = 24
    challenge_expiry_hours: int = 48
    sail_cooldown_hours: int = 20
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-v4-flash"


@lru_cache
def settings() -> Settings:
    return Settings()
