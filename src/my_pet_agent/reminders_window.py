"""The list of reminders, where the user can see and remove them."""

from my_pet_agent.kept_window import KeptWindow
from my_pet_agent.reminders import Plan, Reminder, describe_repeat, describe_time


class RemindersWindow(KeptWindow):
    TITLE = "알림 목록"
    REMOVE = "고른 알림 지우기"
    COLUMNS = ("언제", "무엇", "반복")
    WHAT = 1
    NOTHING = "맞춰 둔 알림이 없습니다."
    LOST = "맞춰 둔 알림을 읽지 못했습니다. 읽지 못한 파일은 .my-pet-agent 폴더에 그대로 두었습니다."
    HOW = (
        "알림은 펫에게 말해서 맞추고 바꿉니다. 이렇게 말해 보세요.\n"
        "“내일 아침 8시에 약 먹으라고 알려 줘”, “평일마다 저녁 7시에 운동하라고 알려 줘”, "
        "“약 알림 9시로 바꿔 줘”\n"
        "고른 알림은 Delete 키로도 지울 수 있습니다."
    )

    def _texts(self, reminder: Reminder) -> tuple[str, ...]:
        return describe_time(reminder.at), reminder.about, describe_repeat(reminder.repeat) or "한 번"

    def _forget(self, chosen: set[int]) -> list[Reminder]:
        return self._kept.apply(Plan(remove=chosen))[1]
