"""사진 동기화 프로세스: python -m app.worker"""

import logging
import time
from datetime import datetime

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
    while True:
        try:
            sync.run_once(datetime.now(KST).date())
        except Exception:
            log.exception("동기화 중 예상하지 못한 오류")
        time.sleep(church.sync_minutes * 60)


if __name__ == "__main__":
    main()
