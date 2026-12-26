import pytest

from app.auth import LoginRefused, log_in
from conftest import World
from demo import seed


def test_demo_password_from_environment_replaces_the_known_one(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_PASSWORD", "only-hanbyul-knows")
    with world.pool.connection() as conn:
        seed.add_accounts(conn)
        for login_id in ("demo", "demo2", "demo3", "tablet"):
            assert log_in(conn, login_id, "only-hanbyul-knows")
            with pytest.raises(LoginRefused):
                log_in(conn, login_id, "demo-password")
