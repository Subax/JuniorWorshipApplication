import type { FaceAgain, Student } from "../../api";

/** "3학년 1반". 반 이름에 학년이 이미 있으면 한 번만 쓴다. */
export function classOf({ grade, class_name }: Pick<Student, "grade" | "class_name">): string {
  if (!class_name) return `${grade}학년, 반 미정`;
  return class_name.includes("학년") ? class_name : `${grade}학년 ${class_name}`;
}

/** 얼굴 사용에 동의했지만 등록하지 않았거나 다시 촬영하는 것이 좋은 학생. */
export const needsFace = (student: Student) =>
  !!(student.photo_consent || student.face_consent) && (student.faces === 0 || student.face_again.length > 0);

export const AGAIN_REASONS: Record<FaceAgain, string> = {
  poses: "여러 방향의 얼굴이 모자랍니다.",
  old: "등록한 지 오래되어 보관 기간이 곧 끝납니다.",
  wrong: "사진에서 다른 아이로 잘못 찾은 일이 많습니다.",
};

/** 성을 뺀 이름의 첫 글자. */
export function letterOf(name: string): string {
  const given = name.split(" ").at(-1)!;
  return given.at(given.length > 2 ? 1 : 0)!;
}
