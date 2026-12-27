import pytest

from my_pet_agent.call import is_call, is_only_name


@pytest.mark.parametrize(
    "text",
    [
        "모모야",
        "모모야, 오늘 며칠이야?",
        "야 모모야 뭐 해",
        "모모 안녕.",
        "오늘 뭐 할까 모모야?",
        "잘 자 모모",
    ],
)
def test_calls(text):
    assert is_call(text, "모모")


@pytest.mark.parametrize("text", ["뭐 뭐야 그게?", "어제 산 모모 인형 어디 뒀지?", "오늘 뭐 먹을까?", ""])
def test_not_calls(text):
    assert not is_call(text, "모모")


def test_only_name():
    assert is_only_name("모모야!", "모모")
    assert is_only_name("모모야, 모모야.", "모모")
    assert not is_only_name("모모야 안녕", "모모")
