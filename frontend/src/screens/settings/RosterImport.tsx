import { useState } from "react";
import { post } from "../../api";
import { Icon } from "../../icons";
import { Private } from "../../privacy";
import { Bar, Button, LinkButton, Problem, Section, plainDate, useAttempt, useToast } from "../../ui";

interface Row {
  line: number;
  name: string;
  grade: number | null;
  class_name: string;
  consent_signed_on: string | null;
  /** 등록할 수 없는 이유. */
  problems: string[];
  /** 등록할 수 있지만 확인이 필요한 점. */
  notes: string[];
}

/** 엑셀 파일을 먼저 읽어서 보여 주고, 사람이 확인한 줄만 등록한다. */
export function RosterImport() {
  const [rows, setRows] = useState<Row[] | null>(null);
  /** 확인이 필요한 줄을 등록할지. 고르기 전에는 등록 버튼을 누를 수 없다. */
  const [answers, setAnswers] = useState<Record<number, boolean>>({});
  const { busy, problem, attempt } = useAttempt();
  const toast = useToast();

  const read = (file: File) =>
    attempt(async () => {
      setRows(null);
      setAnswers({});
      const body = new FormData();
      body.append("file", file);
      setRows((await post<{ rows: Row[] }>("/students/import/preview", body)).rows);
    });

  const wrong = rows?.filter((row) => row.problems.length > 0) ?? [];
  const asked = rows?.filter((row) => row.problems.length === 0 && row.notes.length > 0) ?? [];
  const clear = rows?.filter((row) => row.problems.length === 0 && row.notes.length === 0) ?? [];
  const going = [...clear, ...asked.filter((row) => answers[row.line])];
  const undecided = asked.filter((row) => answers[row.line] === undefined).length;

  const add = () =>
    attempt(async () => {
      const { added } = await post<{ added: number }>("/students/import", {
        rows: going.map(({ line, name, grade, class_name, consent_signed_on }) => ({ line, name, grade, class_name, consent_signed_on })),
      });
      toast({ text: `학생 ${added}명을 등록했습니다.` });
      location.hash = "#/roster";
    });

  return (
    <>
      <div className="w-full max-w-184">
        <ol className="space-y-3">
          <Step number={1} text="양식을 내려받아 한 줄에 한 명씩 적습니다. 이름, 학년, 동의서 날짜가 필요합니다.">
            <LinkButton href="/api/students/form.xlsx" icon="download">
              양식 내려받기
            </LinkButton>
          </Step>
          <Step number={2} text="적은 파일을 선택합니다. 바로 등록되지 않고 내용을 먼저 보여 드립니다.">
            <label className="press inline-flex min-h-11.5 items-center gap-2 rounded-xl px-4.5 font-semibold whitespace-nowrap inset-ring inset-ring-rim hover:bg-paper has-focus-visible:outline-3">
              <Icon name="file-spreadsheet" className="size-4.5" />
              파일 선택
              <input
                type="file"
                accept=".xlsx"
                className="sr-only"
                disabled={busy}
                onChange={(event) => {
                  const [file] = event.target.files ?? [];
                  event.target.value = "";
                  if (file) void read(file);
                }}
              />
            </label>
          </Step>
        </ol>
        {!rows && <Problem>{problem}</Problem>}
        {wrong.length > 0 && (
          <Section title={`등록할 수 없는 줄 ${wrong.length}개`} icon="triangle-alert">
            <p className="mb-2 text-soft">이 줄은 빼고 등록합니다. 엑셀에서 고친 뒤 파일을 다시 선택해도 됩니다.</p>
            <Lines rows={wrong} />
          </Section>
        )}
        {asked.length > 0 && (
          <Section title={`확인이 필요한 줄 ${asked.length}개`} icon="users-round">
            <Lines rows={asked}>
              {(row) => (
                <span role="group" aria-label={`${row.line}번째 줄`} className="flex gap-2">
                  <Button
                    tone="plain"
                    aria-pressed={answers[row.line] === true}
                    className="aria-pressed:bg-leaf-deep aria-pressed:inset-ring-button"
                    onClick={() => setAnswers({ ...answers, [row.line]: true })}
                  >
                    등록
                  </Button>
                  <Button
                    tone="plain"
                    aria-pressed={answers[row.line] === false}
                    className="aria-pressed:bg-line"
                    onClick={() => setAnswers({ ...answers, [row.line]: false })}
                  >
                    제외
                  </Button>
                </span>
              )}
            </Lines>
          </Section>
        )}
        {clear.length > 0 && (
          <Section title={`바로 등록할 수 있는 줄 ${clear.length}개`} icon="circle-check">
            <Lines rows={clear} />
          </Section>
        )}
      </div>
      {rows && (
        <Bar
          title={`${going.length}명 등록`}
          note={
            <>
              {undecided > 0 && `확인이 필요한 줄 ${undecided}개를 먼저 선택해 주세요.`}
              <Problem>{problem}</Problem>
            </>
          }
        >
          <Button icon="user-round-plus" disabled={busy || undecided > 0 || going.length === 0} onClick={() => void add()}>
            학생 등록
          </Button>
        </Bar>
      )}
    </>
  );
}

const Step = ({ number, text, children }: { number: number; text: string; children: React.ReactNode }) => (
  <li className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl bg-paper p-4">
    <b className="grid size-9 place-items-center rounded-full bg-leaf-deep">{number}</b>
    <span className="min-w-52 flex-1">{text}</span>
    {children}
  </li>
);

const Lines = ({ rows, children }: { rows: Row[]; children?: (row: Row) => React.ReactNode }) => (
  <ul className="divide-y divide-line border-y border-line">
    {rows.map((row) => (
      <li key={row.line} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-2.5">
        <span className="w-14 text-soft tabular-nums">{row.line}번 줄</span>
        <span className="min-w-52 flex-1 leading-snug">
          <b className="font-semibold">{row.name ? <Private>{row.name}</Private> : "이름 없음"}</b>{" "}
          <span className="text-soft">
            {row.grade === null ? "학년 없음" : `${row.grade}학년`}, {row.class_name || "반 미정"}
            {row.consent_signed_on && `, 동의서 ${plainDate(row.consent_signed_on)}`}
          </span>
          {[...row.problems, ...row.notes].map((text) => (
            <span key={text} className={`block ${row.problems.length > 0 ? "font-medium text-danger" : ""}`}>
              {text}
            </span>
          ))}
        </span>
        {children?.(row)}
      </li>
    ))}
  </ul>
);
