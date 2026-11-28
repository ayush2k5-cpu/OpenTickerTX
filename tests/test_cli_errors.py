import duckdb
import pytest

from opentickertx import cli, store
from opentickertx.config import CONFIG_PATH_ENV, DATA_DIR_ENV, Config


@pytest.fixture(
    params=[("start",), ("update",), ("update", "--fundamentals"), ("--fetch-universes", "on")]
)
def command(request):
    return request.param


@pytest.fixture
def config_path(tmp_path, monkeypatch):
    path = tmp_path / "config.toml"
    monkeypatch.setenv(CONFIG_PATH_ENV, str(path))
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path))
    return path


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("workers = [", "Invalid TOML in the config file"),
        ("workers = 0", "workers in {path} must be an integer from 1 to 16"),
    ],
)
def test_config_errors_exit_with_one_message(command, config_path, content, message, capsys):
    config_path.write_text(content, encoding="utf-8")

    with pytest.raises(SystemExit) as error:
        cli.main(command)

    assert error.value.code.startswith(f"opentickertx: {message.format(path=config_path)}")
    assert len(error.value.code.splitlines()) == 1
    assert capsys.readouterr() == ("", "")


def test_newer_database_exits_before_ui_build(command, config_path, monkeypatch, capsys):
    newer_version = store.SCHEMA_VERSION + 1
    with duckdb.connect(str(Config(data_dir=config_path.parent).db_path)) as con:
        con.execute("CREATE TABLE schema_version (version INTEGER PRIMARY KEY)")
        con.execute("INSERT INTO schema_version VALUES (?)", [newer_version])
    monkeypatch.setattr(cli, "ensure_ui_built", lambda: pytest.fail("UI build should not run"))

    with pytest.raises(SystemExit) as error:
        cli.main(command)

    assert error.value.code == (
        "opentickertx: The data file is from a newer OpenTickerTX version "
        f"(schema {newer_version}; this version supports up to {store.SCHEMA_VERSION})."
    )
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize(
    ("module", "name", "error"),
    [
        (cli, "load_config", ValueError),
        (store, "migrate", RuntimeError),
    ],
)
def test_unrelated_errors_propagate(config_path, monkeypatch, module, name, error):
    def fail(*args):
        raise error("unexpected failure")

    monkeypatch.setattr(module, name, fail)

    with pytest.raises(error, match="unexpected failure"):
        cli.main(["update"])
