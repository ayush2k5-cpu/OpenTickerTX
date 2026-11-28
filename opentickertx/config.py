import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

CONFIG_PATH_ENV = "OPENTICKERTX_CONFIG"
DATA_DIR_ENV = "OPENTICKERTX_DATA_DIR"
DEFAULT_CONFIG_PATH = Path.home() / ".opentickertx.toml"
DEFAULT_DATA_DIR = Path.home() / ".opentickertx"


class InvalidConfigError(ValueError):
    pass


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
    settings: dict = {}
    if config_path.is_file():
        with config_path.open("rb") as f:
            settings = tomllib.load(f)
    data_dir_setting = settings.get("data_dir", str(DEFAULT_DATA_DIR))
    if not isinstance(data_dir_setting, str):
        raise InvalidConfigError(f"data_dir in {config_path} must be a string")
    workers = settings.get("workers", 4)
    if type(workers) is not int or not 1 <= workers <= 16:
        raise InvalidConfigError(f"workers in {config_path} must be an integer from 1 to 16")
    backfill_years = settings.get("backfill_years", 1)
    if type(backfill_years) is not int:
        raise InvalidConfigError(f"backfill_years in {config_path} must be an integer")
    data_dir = Path(data_dir_setting).expanduser()
    if env_dir := os.environ.get(DATA_DIR_ENV):
        data_dir = Path(env_dir).expanduser()
    return Config(
        data_dir=data_dir,
        backfill_years=backfill_years,
        workers=workers,
    )
