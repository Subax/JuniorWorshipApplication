"""카메라 장면의 품질, 각도, 여러 장면의 합의. 합성 그림으로만 시험한다. 실제 얼굴의 정확도는 교회 카메라에서 확인해야 한다."""

import numpy as np
import pytest

from app.config import FaceThresholds
from app.face_shots import Angle, agree, angle_of, look_at, place_trouble, pose_of, recognise, trouble_with
from app.faces import Embedding, Image, Spot, unit
from demo.faces import DemoEngine
from face_help import ANGLES, scene

LIMITS = FaceThresholds(auto=0.5, ask=0.36, margin=0.06, template_days=365)
ENGINE = DemoEngine()


def pixels(*people: int, **how: object) -> Image:
    return np.asarray(scene(*people, **how), dtype=np.uint8)  # type: ignore[arg-type]


def only(rgb: Image) -> Spot:
    [spot] = ENGINE.spot(rgb)
    return spot


def test_the_five_points_tell_where_the_head_turns() -> None:
    for pose in ANGLES:
        rgb = pixels(0, pose=pose)
        level = None if pose == "front" else 0.5
        assert pose_of(look_at(rgb, only(rgb)).angle, level) == pose


def test_up_and_down_are_measured_from_the_childs_own_front_face() -> None:
    """코가 짧은 아이는 정면에서도 코가 위에 있다."""
    short_nose = Angle(turn=0, nod=0.42, tilt=0)
    assert pose_of(short_nose, level=0.5) == "up"
    assert pose_of(short_nose, level=0.42) is None
    assert pose_of(Angle(0, 0.5, 0), level=0.42) == "down"


def test_a_head_turned_too_far_is_not_used() -> None:
    assert pose_of(Angle(0.6, 0.5, 0), None) == "turned" == pose_of(Angle(0, 0.9, 0), 0.5)
    assert pose_of(Angle(0.12, 0.5, 0), None) is None


def test_leaning_the_head_does_not_look_like_turning() -> None:
    points = np.array([[-30, 0], [30, 0], [12, 20], [-25, 40], [25, 40]], dtype=np.float64)
    lean = np.radians(20)
    turned = points @ np.array([[np.cos(lean), np.sin(lean)], [-np.sin(lean), np.cos(lean)]])
    straight, leaning = angle_of(points), angle_of(turned)
    assert (leaning.turn, leaning.nod) == pytest.approx((straight.turn, straight.nod))
    assert leaning.tilt == pytest.approx(20)


def test_a_flat_picture_never_shows_a_side_face() -> None:
    """종이나 화면을 돌리면 가로로만 좁아진다. 코와 두 눈의 비율은 그대로여서 옆모습으로 세지 않는다."""
    points = np.array([[-30, 0], [30, 0], [0, 20], [-25, 40], [25, 40]], dtype=np.float64)
    for shrink in (0.9, 0.7, 0.5):
        assert angle_of(points * (shrink, 1)).turn == pytest.approx(0)


def test_light_and_blur_are_noticed() -> None:
    rgb = pixels(0)
    spot = only(rgb)
    clear = look_at(rgb, spot)
    assert trouble_with(clear, 0) is None and not clear.covered
    assert trouble_with(look_at((rgb * 0.2).astype(np.uint8), spot), 0) == "dark"
    assert trouble_with(look_at(np.clip(rgb * 1.4, 0, 255).astype(np.uint8), spot), 0) == "bright"
    behind = np.full_like(rgb, 250)
    x, y, w, h = (round(value * 640) for value in spot.box)
    behind[y : y + h, x : x + w] = rgb[y : y + h, x : x + w] * 0.38
    assert trouble_with(look_at(behind, spot), 0) == "backlit"
    assert trouble_with(look_at(pixels(0, blur=5), spot), 0) == "moving"
    # 조금 흐린 것은 그 아이의 또렷한 순간과 견줘서 찾는다.
    soft = look_at(pixels(0, blur=2), spot)
    assert trouble_with(soft, 0) is None and trouble_with(soft, clear.sharp) == "moving"


def test_a_mask_or_dark_glasses_are_noticed() -> None:
    rgb = pixels(0)
    spot = only(rgb)
    eyes, mouth = spot.points[:2].mean(axis=0), spot.points[3:].mean(axis=0)

    def hide(at: np.ndarray, wide: int, tall: int, shade: int) -> bool:
        covered, (x, y) = rgb.copy(), at.astype(int)
        covered[y - tall : y + tall, x - wide : x + wide] = shade
        return look_at(covered, spot).covered

    assert hide(mouth, 90, 40, 235)
    assert hide(eyes - (0, 12), 90, 34, 25)


def test_registration_wants_one_face_of_the_right_size_in_the_middle() -> None:
    def trouble(*people: int, **how: object) -> str | None:
        return place_trouble(ENGINE.spot(pixels(*people, **how)))

    assert trouble(0) is None
    assert trouble() == "nobody"
    assert trouble(0, 1) == "many"
    assert trouble(0, radius=60) == "closer"
    assert trouble(0, radius=250) == "back"
    assert trouble(0, at=(145, 300)) == "center"


def test_someone_passing_far_behind_does_not_stop_the_capture() -> None:
    rgb = pixels(0)

    small = pixels(1, radius=40, at=(60, 60))
    joined = rgb.copy()
    joined[:120, :120] = small[:120, :120]
    assert len(ENGINE.spot(joined)) == 2 and place_trouble(ENGINE.spot(joined)) is None


def known(*parts: float) -> Embedding:
    return unit(np.array(parts))


def test_every_frame_must_point_at_the_same_child() -> None:
    roster = {1: [known(1, 0, 0)], 2: [known(0, 1, 0)]}
    sky, sea = known(1, 0.2, 0), known(0.2, 1, 0)
    assert agree([sky, sky, sky], roster, LIMITS) == 1
    assert agree([sky, sky], roster, LIMITS) is None
    assert agree([sky, sky, sea], roster, LIMITS) is None
    assert agree([sky, sky, sky], {}, LIMITS) is None


def test_one_lucky_frame_is_not_enough() -> None:
    """한 장만 기준을 넘으면 확정하지 않는다."""
    roster = {1: [known(1, 0, 0)]}
    lucky, usual = known(0.6, 0.8, 0), known(0.42, 0.9, 0)
    assert float(lucky @ roster[1][0]) > LIMITS.auto > float(usual @ roster[1][0]) > LIMITS.ask
    assert agree([lucky, usual, usual], roster, LIMITS) is None


def test_siblings_are_not_told_apart_by_a_hair() -> None:
    roster = {1: [known(1, 0, 0)], 2: [known(0.98, 0.2, 0)]}
    assert agree([known(1, 0.05, 0)] * 3, roster, LIMITS) is None


def test_blurred_frames_are_left_out_of_the_count() -> None:
    roster = {1: [known(1, 0, 0, 0, 0, 0, 0, 0)]}
    clear, blurred = pixels(0), pixels(0, blur=5)
    assert recognise(ENGINE, [clear, clear, clear, blurred], roster, LIMITS) == 1
    assert recognise(ENGINE, [clear, clear, blurred, blurred], roster, LIMITS) == "moving"
