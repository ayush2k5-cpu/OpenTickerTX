import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

CONFIG_PATH_ENV = "OPENTICKERTX_CONFIG"
DATA_DIR_ENV = "OPENTICKERTX_DATA_DIR"
DEFAULT_CONFIG_PATH = Path.home() / ".opentickertx.toml"
DEFAULT_DATA_DIR = Path.home() / ".opentickertx"


@dataclass(frozen=True)
class Config:
    data_dir: Path
    backfill_years: int = 1
    workers: int = 4

    @property
    def db_path(self) -> Path:
        return self.data_dir / "opentickertx.duckdb"


def load_config() -> Config:
    """Data folder: env override first, then the config file, then the default."""
    config_path = Path(os.environ.get(CONFIG_PATH_ENV, DEFAULT_CONFIG_PATH))
    data_dir = DEFAULT_DATA_DIR
    settings: dict = {}
    if config_path.is_file():
        with config_path.open("rb") as f:
            settings = tomllib.load(f)
        data_dir = Path(settings.get("data_dir", data_dir)).expanduser()
    if env_dir := os.environ.get(DATA_DIR_ENV):
        data_dir = Path(env_dir).expanduser()
    return Config(
        data_dir=data_dir,
        backfill_years=settings.get("backfill_years", 1),
        workers=settings.get("workers", 4),
    )
