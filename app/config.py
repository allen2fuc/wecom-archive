from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    corpid: str
    secret: str
    private_key_path: Path = Path("keys") / "wecom_chat_archive_private.pem"
    so_path: Path = Path("sdk") / "C_sdk" / "libWeWorkFinanceSdk_C.so"
    database_url: str = "sqlite:///wecom_archive.db"
    media_dir: Path = Path("static") / "media"
    root_path: str = "/wecom-archive"
    pull_limit: int = 1000
    timeout_sec: int = 10

    model_config = SettingsConfigDict(env_file=".env", env_prefix="WECOM_", extra="ignore")


settings = Settings()
