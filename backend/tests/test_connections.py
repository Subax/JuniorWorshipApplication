"""외부 서비스의 연결 키: 암호화해 저장하고, 끝 네 자리만 보여 주고, 다시 시작하지 않아도 적용된다."""

import json
from dataclasses import replace

import httpx
import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app import connections
from app.links import LinkFailed, LiveLinks
from app.sources import GoogleDrive
from conftest import FakeLinks, World

SECRET = "virtual-kakao-secret-9876"


@pytest.fixture(scope="module")
def google_key() -> str:
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    return json.dumps({
        "type": "service_account", "private_key": private.decode(), "private_key_id": "virtual-key-id-abcd",
        "client_email": "robot@virtual.test", "token_uri": "https://virtual.test/token",
    })


def test_keys_come_back_as_four_letters_only(world: World) -> None:
    admin = world.client()
    saved = admin.put("/api/connections/kakao", json={"values": {"kakao_key": "virtual-kakao-key-1234", "kakao_secret": SECRET}})
    assert saved.json()["kakao"] == {
        "ready": True,
        "fields": {
            "kakao_key": {"source": "screen", "tail": "1234", "readable": True},
            "kakao_secret": {"source": "screen", "tail": "9876", "readable": True},
        },
    }
    assert SECRET not in saved.text + admin.get("/api/connections").text + admin.get("/api/settings").text
    with world.pool.connection() as conn:
        rows = conn.execute("select sealed from connection_keys").fetchall()
        assert len(rows) == 2 and all(SECRET.encode() not in row["sealed"] for row in rows)
        # 얼굴 열쇠로는 열 수 없다.
        with pytest.raises(Exception):
            Fernet(world.settings.face_key).decrypt(rows[0]["sealed"])


def test_the_file_is_used_until_a_key_is_saved_on_screen(world: World) -> None:
    world.settings = replace(world.settings, kakao_key="file-kakao-key-0001", kakao_secret="file-secret-0002", app_url="https://app.test")
    admin, links = world.client(), LiveLinks(world.settings)
    with world.pool.connection() as conn:
        first = links.kakao(conn)
        assert first is not None and "file-kakao-key" in first.login_url("s")
        assert links.kakao(conn) is first
    admin.put("/api/connections/kakao", json={"values": {"kakao_key": "screen-kakao-key-0003", "kakao_secret": ""}})
    with world.pool.connection() as conn:
        second = links.kakao(conn)
        assert second is not None and "screen-kakao-key" in second.login_url("s")
    assert admin.delete("/api/connections/kakao").json()["kakao"]["fields"]["kakao_key"]["source"] == "file"


def test_half_of_a_pair_is_not_saved(world: World) -> None:
    admin = world.client()
    assert admin.put("/api/connections/solapi", json={"values": {"solapi_key": "virtual-solapi-key"}}).status_code == 422
    assert admin.put("/api/connections/solapi", json={"values": {"kakao_key": "virtual-kakao-key"}}).status_code == 422
    assert admin.put("/api/connections/solapi", json={"values": {}}).status_code == 422
    assert admin.put("/api/connections/unknown", json={"values": {"a": "b"}}).status_code == 404
    assert admin.get("/api/connections").json()["solapi"]["ready"] is False


def test_google_drive_opens_with_the_key_from_the_screen(world: World, google_key: str) -> None:
    admin, links = world.client(), LiveLinks(world.settings)
    bad = {"google_key_json": '{"type": "service_account"}', "google_folder_id": "virtual-folder-id"}
    assert admin.put("/api/connections/google", json={"values": bad}).status_code == 422
    with world.pool.connection() as conn:
        assert links.photos(conn) is None
    saved = admin.put("/api/connections/google", json={"values": {**bad, "google_key_json": google_key}})
    assert saved.json()["google"]["fields"]["google_key_json"]["tail"] == "abcd"
    with world.pool.connection() as conn:
        assert isinstance(links.photos(conn), GoogleDrive)
        assert links.events(conn) is None


def test_a_changed_encryption_key_asks_for_the_keys_again(world: World) -> None:
    world.client().put("/api/connections/gemini", json={"values": {"gemini_key": "virtual-gemini-key-1234"}})
    world.settings = replace(world.settings, secrets_key=Fernet.generate_key().decode())
    gemini = world.client().get("/api/connections").json()["gemini"]
    assert gemini == {"ready": False, "fields": {"gemini_key": {"source": "screen", "tail": "1234", "readable": False}}}


def test_check_reports_the_reason(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = world.client()
    assert admin.post("/api/connections/solapi/check").json() == {"ok": True, "reason": None}
    def fail(self: FakeLinks, conn: object, service: str) -> None:
        raise LinkFailed("연결 키가 맞지 않습니다.")

    monkeypatch.setattr(FakeLinks, "check", fail)
    assert admin.post("/api/connections/solapi/check").json() == {"ok": False, "reason": "연결 키가 맞지 않습니다."}


@pytest.mark.parametrize(("status", "reason"), [(200, None), (401, "연결 키가 맞지 않습니다"), (500, "오류로 응답")])
def test_live_check_reads_without_changing_anything(world: World, status: int, reason: str | None) -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json={})

    settings = replace(world.settings, gemini_key="virtual-gemini-key", solapi_key="k", solapi_secret="s")
    links = LiveLinks(settings, httpx.Client(transport=httpx.MockTransport(answer)))
    with world.pool.connection() as conn:
        for service in ("gemini", "solapi"):
            if reason is None:
                links.check(conn, service)
            else:
                with pytest.raises(LinkFailed, match=reason):
                    links.check(conn, service)
        with pytest.raises(LinkFailed, match="아직 없습니다"):
            links.check(conn, "google")
        assert connections.ready(settings, "gemini")
    assert {request.method for request in seen} == {"GET"}
