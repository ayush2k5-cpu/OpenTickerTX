from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from opentickertx.api import create_app
from opentickertx.store import open_store


@pytest.fixture
def ui(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>index</html>")
    (dist / "assets" / "app.js").write_text("app")
    con = open_store(tmp_path / "data.duckdb")
    with TestClient(create_app(con, dist), base_url="http://127.0.0.1") as client:
        yield client
    con.close()


def test_serves_built_files(ui):
    assert ui.get("/assets/app.js").text == "app"
    assert ui.get("/screener").text == "<html>index</html>"


@pytest.mark.parametrize(
    "path",
    [
        "/%5C%5Cexample.invalid%5Cshare%5Cfile",
        "/%2F%2Fexample.invalid%2Fshare%2Ffile",
        "/C:%5CWindows%5Cwin.ini",
        "/%5CWindows%5Cwin.ini",
        "/assets%5C..%5C..%5Csecret",
        "/assets/D:file",
        "/assets/x/Z:%5Cfile",
        "/assets/NUL",
        "/assets/con.txt",
        "/COM1/file",
        "/COM%C2%B9/file",
        "/COM%C2%B2",
        "/COM%C2%B3.txt",
        "/assets/lpt%C2%B9",
        "/assets/LPT%C2%B2.js",
        "/LPT%C2%B3/x",
    ],
)
def test_paths_outside_the_ui_are_never_touched(ui, monkeypatch, path):
    # A network path must be refused before any file system call, or Windows contacts that host.
    touched = []

    def record(self, *args, **kwargs):
        touched.append(str(self))
        raise OSError("blocked in test")

    monkeypatch.setattr(Path, "resolve", record)
    response = ui.get(path)

    assert response.text == "<html>index</html>"
    assert touched == []
