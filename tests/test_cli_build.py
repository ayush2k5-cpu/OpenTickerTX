import os
from types import SimpleNamespace

from opentickertx import cli


def fake_npm(folder):
    folder.mkdir()
    for name in ("npm", "npm.cmd"):
        path = folder / name
        path.write_text("", encoding="utf-8")
        path.chmod(0o755)
    return folder


def test_npm_comes_from_path_and_never_from_the_current_folder(tmp_path, monkeypatch):
    planted = fake_npm(tmp_path / "planted")
    real = fake_npm(tmp_path / "real")
    monkeypatch.chdir(planted)
    monkeypatch.delenv("NoDefaultCurrentDirectoryInExePath", raising=False)
    monkeypatch.setenv("PATH", os.pathsep.join([".", str(real)]))

    assert os.path.dirname(cli.find_npm()) == str(real)

    monkeypatch.setenv("PATH", ".")
    assert cli.find_npm() is None


def test_first_build_installs_from_the_lock_file_without_scripts(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "WEB_DIR", tmp_path)
    monkeypatch.setattr(cli, "find_npm", lambda: "npm")
    monkeypatch.setattr(
        cli.subprocess,
        "run",
        lambda argv, cwd: calls.append(argv) or SimpleNamespace(returncode=0),
    )

    cli.ensure_ui_built()

    assert calls == [["npm", "ci", "--ignore-scripts"], ["npm", "run", "build"]]
