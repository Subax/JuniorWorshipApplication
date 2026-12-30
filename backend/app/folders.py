"""활동 폴더 이름 규칙.

주일은 날짜 6자리(261220), 특별활동은 날짜와 이름(261223_달란트시장).
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta

SUNDAY = 6
_FOLDER = re.compile(r"(\d{6})(?:\s*_\s*(.+))?")
FORBIDDEN = re.compile(r'[/\\:*?"<>|\x00-\x1f]')
MAX_NAME = 40


class FolderNameError(ValueError):
    """교사에게 그대로 보여 줄 수 있는 폴더 이름 오류."""


@dataclass(frozen=True)
class Activity:
    held_on: date
    name: str | None

    def __post_init__(self) -> None:
        if self.name is None:
            if self.held_on.weekday() != SUNDAY:
                raise FolderNameError("주일이 아닌 날짜에는 활동 이름을 함께 적어 주세요. 예: 261223_달란트시장")
        elif not self.name.strip() or self.name != self.name.strip():
            raise FolderNameError("활동 이름을 입력해 주세요.")
        elif len(self.name) > MAX_NAME or FORBIDDEN.search(self.name):
            raise FolderNameError("활동 이름은 40자 이내이며 / \\ : * ? \" < > | 문자는 사용할 수 없습니다.")

    @property
    def folder_name(self) -> str:
        stamp = self.held_on.strftime("%y%m%d")
        return stamp if self.name is None else f"{stamp}_{self.name}"


def parse_folder(folder_name: str) -> Activity:
    # 맥에서 만든 폴더 이름은 한글 자모가 분리(NFD)된 상태로 올라올 수 있다.
    match = _FOLDER.fullmatch(unicodedata.normalize("NFC", folder_name).strip())
    if match is None:
        raise FolderNameError("폴더 이름은 날짜 6자리로 시작해야 합니다. 예: 261220 또는 261223_달란트시장")
    stamp, name = match.groups()
    try:
        held_on = date(2000 + int(stamp[:2]), int(stamp[2:4]), int(stamp[4:]))
    except ValueError:
        raise FolderNameError(f"{stamp}은 달력에 없는 날짜입니다.") from None
    return Activity(held_on, name.strip() if name else None)


def upcoming_sunday(today: date) -> date:
    return today + timedelta(days=(SUNDAY - today.weekday()) % 7)
