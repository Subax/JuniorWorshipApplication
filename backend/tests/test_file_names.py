"""맥은 파일 이름의 대소문자를 구분하지 않는다. 대소문자만 다른 이름이 있으면 리눅스에서는 통과하고 맥에서는 화면 빌드가 실패한다."""

from collections import Counter

from app.config import BACKEND


def test_no_two_names_differ_only_by_case() -> None:
    root = BACKEND.parent / "frontend" / "src"
    # 불러올 때 확장자를 쓰지 않으므로 확장자를 뺀 이름으로 비교한다.
    names = {str(path.relative_to(root).with_suffix("")) for path in root.rglob("*") if path.is_file()}
    assert len(names) > 50
    assert [name for name, count in Counter(name.lower() for name in names).items() if count > 1] == []
