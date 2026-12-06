from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"), env_file_encoding="utf-8", extra="ignore"
    )
    database_url: str = "sqlite:///./orchestr.db"
    
        
    
    cors_origins: str = "http://localhost:3000"
    agent_max_tool_iterations: int = 8
    plan_step_max_attempts: int = 2
    plan_step_timeout_seconds: int = 180
    plan_max_steps_per_run: int = 15
    plan_step_max_tool_iterations: int = 4
    specialist_max_calls_per_turn: int = 3
    scheduler_interval_seconds: int = 30

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
