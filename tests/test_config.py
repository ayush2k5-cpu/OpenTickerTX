import pytest

from opentickertx.config import CONFIG_PATH_ENV, DATA_DIR_ENV, load_config


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("data_dir", "42"),
        ("workers", "true"),
        ("workers", "4.0"),
        ("workers", "0"),
        ("workers", "17"),
        ("backfill_years", "false"),
        ("backfill_years", '"2"'),
    ],
)
def test_load_config_rejects_invalid_values(tmp_path, monkeypatch, key, value):
    config_path = tmp_path / "config.toml"
    config_path.write_text(f"{key} = {value}\n", encoding="utf-8")
    monkeypatch.setenv(CONFIG_PATH_ENV, str(config_path))
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path / "override"))

    with pytest.raises(ValueError) as exc_info:
        load_config()

    assert key in str(exc_info.value)
    assert str(config_path) in str(exc_info.value)
