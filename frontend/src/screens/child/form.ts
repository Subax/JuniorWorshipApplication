import type { AttendanceState } from "../../api";
import type { IconName } from "../../icons";
import { plainDate } from "../../ui";

export type Value = string | string[] | null;
type SectionKey = "basic" | "safety" | "faith" | "custom";

interface ChildRecord {
  id: string;
  type: string;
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
  custom_fields: CustomField[];
  auto: { sundays: { held_on: string; state: AttendanceState }[]; balance: number };
  /** 기록을 추가할 때 고르는 종류. 관리자가 설정에서 바꾼다. */
  record_types: string[];
  can_edit: boolean;
}

/** 관리자가 설정에서 추가한 칸. */
export interface CustomField {
  id: number;
  name: string;
  kind: "text" | "date" | "choice";
  choices: string[];
  hidden: boolean;
}

export interface Cell {
  section: SectionKey;
  key: string;
  name: string;
  type: "text" | "date" | "tel" | "list" | "choice";
  /** 정해진 것 중에서 고르는 칸의 보기. */
  choices?: string[];
  /** 해당 없음을 나타내는 값. '미입력'(null)과 다르다. */
  none?: Value;
  /** 적는 방법을 보여 주는 예. */
  example?: string;
}

export interface FormSection {
  section: SectionKey;
  name: string;
  icon: IconName;
  cells: Cell[];
}

/** 양식의 순서. 서버의 child/1 양식과 이름을 맞춘다. */
const FORM: FormSection[] = [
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
      { section: "safety", key: "allergies", name: "알레르기", type: "list", none: [], example: "땅콩, 우유" },
      { section: "safety", key: "health_note", name: "건강 주의", type: "text", none: "없음" },
      { section: "safety", key: "going_home", name: "귀가 방법", type: "text" },
      { section: "safety", key: "emergency_contacts", name: "비상 연락처", type: "list", none: [], example: "할머니 010-0000-0000, 이모 010-0000-0000" },
      { section: "safety", key: "pickup_people", name: "데려갈 수 있는 사람", type: "list", none: [], example: "어머니, 할머니" },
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

/** 모든 교회가 쓰는 칸 뒤에 이 교회가 추가한 칸을 붙인다. */
export const formWith = (fields: CustomField[]): FormSection[] =>
  fields.length === 0
    ? FORM
    : [
        ...FORM,
        {
          section: "custom",
          name: "추가 정보",
          icon: "list-checks",
          cells: fields.map(({ id, name, kind, choices }) => ({ section: "custom", key: `${id}`, name, type: kind, choices })),
        },
      ];
export const cellsIn = (form: FormSection[]) => form.flatMap((section) => section.cells);
export const sameCell = (a: Cell | null | undefined, b: Cell | null | undefined) => !!a && !!b && a.section === b.section && a.key === b.key;

/** 처음부터 있던 종류의 그림. 직접 추가한 종류는 모두 같은 그림을 쓴다. */
const RECORD_ICONS: Record<string, IconName> = {
  일상: "pencil",
  "기도 제목": "hand-heart",
  상담: "message-circle",
  심방: "footprints",
};
export const recordIcon = (type: string): IconName => RECORD_ICONS[type] ?? "notebook-pen";

export const valueOf = (document: Fields, cell: Cell) => document[cell.section]?.[cell.key] ?? null;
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

/** 연락처와 비상 연락처의 가운데 번호를 가린다. */
export const maskPhone = (text: string) => text.replace(/(\d{2,3})[- ]?\d{3,4}[- ]?(\d{4})/g, "$1-****-$2");
export const hasPhone = (cell: Cell) => cell.type === "tel" || cell.key === "emergency_contacts";

/** after 뒤에서 처음 만나는 빈칸. 끝까지 없으면 처음부터 다시 찾는다. */
export function nextEmpty(cells: Cell[], document: Fields, after?: Cell): Cell | undefined {
  const start = cells.findIndex((cell) => sameCell(cell, after)) + 1;
  return [...cells.slice(start), ...cells.slice(0, start)].find((cell) => !sameCell(cell, after) && valueOf(document, cell) === null);
}
