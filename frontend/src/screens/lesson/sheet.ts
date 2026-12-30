export interface SheetRow {
  id: number;
  held_on: string;
  title: string;
  passage: string;
  confirmed: boolean;
}
export interface Question {
  text: string;
  /** AI가 처음 쓴 문장. 직접 쓴 질문은 null. text와 다르면 선생님이 고친 질문이다. */
  draft: string | null;
}
export interface Grade {
  grade: number;
  questions: Question[];
}
export interface Sheet {
  id: number;
  held_on: string;
  title: string;
  passage: string;
  /** 설교 원고. */
  text: string;
  grades: Grade[];
  revision: number;
  confirmed: { by: string; at: string } | null;
  can_edit: boolean;
  /** 저장은 했지만 아이 이름일 수 있는 낱말이 있을 때의 안내. */
  warning: string | null;
}
export interface Paper {
  church: string;
  ministry: string;
  held_on: string;
  title: string;
  passage: string;
  pages: { heading: string; questions: string[] }[];
}
export const LESSON = "#/lesson";
