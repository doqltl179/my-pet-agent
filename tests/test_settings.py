import pytest

from my_pet_agent import settings


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "HOME", tmp_path / "home")
    return tmp_path / "home"


@pytest.fixture
def draft(tmp_path):
    path = tmp_path / "draft.wav"
    path.write_bytes(b"sound")
    return path


def test_fluffy_is_the_default():
    assert settings.chosen_voice().name == "fluffy"
    assert settings.chosen_voice().wav.exists()


def test_a_made_voice_can_be_chosen(draft):
    settings.save_voice("아기 곰", draft, "굵은 목소리")
    settings.choose_voice("아기 곰")
    voice = settings.chosen_voice()
    assert (voice.name, voice.text) == ("아기 곰", settings.SAMPLE_LINE)
    assert voice.wav.read_bytes() == b"sound"


@pytest.mark.parametrize("content", ["", "[]", "{}", '{"voice": "지워진 목소리"}', '{"voice": []}'])
def test_unusable_settings_mean_the_default(home, content):
    home.mkdir()
    (home / "settings.json").write_text(content, encoding="utf-8")
    assert settings.chosen_voice().name == "fluffy"
    assert settings.language() == "auto"
    settings.choose_language("ja")
    assert settings.language() == "ja"


def test_choices_do_not_overwrite_each_other(draft):
    settings.save_voice("아기 곰", draft, "")
    settings.choose_voice("아기 곰")
    settings.choose_language("ko")
    assert (settings.chosen_voice().name, settings.language()) == ("아기 곰", "ko")
    settings.choose_voice("fluffy")
    assert (settings.chosen_voice().name, settings.language()) == ("fluffy", "ko")


@pytest.mark.parametrize("name", ["", "fluffy", "../밖", "a/b", "a\\b", "C:", ".숨김", "가" * 31])
def test_unusable_names_are_refused(draft, home, name):
    with pytest.raises(ValueError):
        settings.save_voice(name, draft, "")
    assert not (home / "voices").exists()
