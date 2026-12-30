import type { IconName } from "../../icons";
import { plainDate } from "../../ui";

export type Value = string | string[] | null;
type SectionKey = "basic" | "safety" | "faith";

interface ChildRecord {
  id: string;
  type: RecordType;
  date: string;
  text: string;
  next: string | null;
  author_name: string;
}
type Fields = Record<SectionKey, Record<string, Value>>;
export type ChildForm = Fields & { schema: string; records: ChildRecord[] };

export interface ChildPage {
  child: {
    id: number;
    name: string;
    grade: number;
    class_id: number | null;
    class_name: string | null;
    newcomer: boolean;
    teachers: string[];
  };
  document: ChildForm;
  revision: number;
  filled: number;
  fields: number;
  auto: { sundays: { held_on: string; state: "on_time" | "late" | null }[]; balance: number };
}

export interface Cell {
  section: SectionKey;
  key: string;
  name: string;
  type: "text" | "date" | "tel" | "list";
  /** 해당 없음을 나타내는 값. '미입력'(null)과 다르다. */
  none?: Value;
}

/** 양식의 순서. 서버의 child/1 양식과 이름을 맞춘다. */
export const FORM: { section: SectionKey; name: string; icon: IconName; cells: Cell[] }[] = [
  {
    section: "basic",
    name: "기본 정보",
    icon: "user-round",
    cells: [
      { section: "basic", key: "birthday", name: "생일", type: "date" },
      { section: "basic", key: "guardian", name: "보호자", type: "text" },
      { section: "basic", key: "phone", name: "연락처", type: "tel" },
      { section: "basic", key: "siblings", name: "형제자매", type: "text" },
      { section: "basic", key: "likes", name: "좋아하는 것", type: "text" },
    ],
  },
  {
    section: "safety",
    name: "안전 정보",
    icon: "shield-alert",
    cells: [
      { section: "safety", key: "allergies", name: "알레르기", type: "list", none: [] },
      { section: "safety", key: "health_note", name: "건강 주의", type: "text", none: "없음" },
      { section: "safety", key: "going_home", name: "귀가 방법", type: "text" },
    ],
  },
  {
    section: "faith",
    name: "신앙 생활",
    icon: "book-open",
    cells: [
      { section: "faith", key: "first_visit", name: "첫 방문", type: "date" },
      { section: "faith", key: "baptism", name: "세례", type: "text" },
      { section: "faith", key: "memorized", name: "암송", type: "text" },
      { section: "faith", key: "favorite_song", name: "좋아하는 찬양", type: "text" },
    ],
  },
];
export const CELLS = FORM.flatMap((section) => section.cells);

export const RECORD_TYPES = ["일상", "기도 제목", "상담", "심방"] as const;
export type RecordType = (typeof RECORD_TYPES)[number];
export const RECORD_ICONS: Record<RecordType, IconName> = {
  일상: "pencil",
  "기도 제목": "hand-heart",
  상담: "message-circle",
  심방: "footprints",
};

export const valueOf = (document: Fields, cell: Cell) => document[cell.section][cell.key] ?? null;
export const sameValue = (a: Value, b: Value) => JSON.stringify(a) === JSON.stringify(b);

/** 화면에 적는 글. 미입력은 빈 글자로 돌려준다. */
export function textOf(cell: Cell, value: Value): string {
  if (value === null) return "";
  if (Array.isArray(value)) return value.length === 0 ? "없음" : value.join(", ");
  return cell.type === "date" ? plainDate(value) : value;
}

/** 고치는 칸에 처음 넣을 글. */
export const draftOf = (cell: Cell, value: Value) => (cell.type === "date" ? ((value as string | null) ?? "") : textOf(cell, value));

/** 적은 글을 저장할 값으로 바꾼다. 알레르기에 "없음"이라고 적으면 빈 목록이 된다. */
export function valueFrom(cell: Cell, draft: string): Value {
  const text = draft.trim();
  if (text === "") return null;
  if (cell.type !== "list") return text;
  if (text === "없음") return [];
  return text.split(",").map((item) => item.trim()).filter(Boolean);
}

export const maskPhone = (phone: string) => phone.replace(/^(\d+)-(\d+)-/, "$1-****-");

/** after 뒤에서 처음 만나는 빈칸. 끝까지 없으면 처음부터 다시 찾는다. */
export function nextEmpty(document: Fields, after?: Cell): Cell | undefined {
  const start = after ? CELLS.indexOf(after) + 1 : 0;
  return [...CELLS.slice(start), ...CELLS.slice(0, start)].find((cell) => cell !== after && valueOf(document, cell) === null);
}
