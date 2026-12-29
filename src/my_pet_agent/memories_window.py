"""What the pet knows about the user, where the user can see it and make the pet forget it."""

from my_pet_agent.kept import describe_day
from my_pet_agent.kept_window import KeptWindow
from my_pet_agent.memories import Memory, Update, describe


class MemoriesWindow(KeptWindow):
    TITLE = "기억 목록"
    REMOVE = "고른 기억 지우기"
    COLUMNS = ("무엇", "들은 날")
    NOTHING = "기억하는 것이 없습니다."
    LOST = "기억을 읽지 못했습니다. 읽지 못한 파일은 .my-pet-agent 폴더에 그대로 두었습니다."
    HOW = (
        "펫을 오른쪽 클릭해 '기억'에서 '기억하기'를 켜 두면, 이야기하다 들은 취향과 근황을 펫이 기억합니다. "
        "고치거나 지우는 것은 말로도 됩니다.\n"
        "“나 요즘 수채화 배워”, “나 커피 끊었어”, “수채화 배운다는 건 잊어 줘”\n"
        "고른 기억은 Delete 키로도 지울 수 있고, Ctrl+A를 누르면 모두 고릅니다."
    )

    def _texts(self, memory: Memory) -> tuple[str, ...]:
        return describe(memory), describe_day(memory.heard)

    def _forget(self, chosen: set[int]) -> list[Memory]:
        return self._kept.apply(Update(remove=chosen))[1]
