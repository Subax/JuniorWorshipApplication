import numpy as np

from app.config import FaceThresholds
from app.faces import EmbeddingCipher, Face, match_faces, unit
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
