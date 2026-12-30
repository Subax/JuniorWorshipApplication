import { type ReactNode, useState } from "react";
import { type ClassRoom, call, post } from "../../api";
import { Icon } from "../../icons";
import { Bar, Button, LinkButton, Problem, Section, useAttempt, useLoad, useToast } from "../../ui";
import { AiWait } from "../AiWait";
import type { AiStatus } from "../wiki/data";
import { type Edit, type Found, type Row, type Table, edited, keysOf, tablesToSend } from "./rosterTable";
import { RosterColumns } from "./RosterColumns";
import { RosterGaps } from "./RosterGaps";
import { RosterLine, RosterRowDialog } from "./RosterRow";

/** 읽은 파일과, 그 위에 사람이 고치고 고른 것. 실행 취소는 이 값을 통째로 되돌린다. */
interface Work {
  file: File;
  found: Found;
  /** 아래 셋은 keysOf의 이름표로 찾는다. */
  edits: Record<string, Edit>;
  /** 등록(true)과 제외(false). 확인이 필요한 줄은 고르기 전에 등록할 수 없다. */
  answers: Record<string, boolean>;
}

const toSend = (rows: Row[]) =>
  rows.map(({ line, where, name, grade, class_name, consent_signed_on, details, unsure, hints }) => ({
    line, where, name, grade, class_name, consent_signed_on, details, unsure, hints,
  }));
const recheck = async (found: Found, rows: Row[]): Promise<Found> => ({ ...found, ...(await post<Pick<Found, "rows">>("/students/import/check", { rows: toSend(rows) })) });

/** 엑셀 파일을 먼저 읽어서 보여 주고, 사람이 확인한 줄만 등록한다. 파일과 내용은 등록하기 전까지 서버에 저장되지 않는다. */
export function RosterImport({ grades }: { grades: number[] }) {
  const [work, setWork] = useState<Work | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [ai] = useLoad<AiStatus>("/ai/status");
  const [rooms, reloadRooms] = useLoad<ClassRoom[]>("/classes");
  const { busy, problem, attempt } = useAttempt();
  const toast = useToast();
  const classes = rooms.state === "ready" ? rooms.data.map((room) => room.name) : [];

  const read = (file: File, tables?: Table[]) => {
    const body = new FormData();
    body.append("file", file);
    if (tables) body.append("tables", tablesToSend(tables));
    return post<Found>("/students/import/preview", body);
  };
  /** 다른 파일을 읽지 못하면 보고 있던 파일로 돌아온다. */
  const start = (file: File) =>
    attempt(async () => {
      const before = work;
      setWork(null);
      try {
        setWork({ file, found: await read(file), edits: {}, answers: {} });
      } catch (error) {
        setWork(before);
        throw error;
      }
      if (before) toast({ text: `${file.name} 읽기 완료`, undo: () => setWork(before) });
      scrollTo({ top: 0 });
    });
  /** 고친 칸으로 다시 읽는다. 그동안 줄에서 고친 것은 남긴다. */
  const readAgain = (before: Work, tables: Table[], said: string) =>
    attempt(async () => {
      let found = await read(before.file, tables);
      const keys = keysOf(found.rows);
      if (keys.some((key) => before.edits[key])) found = await recheck(found, found.rows.map((row, index) => edited(row, before.edits[keys[index]!])));
      setWork({ ...before, found });
      toast({ text: said, undo: () => setWork(before) });
    });
  const change = (before: Work, more: Record<string, Edit>, said: string) =>
    attempt(async () => {
      const keys = keysOf(before.found.rows);
      const rows = before.found.rows.map((row, index) => edited(row, more[keys[index]!]));
      const edits = { ...before.edits };
      for (const [key, edit] of Object.entries(more)) edits[key] = { ...edits[key], ...edit, details: { ...edits[key]?.details, ...edit.details } };
      setWork({ ...before, edits, found: await recheck(before.found, rows) });
      toast({ text: said, undo: () => setWork(before) });
    });
  const addClasses = (before: Work, names: string[]) =>
    attempt(async () => {
      const made: number[] = [];
      for (const name of names) made.push((await post<{ id: number }>("/classes", { name })).id);
      await reloadRooms();
      setWork({ ...before, found: await recheck(before.found, before.found.rows) });
      toast({
        text: `${names.join(", ")} 추가 완료`,
        undo: () =>
          void attempt(async () => {
            for (const id of made) await call("DELETE", `/classes/${id}`);
            await reloadRooms();
            setWork(before);
          }),
      });
    });

  if (!work) return <Start busy={busy} problem={problem} ai={ai.state === "ready" ? ai.data : null} onPick={start} />;

  const { found, answers } = work;
  const keys = keysOf(found.rows);
  const all = found.rows.map((row, index) => ({ row, key: keys[index]! }));
  /** 여러 줄을 한 번에 채울 수 있는 것 말고 다른 문제가 있는 줄. */
  const wrong = all.filter(({ row, key }) => answers[key] !== false && row.problems.length > row.missing.length);
  const asked = all.filter(({ row, key }) => row.notes.length > 0 && !wrong.some((each) => each.key === key));
  const rest = all.filter(({ row, key }) => row.notes.length === 0 && answers[key] !== false && !wrong.some((each) => each.key === key));
  const removed = all.filter(({ row, key }) => row.notes.length === 0 && answers[key] === false);
  const kept = [...rest, ...asked.filter(({ key }) => answers[key])];
  const going = kept.filter(({ row }) => row.problems.length === 0);
  const waiting = all.filter(({ row, key }) => row.problems.length > 0 && answers[key] !== false);
  const undecided = asked.filter(({ key }) => answers[key] === undefined).length;
  const answer = (which: { key: string }[], value: boolean) => setWork({ ...work, answers: { ...answers, ...Object.fromEntries(which.map(({ key }) => [key, value])) } });

  const add = () =>
    attempt(async () => {
      const { added } = await post<{ added: number }>("/students/import", { rows: toSend(going.map(({ row }) => row)) });
      if (waiting.length === 0) {
        toast({ text: `학생 ${added}명을 등록했습니다.` });
        location.hash = "#/roster";
        return;
      }
      // 등록하지 못한 줄은 남겨서 이어서 고친다.
      toast({ text: `학생 ${added}명을 등록했습니다. ${waiting.length}명이 남았습니다.` });
      const left = waiting.map(({ row }) => row);
      setWork({ ...work, answers: {}, edits: {}, found: { ...(await recheck(found, left)), tables: [], left_out: [], left_out_count: 0 } });
    });

  const chosen = open === null ? undefined : all.find(({ key }) => key === open);
  const line = ({ row, key }: { row: Row; key: string }, extra?: ReactNode) => (
    <RosterLine key={key} row={row} fields={found.fields} onOpen={() => setOpen(key)}>
      {extra}
    </RosterLine>
  );
  return (
    <>
      <div className="w-full max-w-184">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <div className="min-w-52 flex-1 leading-snug">
            <h3 className="text-xl font-bold tracking-tight">{all.length > 0 ? `학생 ${all.length}명을 찾았습니다` : "학생을 찾지 못했습니다"}</h3>
            <p className="text-soft">{work.file.name}. 아직 등록하지 않았습니다.</p>
          </div>
          <FilePick busy={busy} onPick={start} tone="plain">
            다른 파일 선택
          </FilePick>
        </div>
        <How found={found} />
        {found.tables.length > 0 && (
          <RosterColumns
            tables={found.tables}
            fields={found.fields}
            busy={busy}
            onChange={(tables, said) => void readAgain(work, tables, said)}
            onSure={(tables, means) =>
              setWork({ ...work, found: { ...found, tables, rows: found.rows.map((row) => ({ ...row, unsure: row.unsure.filter((each) => each !== means) })) } })
            }
          />
        )}
        <RosterGaps
          rows={all.filter(({ key }) => answers[key] !== false)}
          classes={classes}
          grades={grades}
          busy={busy}
          onFill={(edits, said) => void change(work, edits, said)}
          onAddClasses={(names) => void addClasses(work, names)}
        />
        {wrong.length > 0 && (
          <Section title={`수정이 필요한 줄 ${wrong.length}개`} icon="triangle-alert">
            <p className="mb-2 text-soft">그대로 두면 빼고 등록합니다.</p>
            <ul className="divide-y divide-line border-y border-line">{wrong.map((each) => line(each))}</ul>
          </Section>
        )}
        {asked.length > 0 && (
          <Section
            title={`확인이 필요한 줄 ${asked.length}개`}
            icon="users-round"
            action={
              asked.length > 2 && (
                <span className="flex gap-1">
                  <Button tone="text" onClick={() => answer(asked, true)}>
                    모두 등록
                  </Button>
                  <Button tone="text" className="-mr-3" onClick={() => answer(asked, false)}>
                    모두 제외
                  </Button>
                </span>
              )
            }
          >
            <ul className="divide-y divide-line border-y border-line">
              {asked.map((each) =>
                line(
                  each,
                  <span role="group" aria-label={`${each.row.name} 등록 여부`} className="flex gap-2">
                    <Button tone="plain" aria-pressed={answers[each.key] === true} className="aria-pressed:bg-leaf-deep aria-pressed:inset-ring-button" onClick={() => answer([each], true)}>
                      등록
                    </Button>
                    <Button tone="plain" aria-pressed={answers[each.key] === false} className="aria-pressed:bg-line" onClick={() => answer([each], false)}>
                      제외
                    </Button>
                  </span>,
                ),
              )}
            </ul>
          </Section>
        )}
        {rest.length > 0 && (
          <Section title={`학생 ${rest.length}명`} icon="user-round">
            <ul className="divide-y divide-line border-y border-line">{rest.map((each) => line(each))}</ul>
          </Section>
        )}
        {removed.length > 0 && (
          <Section title={`제외한 학생 ${removed.length}명`} icon="x">
            <ul className="divide-y divide-line border-y border-line">
              {removed.map((each) => (
                <li key={each.key} className="flex flex-wrap items-center gap-x-4 py-1.5">
                  <span className="min-w-40 flex-1 text-soft">
                    {each.row.name || "이름 없음"}, {each.row.where}
                  </span>
                  <Button tone="text" icon="undo-2" onClick={() => answer([each], true)}>
                    다시 포함
                  </Button>
                </li>
              ))}
            </ul>
          </Section>
        )}
        {found.rows.length > 0 && found.left_out.length > 0 && (
          <details className="group mt-7 rounded-2xl bg-paper px-4">
            <summary className="flex min-h-14 cursor-pointer list-none items-center gap-3 font-semibold">
              <span className="flex-1">학생으로 읽지 않은 줄 {found.left_out_count}개</span>
              <Icon name="chevron-right" className="size-5.5 text-soft group-open:rotate-90" />
            </summary>
            <p className="pb-2 text-soft">여기에 학생이 있으면 위의 '읽은 칸'을 수정하거나, 등록한 뒤에 한 명씩 추가해 주세요.</p>
            <ul className="divide-y divide-line border-t border-line pb-2">
              {found.left_out.map(({ where, text }) => (
                <li key={where} className="py-2 leading-snug">
                  <span className="block text-soft">{where}</span>
                  {text}
                </li>
              ))}
            </ul>
          </details>
        )}
      </div>
      <Bar
        title={going.length > 0 ? `${going.length}명 등록 준비 완료` : "아직 등록할 수 있는 학생이 없습니다"}
        note={
          <>
            {undecided > 0
              ? `확인이 필요한 줄 ${undecided}개의 등록과 제외를 먼저 선택해 주세요.`
              : waiting.length > 0 && (going.length > 0 ? `빠진 내용이 있는 ${waiting.length}명은 화면에 남습니다.` : "빠진 내용을 먼저 채워 주세요.")}
            <Problem>{problem}</Problem>
          </>
        }
      >
        <Button icon="user-round-plus" disabled={busy || undecided > 0 || going.length === 0} onClick={() => void add()}>
          학생 등록
        </Button>
      </Bar>
      {chosen && (
        <RosterRowDialog
          row={chosen.row}
          fields={found.fields}
          keys={[...new Set(found.rows.flatMap((row) => Object.keys(row.details)))]}
          classes={classes}
          grades={grades}
          onClose={() => setOpen(null)}
          onRemove={() => {
            setOpen(null);
            answer([chosen], false);
            toast({ text: `${chosen.row.name || chosen.row.where} 제외 완료`, undo: () => setWork(work) });
          }}
          onSave={(edit) => {
            setOpen(null);
            void change(work, { [chosen.key]: edit }, `${edit.name ?? (chosen.row.name || chosen.row.where)} 수정 완료`);
          }}
        />
      )}
    </>
  );
}

/** 파일을 고르기 전. 무엇이 AI로 가는지 먼저 알린다. */
const Start = ({ busy, problem, ai, onPick }: { busy: boolean; problem: string | null; ai: AiStatus | null; onPick: (file: File) => void }) => (
  <div className="w-full max-w-184">
    <section className="rounded-3xl bg-paper p-6 phone:p-5">
      <h3 className="text-xl font-bold tracking-tight">쓰고 있는 명단을 그대로 넣어 주세요</h3>
      <p className="mt-1 mb-4">칸의 이름과 순서가 달라도 괜찮습니다. 읽은 내용을 먼저 보여 드리고, 확인한 뒤에 등록합니다.</p>
      <FilePick busy={busy} onPick={onPick} tone="solid">
        {busy ? "읽는 중" : "명단 파일 선택"}
      </FilePick>
      <p className="mt-2 text-soft">엑셀(.xlsx)이나 csv 파일</p>
      {busy && (
        <p role="status" className="mt-3 font-medium">
          {ai?.on ? <AiWait /> : "파일을 읽고 있습니다."}
        </p>
      )}
      <Problem>{problem}</Problem>
      {ai && (
        <p className="mt-4 flex items-start gap-2 border-t border-line pt-4 leading-snug">
          <Icon name="shield-check" className="mt-0.5 size-5 text-button" />
          <span>
            {ai.on
              ? "이름과 연락처는 AI에 보내지 않습니다. AI는 칸 제목과 표의 모양만 봅니다."
              : `앱이 칸 이름을 보고 읽으며, 파일의 내용은 교회 밖으로 나가지 않습니다. ${ai.reason ?? ""}`}
          </span>
        </p>
      )}
    </section>
    <Section title="명단이 아직 없으면" icon="file-spreadsheet">
      <p className="mb-3 text-soft">양식을 내려받아 한 줄에 한 명씩 적은 뒤 위에서 선택해 주세요. 이름, 학년, 동의서 날짜가 필요합니다.</p>
      <LinkButton href="/api/students/form.xlsx" icon="download">
        양식 내려받기
      </LinkButton>
    </Section>
  </div>
);

const FilePick = ({ busy, tone, onPick, children }: { busy: boolean; tone: "solid" | "plain"; onPick: (file: File) => void; children: ReactNode }) => (
  <label
    className={`press inline-flex min-h-11.5 items-center gap-2 rounded-xl px-4.5 font-semibold whitespace-nowrap has-disabled:opacity-60 has-focus-visible:outline-3 ${
      tone === "solid" ? "bg-button text-white hover:bg-button-dark" : "bg-white inset-ring inset-ring-rim hover:bg-paper"
    }`}
  >
    <Icon name="file-spreadsheet" className="size-4.5" />
    {children}
    <input
      type="file"
      accept=".xlsx,.csv"
      className="sr-only"
      disabled={busy}
      onChange={(event) => {
        const [file] = event.target.files ?? [];
        event.target.value = "";
        if (file) onPick(file);
      }}
    />
  </label>
);

/** 칸을 어떻게 찾았는지. */
const How = ({ found: { how, reason, tables } }: { found: Found }) =>
  how === "ai" || how === "rules" ? (
    <p className="mt-3 flex items-start gap-2 rounded-2xl bg-paper p-4 leading-snug">
      <Icon name={how === "ai" ? "sparkles" : "list-checks"} className="mt-0.5 size-5 text-button" />
      <span>
        {how === "ai"
          ? "AI가 표의 모양만 보고 칸을 찾았습니다. 이름과 연락처는 보내지 않았습니다."
          : `${tables.some((table) => table.columns.some((column) => column.means === "name")) ? "AI 없이 앱이 칸을 찾았습니다." : "앱이 이름 칸을 찾지 못했습니다. 아래에서 선택하면 바로 다시 읽습니다."} ${reason ?? ""}`}
      </span>
    </p>
  ) : null;

