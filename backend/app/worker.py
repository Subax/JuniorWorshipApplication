"""사진 동기화, 알림 발송, 매일 백업 프로세스: python -m app.worker"""

import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime

from app import backup, duties
from app.alerts import open_sender, send_due
from app.config import settings_from_env
from app.db import migrate, open_pool
from app.faces import EmbeddingCipher, open_engine
from app.images import PhotoStore
from app.sources import KST, open_source
from app.sync import PhotoSync

log = logging.getLogger(__name__)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = settings_from_env()
    church = settings.church
    pool = open_pool(settings.database_url)
    with pool.connection() as conn:
        migrate(conn)
    sync = PhotoSync(
        pool,
        open_source(settings),
        open_engine(settings),
        PhotoStore(settings.data_dir, church.view_px, church.thumb_px),
        EmbeddingCipher(settings.face_key),
        church,
    )
    sender = open_sender(settings)

    def remind() -> None:
        now = datetime.now(KST)
        with pool.connection() as conn:
            duties.fill(conn, now.date())
            duties.schedule_reminders(conn, now, church.alerts.hour)
        if sender is not None:
            send_due(pool, sender, now)

    def back_up() -> None:
        now = datetime.now(KST)
        with pool.connection() as conn:
            due = backup.is_due(conn, now)
        if due:
            log.info("백업 완료: %s", backup.run_and_record(settings, pool, now))

    if settings.backup_dir is None:
        log.warning("BACKUP_DIR이 없어 백업을 실행하지 않습니다.")
    else:
        threading.Thread(target=_repeat, args=(back_up, 1800), daemon=True).start()
    # 사진이 많아 동기화가 길어져도 알림은 제시간에 나가도록 따로 실행한다.
    threading.Thread(target=_repeat, args=(remind, 60), daemon=True).start()
    _repeat(lambda: sync.run_once(datetime.now(KST).date()), church.sync_minutes * 60)


def _repeat(work: Callable[[], None], seconds: int) -> None:
    while True:
        try:
            work()
        except Exception:
            log.exception("예상하지 못한 오류. 다음 주기에 다시 시도합니다.")
        time.sleep(seconds)


if __name__ == "__main__":
    main()
