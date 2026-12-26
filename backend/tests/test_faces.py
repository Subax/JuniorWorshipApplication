import numpy as np

from app.config import FaceThresholds
from app.faces import EmbeddingCipher, Face, align, join_scales, match_faces, unit
from cryptography.fernet import Fernet

LIMITS = FaceThresholds(auto=0.5, ask=0.36, margin=0.06, template_days=365)
BOX = (0.0, 0.0, 0.1, 0.1)


def face(*parts: float) -> Face:
    return Face(BOX, unit(np.array(parts)))


def known(*parts: float) -> list:
    return [unit(np.array(parts))]


def test_clear_match_is_automatic() -> None:
    result = match_faces([face(1, 0.1, 0)], {1: known(1, 0, 0), 2: known(0, 1, 0)}, LIMITS)
    assert [m.student_id for m in result.auto] == [1]
    assert (result.ask, result.unknown) == ([], [])


def test_lookalike_siblings_need_a_teacher() -> None:
    result = match_faces([face(1, 0.95, 0)], {1: known(1, 0, 0), 2: known(0, 1, 0)}, LIMITS)
    assert result.auto == []
    assert [m.student_id for m in result.ask] == [1]


def test_weak_match_needs_a_teacher_and_stranger_is_unknown() -> None:
    weak = face(0.45, 0, 0.9)
    stranger = face(0, 0, 1)
    result = match_faces([weak, stranger], {1: known(1, 0, 0)}, LIMITS)
    assert [m.student_id for m in result.ask] == [1]
    assert (result.auto, len(result.unknown)) == ([], 1)


def test_one_student_appears_once_per_photo() -> None:
    result = match_faces([face(1, 0.3, 0), face(1, 0, 0)], {1: known(1, 0, 0)}, LIMITS)
    assert len(result.auto) == 1
    assert result.auto[0].score > 0.99
    assert len(result.unknown) == 1


def test_empty_roster() -> None:
    assert match_faces([face(1, 0, 0)], {}, LIMITS).unknown == [BOX]


def test_embeddings_are_encrypted_at_rest() -> None:
    cipher = EmbeddingCipher(Fernet.generate_key().decode())
    original = unit(np.array([0.2, 0.4, 0.6]))
    sealed = cipher.seal(original)
    assert original.tobytes() not in sealed
    np.testing.assert_array_equal(cipher.open(sealed), original)


def test_alignment_puts_the_eyes_where_the_model_expects_them() -> None:
    """기울고 큰 얼굴도 두 눈이 정해진 자리에 온다."""
    turn = 3 * np.exp(0.4j)
    template = [38.2946 + 51.6963j, 73.5318 + 51.5014j, 56.0252 + 71.7366j, 41.5493 + 92.3655j, 70.7299 + 92.2041j]
    points = np.array([[(p * turn + 300).real, (p * turn + 300).imag] for p in template])
    photo = np.zeros((700, 900, 3), dtype=np.uint8)
    for x, y in points[:2]:
        photo[int(y) - 9 : int(y) + 10, int(x) - 9 : int(x) + 10] = 255
    crop = align(photo, points)
    assert crop.shape == (112, 112, 3)
    assert crop[52, 38].min() > 200 and crop[52, 74].min() > 200
    assert crop[52, 56].max() == 0


def test_big_faces_come_from_the_small_picture_and_small_faces_from_the_original() -> None:
    def row(x: float, y: float, size: float) -> np.ndarray:
        return np.array([x, y, size, size, *[0.0] * 10])

    big, part_of_big, in_the_back = row(500, 500, 800), row(700, 800, 300), row(1700, 100, 40)
    nobody = np.empty((0, 14))
    joined = join_scales(np.array([big]), np.array([part_of_big, in_the_back]))
    assert joined[:, 0].tolist() == [500, 1700]
    assert join_scales(nobody, np.array([in_the_back])).shape == (1, 14)
    assert join_scales(nobody, nobody).shape == (0, 14)
