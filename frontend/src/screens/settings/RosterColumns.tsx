import { Icon } from "../../icons";
import { Button } from "../../ui";
import { type Column, type Found, type Table, NEW_FIELD, SKIPPED, alike, nameOf, withMeaning } from "./rosterTable";

/** 파일의 칸을 무엇으로 읽었는지 보여 주고 고친다. 확신이 낮은 칸이 있거나 이름 칸이 없으면 펼쳐 둔다. */
export function RosterColumns({
  tables,
  fields,
  busy,
  onChange,
  onSure,
}: {
  tables: Table[];
  fields: Found["fields"];
  busy: boolean;
  /** 칸을 바꾸면 파일을 다시 읽는다. */
  onChange: (tables: Table[], said: string) => void;
  /** 확신이 낮은 칸이 맞다고 확인했다. */
  onSure: (tables: Table[], means: string) => void;
}) {
  const columns = tables.flatMap((table) => table.columns);
  const doubts = alike(tables).reduce((sum, [first]) => sum + tables[first!]!.columns.filter((column) => column.unsure).length, 0);
  const nameless = tables.every((table) => !table.columns.some((column) => column.means === "name"));
  const skipped = [...new Set(columns.filter((column) => column.means === SKIPPED).map((column) => column.title).filter(Boolean))];
  const read = [...new Set(columns.filter((column) => column.means !== SKIPPED).map((column) => (column.means === NEW_FIELD ? column.title : nameOf(fields, column.means))))];
  const around = (which: "class_from" | "grade_from", name: string) =>
    (["sheet", "label"] as const).filter((from) => tables.some((table) => table[which] === from)).map((from) => `${name}(${from === "sheet" ? "시트 이름" : "표 제목"})`);
  read.push(...around("grade_from", "학년"), ...around("class_from", "반"));
  return (
    <details open={doubts > 0 || nameless} className="group mt-4 rounded-2xl px-4 inset-ring inset-ring-rim">
      <summary className="flex min-h-14 cursor-pointer list-none items-center gap-3 py-2.5 leading-snug">
        <span className="flex-1">
          <b className="font-semibold">{nameless ? "어느 칸이 이름인지 선택해 주세요" : `읽은 칸: ${read.join(", ")}`}</b>
          {skipped.length > 0 && !nameless && <span className="block text-soft">읽지 않은 칸: {skipped.join(", ")}</span>}
          {doubts > 0 && <span className="mt-1 block w-fit rounded-lg bg-sun px-2 font-medium text-sun-ink">확인할 칸 {doubts}개</span>}
        </span>
        <span className="font-semibold text-button">
          <span className="group-open:hidden">칸 수정</span>
          <span className="hidden group-open:inline">접기</span>
        </span>
        <Icon name="chevron-right" className="size-5.5 text-soft group-open:rotate-90" />
      </summary>
      {alike(tables).map((group) => {
        const table = tables[group[0]!]!;
        const sheets = [...new Set(group.map((index) => tables[index]!.sheet_name))].filter(Boolean);
        return (
          <div key={group[0]} className="border-t border-line pt-3 pb-4">
            {alike(tables).length > 1 && <h4 className="mb-1 font-semibold">{sheets.length > 0 ? `${sheets.join(", ")} 시트` : "이 파일"}</h4>}
            <ul className="divide-y divide-line">
              {table.columns.map((column) => (
                <Row
                  key={column.at}
                  column={column}
                  fields={fields}
                  busy={busy}
                  onPick={(means) => onChange(withMeaning(tables, group, column.at, means), `${titleOf(column)}: ${optionName(fields, means)}`)}
                  onSure={() => onSure(withMeaning(tables, group, column.at, column.means), column.means)}
                />
              ))}
            </ul>
          </div>
        );
      })}
    </details>
  );
}

const titleOf = (column: Column) => column.title || `${column.at}번째 칸`;
const optionName = (fields: Found["fields"], means: string) => (means === SKIPPED ? "읽지 않음" : means === NEW_FIELD ? "아이 문서에 새 칸으로 추가" : nameOf(fields, means));

const Row = ({ column, fields, busy, onPick, onSure }: { column: Column; fields: Found["fields"]; busy: boolean; onPick: (means: string) => void; onSure: () => void }) => (
  <li className={`flex flex-wrap items-center gap-x-4 gap-y-2 py-2.5 ${column.unsure ? "-mx-2 rounded-xl bg-sun px-2 text-sun-ink" : ""}`}>
    <span className="min-w-40 flex-1 leading-snug">
      <b className="font-semibold">{titleOf(column)}</b>
      {column.example && <span className={`block ${column.unsure ? "" : "text-soft"}`}>예: {column.example}</span>}
    </span>
    <span className="flex items-center gap-2 phone:w-full">
      <select aria-label={`${titleOf(column)}의 뜻`} className="field w-56 min-w-0 phone:flex-1" disabled={busy} value={column.means} onChange={(event) => onPick(event.target.value)}>
        {[SKIPPED, ...fields.map((field) => field.key), NEW_FIELD].map((means) => (
          <option key={means} value={means}>
            {optionName(fields, means)}
          </option>
        ))}
      </select>
      {column.unsure && (
        <Button tone="plain" icon="check" aria-label={`${titleOf(column)} 칸이 맞음`} onClick={onSure}>
          맞음
        </Button>
      )}
    </span>
  </li>
);
