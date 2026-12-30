"""새 친구 4주 교재. 내용은 교회 설정 옆의 textbook.toml에 있고, 서버가 시작될 때 형식을 확인한다."""

import tomllib
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Part(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Line(Part):
    who: Literal["teacher", "friend", "all"]
    text: str


class Item(Part):
    emoji: str
    text: str


class Card(Item):
    back: str


class Choice(Part):
    text: str
    why: str
    """오답이면 틀린 이유, 정답이면 덧붙이는 설명."""
    correct: bool = False


class Pick(Part):
    label: str
    options: list[Item]


class BasePage(Part):
    tip: str = ""
    """교사가 펼쳐 보는 진행 도움말."""


class Read(BasePage):
    kind: Literal["read"]
    emoji: str
    title: str
    lines: list[Line]


class Talk(BasePage):
    kind: Literal["talk"]
    title: str
    ideas: list[Item]


class Flip(BasePage):
    kind: Literal["flip"]
    title: str
    cards: list[Card]


class Quiz(BasePage):
    kind: Literal["quiz"]
    question: str
    choices: Annotated[list[Choice], Field(min_length=4, max_length=4)]

    @model_validator(mode="after")
    def one_answer(self) -> "Quiz":
        if sum(choice.correct for choice in self.choices) != 1:
            raise ValueError(f"정답은 한 개여야 합니다: {self.question}")
        return self


class Mission(BasePage):
    kind: Literal["mission"]
    title: str
    spots: list[Item]


class Profile(BasePage):
    kind: Literal["profile"]
    title: str
    picks: list[Pick]


class Video(BasePage):
    kind: Literal["video"]
    title: str
    file: str
    """frontend/public/videos 안의 파일 이름."""


class Finish(BasePage):
    kind: Literal["finish"]
    title: str


Page = Annotated[Read | Talk | Flip | Quiz | Mission | Profile | Video | Finish, Field(discriminator="kind")]


class Week(Part):
    title: str
    guide: str
    """교사 화면에 표시하는 그 주의 할 일."""
    message: str
    """그 주에 꼭 전할 말."""
    pages: Annotated[list[Page], Field(min_length=1)]


class Textbook(Part):
    weeks: Annotated[list[Week], Field(min_length=1, max_length=12)]


def read_textbook(path: Path) -> Textbook:
    return Textbook.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))


def fill_names(book: Textbook, church: str, ministry: str) -> Textbook:
    """{교회}와 {부서}를 이름으로 바꾼다."""

    def fill(value: Any) -> Any:
        if isinstance(value, str):
            return value.replace("{교회}", church).replace("{부서}", ministry)
        if isinstance(value, list):
            return [fill(item) for item in value]
        return {name: fill(item) for name, item in value.items()} if isinstance(value, dict) else value

    return Textbook.model_validate(fill(book.model_dump()))
