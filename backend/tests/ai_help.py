"""시험용 가짜 AI. 받은 요청을 모두 기록하고, 시험이 정한 답을 돌려준다."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from fastapi.testclient import TestClient

from app.ai import Checked, ModelError, Reply

Given = list[dict[str, Any]]
"""AI가 받은 자료: 번호, 종류, 글."""


@dataclass
class FakeModel:
    answer: Callable[[Given], Any] = lambda given: {}
    name: str = "fake"
    requests: list[Checked] = field(default_factory=list)
    fails: ModelError | None = None
    tokens: tuple[int, int] = (1000, 500)

    def generate(self, request: Checked) -> Reply:
        self.requests.append(request)
        if self.fails:
            raise self.fails
        found = self.answer(json.loads(request.content)["자료"])
        return Reply(found if isinstance(found, str) else json.dumps(found, ensure_ascii=False), *self.tokens)

    @property
    def sent(self) -> str:
        """보낸 자료. 시키는 말은 코드에 고정되어 있으므로 넣지 않는다."""
        return "\n".join(request.content for request in self.requests)


def turn_on(admin: TestClient, *modules: str, limit: float = 5) -> None:
    saved = admin.put("/api/settings/ai", json={"provider": "gemini", "model": "gemini-3.8-flash", "monthly_limit": limit})
    assert saved.status_code == 200, saved.text
    assert admin.put("/api/settings/modules", json={"on": list(modules)}).status_code == 200


def ok(response: Any) -> Any:
    assert response.is_success, response.text
    return response.json()
