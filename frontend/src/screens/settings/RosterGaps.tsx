import { useState } from "react";
import { Button, Section, plainDate, todayInKorea } from "../../ui";
import type { Edit, Row } from "./rosterTable";

interface Kept {
  row: Row;
  key: string;
}
const NONE = "반 미정";

/** 여러 줄에 똑같이 빠진 내용을 한 번에 채운다: 동의서 날짜, 학년, 앱에 없는 반. */
export function RosterGaps({
  rows,
  classes,
  grades,
  busy,
  onFill,
  onAddClasses,
}: {
  rows: Kept[];
  classes: string[];
  grades: number[];
  busy: boolean;
  onFill: (edits: Record<string, Edit>, said: string) => void;
  onAddClasses: (names: string[]) => void;
}) {
  const [day, setDay] = useState("");
  const unsigned = rows.filter(({ row }) => row.missing.includes("signed"));
  const ungraded = byClass(rows.filter(({ row }) => row.missing.includes("grade")));
  const unknown = byClass(rows.filter(({ row }) => row.missing.includes("class")));
  const fill = (which: Kept[], edit: Edit, said: string) => onFill(Object.fromEntries(which.map(({ key }) => [key, edit])), said);
  if (unsigned.length + ungraded.length + unknown.length === 0) return null;
  return (
    <Section title="먼저 채울 내용" icon="list-checks">
      <div className="divide-y divide-line rounded-2xl bg-paper px-4">
        {unsigned.length > 0 && (
          <form
            className="py-4"
            onSubmit={(event) => {
              event.preventDefault();
              fill(unsigned, { consent_signed_on: day }, `${unsigned.length}명의 동의서 날짜: ${plainDate(day)}`);
            }}
          >
            <h3 className="font-semibold">동의서 날짜 없음 {unsigned.length}명</h3>
            <p className="mt-0.5 mb-2 leading-snug text-soft">보호자가 서명한 등록 동의서를 받은 학생만 등록할 수 있습니다. 아직 받지 못한 학생은 먼저 '수정'을 눌러 제외해 주세요.</p>
            <div className="flex flex-wrap items-center gap-2">
              <input aria-label="동의서에 서명한 날짜" type="date" required max={todayInKorea()} className="field w-48" value={day} onChange={(event) => setDay(event.target.value)} />
              <Button type="submit" tone="plain" disabled={busy || !day}>
                {unsigned.length}명에게 입력
              </Button>
            </div>
          </form>
        )}
        {unknown.length > 0 && (
          <div className="py-4">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
              <p className="min-w-52 flex-1 leading-snug">
                <b className="block font-semibold">앱에 없는 반 {unknown.length}개</b>
                <span className="text-soft">새 반으로 추가하거나, 이미 있는 반을 선택합니다.</span>
              </p>
              <Button tone="plain" icon="plus" disabled={busy} onClick={() => onAddClasses(unknown.map(([name]) => name))}>
                {unknown.length > 1 ? `반 ${unknown.length}개 모두 추가` : `${unknown[0]![0]} 추가`}
              </Button>
            </div>
            <ul className="mt-2 space-y-2">
              {unknown.map(([name, which]) => (
                <Choice
                  key={name}
                  label={`${name} ${which.length}명`}
                  empty="이미 있는 반 선택"
                  options={[...classes, NONE]}
                  busy={busy}
                  onPick={(room) => fill(which, { class_name: room === NONE ? "" : room }, `${name}: ${room}`)}
                />
              ))}
            </ul>
          </div>
        )}
        {ungraded.length > 0 && (
          <div className="py-4">
            <h3 className="font-semibold">학년 없음 {ungraded.reduce((sum, [, which]) => sum + which.length, 0)}명</h3>
            <ul className="mt-2 space-y-2">
              {ungraded.map(([name, which]) => (
                <Choice
                  key={name}
                  label={`${name || NONE} ${which.length}명`}
                  empty="학년 선택"
                  options={grades.map((grade) => `${grade}학년`)}
                  busy={busy}
                  onPick={(grade) => fill(which, { grade: parseInt(grade) }, `${name || NONE} ${which.length}명: ${grade}`)}
                />
              ))}
            </ul>
          </div>
        )}
      </div>
    </Section>
  );
}

function byClass(rows: Kept[]): [string, Kept[]][] {
  const groups = new Map<string, Kept[]>();
  for (const each of rows) groups.set(each.row.class_name, [...(groups.get(each.row.class_name) ?? []), each]);
  return [...groups];
}

const Choice = ({ label, empty, options, busy, onPick }: { label: string; empty: string; options: string[]; busy: boolean; onPick: (value: string) => void }) => (
  <li className="flex flex-wrap items-center gap-x-4 gap-y-1">
    <span className="min-w-32 flex-1">{label}</span>
    <select aria-label={`${label}, ${empty}`} className="field w-52 phone:w-full" disabled={busy} value="" onChange={(event) => onPick(event.target.value)}>
      <option value="" disabled>
        {empty}
      </option>
      {options.map((option) => (
        <option key={option}>{option}</option>
      ))}
    </select>
  </li>
);
