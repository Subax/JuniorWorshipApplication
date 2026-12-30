/** 명단 파일을 읽은 결과. 서버의 roster_file.preview와 이름을 맞춘다. */
export interface Row {
  line: number;
  /** 파일에서의 자리. 예: '사랑반' 시트 5번째 줄. */
  where: string;
  name: string;
  grade: number | null;
  class_name: string;
  consent_signed_on: string | null;
  /** 아이 문서에 넣을 값. 이름은 Column의 means와 같다. */
  details: Record<string, string>;
  /** 확신이 낮은 칸의 means. */
  unsure: string[];
  /** 읽으면서 알게 된 점. */
  hints: string[];
  /** 형식이 달라 아이 문서에 넣지 않는 값. */
  dropped: { key: string; text: string }[];
  /** 등록할 수 없는 이유. */
  problems: string[];
  /** 그중 여러 줄을 한 번에 채울 수 있는 것. */
  missing: ("signed" | "grade" | "class")[];
  /** 등록할 수 있지만 확인이 필요한 점. */
  notes: string[];
}
export interface Column {
  at: number;
  means: string;
  unsure: boolean;
  title: string;
  example: string;
}
export type From = "column" | "sheet" | "label" | "none";
/** 화면이 쓰지 않는 값(칸 제목의 줄 등)도 들어 있으며, 다시 읽을 때 그대로 돌려보낸다. */
export interface Table {
  sheet: number;
  sheet_name: string;
  first: number;
  last: number;
  /** 반과 학년을 어디에서 읽었는지. 칸이 없어도 시트 이름이나 표 위의 제목에서 읽는다. */
  class_from: From;
  grade_from: From;
  columns: Column[];
}
export interface Found {
  rows: Row[];
  how: "form" | "ai" | "rules" | "person";
  /** AI를 쓰지 못한 이유. */
  reason: string | null;
  tables: Table[];
  left_out: { where: string; text: string }[];
  left_out_count: number;
  fields: { key: string; name: string }[];
}

export const SKIPPED = "other";
export const NEW_FIELD = "new";
const ONCE = ["name", "grade", "class", "grade_class", "signed"];

/** 칸 구성이 같은 표(반마다 나눈 시트 등)는 한 번에 고친다. */
export function alike(tables: Table[]): number[][] {
  const groups = new Map<string, number[]>();
  tables.forEach((table, index) => {
    const key = JSON.stringify(table.columns.map(({ at, title, means }) => [at, title, means]));
    groups.set(key, [...(groups.get(key) ?? []), index]);
  });
  return [...groups.values()];
}

/** 칸의 뜻을 바꾼다. 이름처럼 한 칸만 될 수 있는 것은 먼저 고른 칸에서 뺀다. */
export const withMeaning = (tables: Table[], group: number[], at: number, means: string): Table[] =>
  tables.map((table, index) =>
    group.includes(index)
      ? {
          ...table,
          columns: table.columns.map((column) =>
            column.at === at ? { ...column, means, unsure: false } : column.means === means && ONCE.includes(means) ? { ...column, means: SKIPPED, unsure: false } : column,
          ),
        }
      : table,
  );

/** 서버가 받는 모양으로 줄인다. 보여 주기만 하는 제목과 예는 보내지 않는다. */
export const tablesToSend = (tables: Table[]) =>
  JSON.stringify(
    tables.map(({ sheet_name: _, ...table }) => ({
      ...table,
      columns: table.columns.map(({ at, means, unsure }) => ({ at, means, unsure })),
    })),
  );

type Values = Pick<Row, "name" | "grade" | "class_name" | "consent_signed_on" | "details">;
/** 사람이 고친 값만 담는다. 칸을 바꿔 파일을 다시 읽어도 남는다. 아이 문서의 값은 빈 글자이면 지운다. */
export type Edit = Partial<Values> & {
  /** 그 학생의 창을 열어 확인했다. 확신이 낮다는 표시를 지운다. */
  checked?: true;
};

/** 창에서 바꾼 것만 고른다. 그대로 둔 값은 칸을 바꾸면 파일에서 다시 읽는다. */
export function changedIn(row: Row, now: Values): Edit {
  const edit: Edit = { checked: true };
  if (now.name !== row.name) edit.name = now.name;
  if (now.grade !== row.grade) edit.grade = now.grade;
  if (now.class_name !== row.class_name) edit.class_name = now.class_name;
  if (now.consent_signed_on !== row.consent_signed_on) edit.consent_signed_on = now.consent_signed_on;
  const details = Object.entries(now.details).filter(([key, value]) => value !== (row.details[key] ?? ""));
  if (details.length > 0) edit.details = Object.fromEntries(details);
  return edit;
}

export function edited(row: Row, edit: Edit | undefined): Row {
  if (!edit) return row;
  const { checked, ...values } = edit;
  return { ...row, ...values, details: { ...row.details, ...edit.details }, ...(checked && { unsure: [], hints: [] }) };
}

/** 줄마다의 이름표. 옆으로 나란한 표는 같은 줄에 학생이 둘이므로 순서를 붙인다. */
export function keysOf(rows: Row[]): string[] {
  const seen = new Map<string, number>();
  return rows.map(({ where }) => {
    const count = seen.get(where) ?? 0;
    seen.set(where, count + 1);
    return `${where}#${count}`;
  });
}

export const nameOf = (fields: Found["fields"], key: string) => fields.find((field) => field.key === key)?.name ?? key.replace(/^new:/, "");
