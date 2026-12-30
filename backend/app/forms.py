"""저장 전에 형식을 확인하는 양식의 공통 부분과, 교사에게 문구를 그대로 보여 주는 거절."""

from datetime import date
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, ValidationError


def _mobile(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    if not value.strip():
        return None
    digits = "".join(letter for letter in value if letter.isdigit())
    if len(digits) not in (10, 11) or not digits.startswith("01"):
        raise ValueError("휴대폰 번호를 다시 확인해 주세요.")
    return digits


Mobile = Annotated[str | None, BeforeValidator(_mobile)]
"""숫자만 남긴 휴대폰 번호. 빈칸은 미입력이다."""
Day = Annotated[date | None, BeforeValidator(lambda value: value or None)]
"""빈칸이면 미입력인 날짜."""


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Refused(Exception):
    """업무 규칙에 맞지 않는 요청. 문구를 교사에게 그대로 보여 준다."""


class BadValue(Exception):
    """양식에 맞지 않는 값. 문구를 교사에게 그대로 보여 준다."""


def reason(error: ValidationError) -> str:
    first = error.errors()[0]
    if first["type"] == "value_error":
        return str(first["ctx"]["error"])
    if first["type"] == "string_too_long":
        return f"{first['ctx']['max_length']}자까지 입력할 수 있습니다."
    return "입력한 내용을 다시 확인해 주세요."
