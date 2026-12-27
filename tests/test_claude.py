from my_pet_agent.brain import speakable
from my_pet_agent.claude_code import subscription_only


def test_api_keys_and_cloud_accounts_are_dropped():
    given = {"ANTHROPIC_API_KEY": "x", "Anthropic_Base_Url": "x", "CLAUDE_CODE_USE_BEDROCK": "1", "PATH": "p"}
    assert subscription_only(given) == {"PATH": "p"}


def test_only_words_are_spoken():
    assert speakable("*반짝* 안녕! 😊 오늘은 **뭐** 할까?\n- 산책 어때?") == "안녕! 오늘은 할까? - 산책 어때?"
    assert speakable("그래~ 좋아…") == "그래~ 좋아…"
