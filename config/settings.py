from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


load_dotenv()


class Settings(BaseSettings):
    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")
    openai_base_url: str = Field(default="https://api.openai.com/v1", alias="OPENAI_BASE_URL")
    openai_model: str = Field(default="gpt-4o-mini", alias="OPENAI_MODEL")
    openai_timeout_seconds: float = Field(default=120.0, alias="OPENAI_TIMEOUT_SECONDS")

    library_dir: Path = Field(default=Path("./library"), alias="LIBRARY_DIR")
    incoming_dir: Path = Field(default=Path("./incoming_papers"), alias="INCOMING_DIR")
    database_path: Path = Field(default=Path("./literature.db"), alias="DATABASE_PATH")

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def papers_dir(self) -> Path:
        return self.library_dir / "papers"

    @property
    def texts_dir(self) -> Path:
        return self.library_dir / "texts"

    @property
    def sections_dir(self) -> Path:
        return self.library_dir / "sections"

    @property
    def summaries_dir(self) -> Path:
        return self.library_dir / "summaries"

    @property
    def figures_dir(self) -> Path:
        return self.library_dir / "figures"

    @property
    def figure_boards_dir(self) -> Path:
        return self.library_dir / "figure_boards"

    @property
    def translations_dir(self) -> Path:
        return self.library_dir / "translations"

    @property
    def reviews_dir(self) -> Path:
        return self.library_dir / "reviews"

    @property
    def tasks_dir(self) -> Path:
        return self.library_dir / "tasks"

    @property
    def exports_dir(self) -> Path:
        return Path("./exports")

    def ensure_dirs(self) -> None:
        for path in [
            self.library_dir,
            self.papers_dir,
            self.texts_dir,
            self.sections_dir,
            self.summaries_dir,
            self.figures_dir,
            self.figure_boards_dir,
            self.translations_dir,
            self.reviews_dir,
            self.tasks_dir,
            self.incoming_dir,
            self.exports_dir,
        ]:
            path.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_dirs()
    return settings
