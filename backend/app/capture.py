"""카메라로 얼굴 등록하기: 정면을 맞춘 뒤 고개를 한 바퀴 돌리는 동안 여덟 방향의 좋은 순간을 모은다.

고개가 어느 쪽을 보는지는 화면(frontend/src/face/tracker.ts)이 재어 장면과 함께 보낸다. 서버는 선명함, 밝기, 같은 아이인지를 확인하고
끝낼 때 저장해도 되는지 판정한다.

영상과 장면은 저장하지 않는다. 촬영하는 동안의 특징값은 서버의 메모리에만 있고, 다 모이면 암호화해서 저장한다.
"""

import secrets
import time
from collections import Counter
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, timedelta
from statistics import median
from threading import BoundedSemaphore, Lock
from typing import Literal, cast, get_args

import numpy as np

from app.config import FaceThresholds
from app.db import Conn, Row
from app.face_shots import TILT, TOO_FAR, TURN, Pose, Trouble, look_at, nearest, place_trouble, trouble_with
from app.faces import Embedding, EmbeddingCipher, FaceEngine, Image, Roster, Spot, unit
from app.forms import Refused

POSES: tuple[Pose, ...] = get_args(Pose)
Side = Literal["front", "up", "up_left", "left", "down_left", "down", "down_right", "right", "up_right"]
"""한 바퀴를 나눈 여덟 방향과 정면. 왼쪽과 오른쪽은 아이 기준."""
AROUND: tuple[Side, ...] = get_args(Side)[1:]
NEED: dict[Side, int] = {"front": 2, **dict.fromkeys(AROUND, 1)}
"""방향마다 모으는 장면의 수."""
ROUND = 5
"""여덟 방향 중 이만큼 모이면 한 바퀴로 본다. 위를 전혀 보지 못하는 아이는 세 칸이 빈다."""
FEW = 4
"""저장한 방향이 이보다 적으면 재촬영을 권한다."""
TURNING = 0.6
"""고개를 돌리는 동안에는 조금 흐려지므로, 정면의 또렷함과 견주는 기준을 이만큼 낮춘다."""
KEEP = 7
SAME = 0.97
"""이보다 비슷한 장면은 하나만 저장한다."""
STRAY, UNSTEADY = 0.2, 0.6
"""다른 장면들과 이만큼 더 다르면 버린다. 남은 장면끼리도 이보다 닮지 않았으면 저장하지 않는다."""
SWITCHED = 3
"""이어서 이 횟수만큼 다른 얼굴이 나오면 아이가 바뀐 것으로 본다."""
LIFE_S = 180
MOST = 10
"""동시에 촬영할 수 있는 선생님의 수."""
GAP_S = 0.1
"""한 촬영에서 이보다 자주 보낸 장면은 계산하지 않는다."""

Say = Trouble | Literal["good", "next", "other", "wait"]
Again = Literal["poses", "old", "wrong"]
"""재촬영을 권하는 까닭: 빠진 방향이 있음, 등록한 지 오래됨, 사진 확인에서 자주 틀림."""
OLD_DAYS = 30
WRONG = 3

WAIT_S = 2
_TURNS = BoundedSemaphore(3)
"""얼굴 계산은 한 번에 하나씩 한다. 기다리는 요청이 쌓여 다른 화면까지 느려지지 않게 한다."""


@dataclass(frozen=True)
class Shot:
    side: Side
    vector: Embedding
    turn: float
    """검출기의 다섯 점으로 서버가 직접 잰 값. 화면이 보낸 방향과 따로 확인한다."""


@dataclass
class Capture:
    student_id: int
    teacher_id: int
    touched: float
    shots: list[Shot] = field(default_factory=list)
    said: Counter[str] = field(default_factory=Counter)
    best_sharp: float = 0
    others: int = 0
    lock: Lock = field(default_factory=Lock)

    def have(self) -> dict[Side, int]:
        counts = Counter(shot.side for shot in self.shots)
        return {side: counts[side] for side in NEED}

    def add(self, engine: FaceEngine, rgb: Image, side: Side, limits: FaceThresholds) -> Say:
        said = self._judge(engine, rgb, side, limits)
        self.said[said] += 1
        return said

    def _judge(self, engine: FaceEngine, rgb: Image, side: Side, limits: FaceThresholds) -> Say:
        spots = engine.spot(rgb)
        if trouble := place_trouble(spots, starting=not self.shots):
            return trouble
        spot, front = nearest(spots), side == "front"
        look = look_at(rgb, spot)
        if trouble := trouble_with(look, self.best_sharp * (1 if front else TURNING)):
            return trouble
        if front and abs(look.angle.tilt) > TILT:
            return "tilt"
        if abs(look.angle.turn) > (TURN if front else TOO_FAR):
            return "turned"
        have = self.have()
        # 정면과 견주어 같은 아이인지 확인하므로 정면을 먼저 모은다.
        if have[side] >= NEED[side] or (not front and have["front"] < NEED["front"]):
            return "next"
        if front and look.covered:
            return "covered"
        vector = engine.read(rgb, spot)
        if self.shots and max(float(vector @ shot.vector) for shot in self.shots) < limits.ask:
            self.others += 1
            if self.others < SWITCHED:
                return "next"
            self.shots, self.others, self.best_sharp = [], 0, 0
            return "other"
        self.others = 0
        self.best_sharp = max(self.best_sharp, look.sharp)
        self.shots.append(Shot(side, vector, look.angle.turn))
        return "good"

    def reasons(self) -> list[str]:
        """가장 자주 막힌 까닭 두 가지까지."""
        told = {name: count for name, count in self.said.items() if name in get_args(Trouble)}
        least = sum(self.said.values()) / 5
        return [name for name, count in sorted(told.items(), key=lambda item: -item[1]) if count >= least][:2]


class Desk:
    """진행 중인 촬영. 서버를 다시 시작하면 사라지고, 선생님은 처음부터 다시 촬영한다."""

    def __init__(self) -> None:
        self._open: dict[str, Capture] = {}
        self._lock = Lock()

    def start(self, student_id: int, teacher_id: int) -> str:
        now = time.monotonic()
        with self._lock:
            # 한 선생님은 한 번에 한 아이만 촬영한다.
            self._open = {
                token: one for token, one in self._open.items() if now - one.touched < LIFE_S and one.teacher_id != teacher_id
            }
            if len(self._open) >= MOST:
                raise Refused("지금 얼굴을 촬영하는 선생님이 많습니다. 잠시 뒤 다시 시작해 주세요.")
            token = secrets.token_urlsafe(16)
            self._open[token] = Capture(student_id, teacher_id, now)
        return token

    def find(self, token: str, student_id: int, teacher_id: int) -> Capture:
        with self._lock:
            one = self._open.get(token)
        if one is None or (one.student_id, one.teacher_id) != (student_id, teacher_id) or time.monotonic() - one.touched >= LIFE_S:
            raise Refused("촬영 시간이 지났습니다. 처음부터 다시 촬영해 주세요.")
        return one

    def close(self, token: str) -> None:
        with self._lock:
            self._open.pop(token, None)


@contextmanager
def turn() -> Iterator[bool]:
    """계산할 차례를 기다린다. 오래 걸리면 False를 주고, 이 장면은 건너뛴다."""
    got = _TURNS.acquire(timeout=WAIT_S)
    try:
        yield got
    finally:
        if got:
            _TURNS.release()


def look(one: Capture, engine: FaceEngine, rgb: Image, side: Side, limits: FaceThresholds) -> Say:
    """앞의 장면을 계산하는 중이거나 너무 자주 보냈으면 이 장면은 건너뛴다."""
    if not one.lock.acquire(blocking=False):
        return "wait"
    try:
        if time.monotonic() - one.touched < GAP_S:
            return "wait"
        with turn() as got:
            said = one.add(engine, rgb, side, limits) if got else "wait"
        one.touched = time.monotonic()
        return said
    finally:
        one.lock.release()


def steady(shots: Sequence[Shot]) -> list[Shot]:
    """다른 장면들과 동떨어진 것을 버린다. 남은 것도 서로 닮지 않았으면 빈 목록."""
    if not shots:
        return []
    middle = unit(np.mean([shot.vector for shot in shots], axis=0))
    likeness = [float(shot.vector @ middle) for shot in shots]
    usual = median(likeness)
    kept = [shot for shot, value in zip(shots, likeness, strict=True) if value >= usual - STRAY]
    return kept if usual >= UNSTEADY and len(kept) * 3 >= len(shots) * 2 else []


def round_done(shots: Sequence[Shot]) -> bool:
    """정면과 한 바퀴가 모였다."""
    return turned(shots) and len({shot.side for shot in shots} - {"front"}) >= ROUND


def turned(shots: Sequence[Shot]) -> bool:
    """모자란 대로 저장할 수 있는 최소한. 고개를 돌려도 코의 위치가 그대로이면 납작한 사진을 비춘 것과 구분할 수 없다."""
    turns = [shot.turn for shot in shots] or [0.0]
    return any(shot.side == "front" for shot in shots) and max(turns) - min(turns) >= TURN


def posed(shots: Sequence[Shot]) -> list[tuple[Pose, Shot]]:
    """저장하는 방향은 다섯 가지이다. 대각선은 위나 아래로 보되, 옆이 비어 있으면 그 자리를 채운다."""
    sides = {shot.side for shot in shots}

    def pose(side: Side) -> Pose:
        if side == "front" or "_" not in side:
            return cast(Pose, side)
        tall, wide = side.split("_")
        return cast(Pose, tall if wide in sides else wide)

    return [(pose(shot.side), shot) for shot in shots]


def missing(shots: Sequence[Shot]) -> list[Pose]:
    have = {pose for pose, _ in posed(shots)}
    return [pose for pose in POSES if pose not in have]


def varied(shots: Sequence[Shot]) -> list[tuple[Pose, Shot]]:
    """방향마다 하나씩 고른 뒤, 이미 고른 것과 가장 다른 장면을 더한다."""
    left = posed(shots)
    chosen: list[tuple[Pose, Shot]] = []
    for pose in POSES:
        if found := next((one for one in left if one[0] == pose), None):
            chosen.append(found)
            left = [one for one in left if one is not found]
    while left and len(chosen) < KEEP:
        close = [max(float(shot.vector @ one.vector) for _, one in chosen) for _, shot in left]
        at = int(np.argmin(close))
        if close[at] > SAME:
            break
        chosen.append(left.pop(at))
    return chosen


def likeness(shots: Sequence[Shot], known: Sequence[Embedding]) -> float:
    return median(max(float(shot.vector @ each) for each in known) for shot in shots)


def lookalikes(shots: Sequence[Shot], others: Roster, limits: FaceThresholds) -> list[int]:
    """등록하면 태블릿과 사진에서 서로 헷갈릴 만큼 닮은 아이. 형제나 쌍둥이이거나, 이미 다른 이름으로 등록한 아이이다."""
    line = limits.auto - limits.margin
    return [who for who, known in others.items() if likeness(shots, known) >= line]


def save(
    conn: Conn, student_id: int, model: str, cipher: EmbeddingCipher, shots: Sequence[tuple[Pose, Shot]], today: date, limits: FaceThresholds
) -> None:
    """지난 등록을 새 얼굴로 바꾼다. 아이는 자라므로 예전 얼굴을 함께 두면 오히려 틀리기 쉽다."""
    conn.execute("delete from face.templates where student_id = %s", (student_id,))
    for pose, shot in shots:
        conn.execute(
            """insert into face.templates (student_id, model, embedding, expires_on, pose, wrong_before)
               values (%s, %s, %s, %s, %s, (select count(*) from photo_people
                 where student_id = %s and status = 'rejected' and score is not null))""",
            (student_id, model, cipher.seal(shot.vector), today + timedelta(days=limits.template_days), pose, student_id),
        )


def again(conn: Conn, model: str, today: date) -> dict[int, list[Again]]:
    """재촬영을 권하는 아이와 그 까닭."""
    rows: list[Row] = conn.execute(
        """select f.student_id, count(distinct f.pose) as poses, min(f.expires_on) as expires_on,
                  p.wrong - min(f.wrong_before) as wrong, p.found
           from face.templates f left join lateral (
             select count(*) filter (where status = 'rejected' and score is not null) as wrong,
                    count(*) filter (where status in ('auto', 'confirmed')) as found
             from photo_people where student_id = f.student_id) p on true
           where f.model = %s group by f.student_id, p.wrong, p.found""",
        (model,),
    ).fetchall()
    found: dict[int, list[Again]] = {}
    for row in rows:
        reasons: list[Again] = []
        if row["poses"] < FEW:
            reasons.append("poses")
        if row["expires_on"] <= today + timedelta(days=OLD_DAYS):
            reasons.append("old")
        # 사진이 많은 아이는 몇 장만 틀려도 정상이므로 비율도 함께 본다.
        if row["wrong"] >= WRONG and row["wrong"] * 5 >= row["found"] + row["wrong"]:
            reasons.append("wrong")
        found[row["student_id"]] = reasons
    return found
