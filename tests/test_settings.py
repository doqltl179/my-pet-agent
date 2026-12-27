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


def test_names_can_be_chosen():
    assert settings.names() == {"ko": "모모", "ja": "モモ"}
    settings.choose_name("ko", "구름이")
    assert settings.names() == {"ko": "구름이", "ja": "モモ"}
    settings.choose_name("ja", "さくら")
    assert settings.names() == {"ko": "구름이", "ja": "さくら"}
    assert settings.chosen_voice().name == "fluffy"


@pytest.mark.parametrize(("written", "kept"), [("ココちゃん", "ココ"), ("花ちゃん", "花ちゃん")])
def test_chan_is_not_a_part_of_the_name(written, kept):
    settings.choose_name("ja", written)
    assert settings.names()["ja"] == kept


@pytest.mark.parametrize(
    ("key", "name"),
    [
        ("ko", "초"),
        ("ko", ""),
        ("ko", "momo"),
        ("ko", "초 코"),
        ("ko", "ㅋㅋ"),
        ("ko", "가" * 7),
        ("ko", "초코\n"),
    ]
    + [("ja", "モ"), ("ja", "초코"), ("ja", "モ" * 9), ("ja", "ーー"), ("ja", "・・")],
)
def test_names_that_could_not_be_heard_are_refused(key, name):
    with pytest.raises(ValueError, match="글자로 적어 주세요"):
        settings.choose_name(key, name)
    assert settings.names() == settings.NAMES


def test_unusable_stored_names_mean_the_default(home):
    home.mkdir()
    (home / "settings.json").write_text('{"name_ko": ".*", "name_ja": 3}', encoding="utf-8")
    assert settings.names() == settings.NAMES


def test_nothing_is_recorded_by_default():
    assert not settings.is_on("record")
    settings.turn("record", True)
    assert settings.is_on("record")


@pytest.mark.parametrize("stored", ["0", "13", "-1", "true", '"2"', "2.5"])
def test_unusable_hours_mean_the_default(home, stored):
    home.mkdir()
    (home / "settings.json").write_text(f'{{"hours_game": {stored}, "record": "no"}}', encoding="utf-8")
    assert settings.hours("game") == settings.HOURS["game"]
    assert not settings.is_on("record")
    settings.choose_hours("game", 5)
    assert settings.hours("game") == 5
