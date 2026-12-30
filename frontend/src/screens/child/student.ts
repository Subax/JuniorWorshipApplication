import type { Student } from "../../api";

/** "3학년 1반". 반 이름에 학년이 이미 있으면 한 번만 쓴다. */
export function classOf({ grade, class_name }: Pick<Student, "grade" | "class_name">): string {
  if (!class_name) return `${grade}학년, 반 미정`;
  return class_name.includes("학년") ? class_name : `${grade}학년 ${class_name}`;
}

/** 얼굴 사용에 동의했지만 아직 얼굴을 등록하지 않은 학생. */
export const needsFace = (student: Student) => student.faces === 0 && !!(student.photo_consent || student.face_consent);

/** 성을 뺀 이름의 첫 글자. */
export function letterOf(name: string): string {
  const given = name.split(" ").at(-1)!;
  return given.at(given.length > 2 ? 1 : 0)!;
}
