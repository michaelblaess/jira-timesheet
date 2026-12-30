"""Der Umzug aus dem alten Datenordner darf nichts verlieren und nichts ueberschreiben."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from ticketprofiler_tui.models.data_migration import NEW_NAME, OLD_NAME, adopt_old_data
from ticketprofiler_tui.models.settings import Settings


@pytest.fixture
def home(tmp_path: Path) -> Path:
    old = tmp_path / OLD_NAME
    (old / "cache").mkdir(parents=True)
    (old / "settings.json").write_text("{}", encoding="utf-8")
    (old / "cache" / "2025-01_x.json").write_text("[]", encoding="utf-8")
    return tmp_path


def test_new_folder_matches_the_settings() -> None:
    assert Settings.__dataclass_fields__["SETTINGS_DIR"].default.name == NEW_NAME


def test_copies_everything_and_keeps_the_old_folder(home: Path) -> None:
    assert adopt_old_data(home) is True
    assert (home / NEW_NAME / "cache" / "2025-01_x.json").is_file()
    assert (home / OLD_NAME / "settings.json").is_file()


def test_never_overwrites_new_data(home: Path) -> None:
    (home / NEW_NAME).mkdir()
    assert adopt_old_data(home) is False
    assert list((home / NEW_NAME).iterdir()) == []


def test_nothing_to_adopt(tmp_path: Path) -> None:
    assert adopt_old_data(tmp_path) is False
    assert not (tmp_path / NEW_NAME).exists()


def test_an_interrupted_copy_is_repeated(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(source: Path, target: Path) -> None:
        target.mkdir()
        raise OSError("Datentraeger voll")

    with monkeypatch.context() as patch:
        patch.setattr(shutil, "copytree", broken)
        assert adopt_old_data(home) is False
    assert not (home / NEW_NAME).exists()
    assert adopt_old_data(home) is True
