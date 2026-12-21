import pytest
from tempest_themes import ThemeStore, __version__

from tempestdl.core.settings import validate
from tempestdl.system.themes import Themes, prepare_page_files


@pytest.fixture
def themes(shared_themes):
    themes = Themes()
    yield themes
    themes.close()


def test_uses_the_isolated_shared_folder(themes, shared_themes):
    assert themes.store.root == shared_themes
    assert (shared_themes / "theme-config.json").is_file()


def test_follows_the_global_theme_until_dl_gets_its_own(themes, shared_themes):
    assert themes.current()["theme"]["id"] == "default"
    ThemeStore("tempesthome", shared_themes).set_global("retrowave")  # TempestHome or any other app
    assert themes.current()["theme"]["id"] == "retrowave"
    assert themes.choose("skyrim")["own"] == "skyrim"
    assert themes.current()["theme"]["id"] == "skyrim"
    assert themes.choose(None)["own"] is None
    assert themes.current()["theme"]["id"] == "retrowave"


def test_background_art_comes_with_the_theme(themes, shared_themes):
    ThemeStore("tempesthome", shared_themes).set_global("retrowave")
    art = themes.current()["motif"]
    assert art.startswith("<svg") and "tm-" in art
    assert validate("theme_art", False) is False
    with pytest.raises(ValueError):
        validate("theme_art", "yes")


def test_only_installed_themes_can_be_chosen(themes):
    with pytest.raises(ValueError):
        themes.choose("../../evil")
    ids = [one["id"] for one in themes.overview()["themes"]]
    assert ids[0] == "default" and len(ids) == 12


def test_works_when_the_shared_folder_is_broken(shared_themes):
    (shared_themes / "theme-config.json").write_text("{ not json", encoding="utf-8")
    themes = Themes()
    assert themes.current()["theme"]["id"] == "default"


def test_look_setting():
    assert validate("look", "Classic") == "Classic"
    assert validate("look", "Tempest theme") == "Tempest theme"
    with pytest.raises(ValueError):
        validate("look", "Neon")


def test_page_files_are_copied_once_per_version(tmp_path):
    prepare_page_files(tmp_path)
    assert (tmp_path / "tt" / "web" / "tempest-theme.js").is_file()
    assert (tmp_path / "tt" / "web" / "fonts.css").is_file()
    assert any((tmp_path / "tt" / "fonts").rglob("*.ttf"))
    assert (tmp_path / "tt" / "motifs" / "animations.css").is_file()
    assert (tmp_path / "tt" / "version.txt").read_text(encoding="utf-8") == __version__
    marker = tmp_path / "tt" / "web" / "marker"
    marker.write_text("x", encoding="utf-8")
    prepare_page_files(tmp_path)  # same version: nothing is copied again
    assert marker.is_file()


def test_a_missing_part_is_copied_again(tmp_path):
    prepare_page_files(tmp_path)
    import shutil
    shutil.rmtree(tmp_path / "tt" / "motifs")  # a copy made before the art animations were part of it
    prepare_page_files(tmp_path)
    assert (tmp_path / "tt" / "motifs" / "animations.css").is_file()
