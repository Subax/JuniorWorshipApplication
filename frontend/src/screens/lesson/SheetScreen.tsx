import { useEffect, useState } from "react";
import { createPortal, flushSync } from "react-dom";
import { type Me, call, get, post } from "../../api";
import { Stage } from "../../Stage";
import { Icon } from "../../icons";
import { Bar, Button, Confirm, Field, Loaded, Section, koreanDate, useAttempt, useLoad, useToast } from "../../ui";
import { useKept } from "../discussion/talk";
import { TextBox, Trouble, Warning } from "../discussion/writing";
import { State } from "./Lesson";
import { type Grade, LESSON, type Paper, type Question, type Sheet } from "./sheet";

const MOST_QUESTIONS = 8;
const MOST_LETTERS = 200;

/** 나눔지 한 장. 고치고 확정한 뒤 학년마다 한 쪽씩 인쇄한다. */
export function SheetScreen({ id, me, warning, onWarning }: { id: string; me: Me; warning: string | null; onWarning: (text: string | null) => void }) {
  const [load, reload] = useLoad<Sheet>(`/lesson/sheets/${id}`);
  useEffect(() => () => onWarning(null), [onWarning]);
  return (
    <Stage title="나눔지" back={LESSON} extra={load.state === "ready" && load.data.can_edit && <Remove id={id} />} scrollKey={id}>
      <Loaded load={load} retry={reload}>
        {(sheet) => (
          <div className="mx-auto flex w-full max-w-180 flex-1 flex-col">
            <Warning text={warning} onClose={() => onWarning(null)} />
            <Work key={sheet.revision} sheet={sheet} keep={`lesson/${me.id}/sheet-${id}-${sheet.revision}`} reload={reload} onWarning={onWarning} />
          </div>
        )}
      </Loaded>
    </Stage>
  );
}

interface Written {
  title: string;
  passage: string;
  grades: Grade[];
}

function Work({ sheet, keep, reload, onWarning }: { sheet: Sheet; keep: string; reload: () => Promise<void>; onWarning: (text: string | null) => void }) {
  const first: Written = { title: sheet.title, passage: sheet.passage, grades: sheet.grades };
  const [written, setWritten] = useKept(keep, first);
  const [paper, setPaper] = useState<Paper | null>(null);
  const { busy, problem, attempt } = useAttempt();
  const toast = useToast();
  const path = `/lesson/sheets/${sheet.id}`;
  const changed = JSON.stringify(written) !== JSON.stringify(first);
  const empty = sheet.grades.filter((each) => each.questions.length === 0);
  const change = (grade: number, questions: Question[]) =>
    setWritten({ ...written, grades: written.grades.map((each) => (each.grade === grade ? { grade, questions } : each)) });
  const save = () =>
    attempt(async () => {
      const grades = written.grades.map(({ grade, questions }) => ({ grade, questions: questions.map((each) => ({ ...each, text: each.text.trim() })).filter((each) => each.text) }));
      const { warning } = await call<Sheet>("PUT", path, { ...written, grades, revision: sheet.revision });
      setWritten(first);
      onWarning(warning);
      await reload();
      toast({ text: sheet.confirmed ? "저장했습니다. 인쇄하기 전에 다시 확정해 주세요." : "저장했습니다." });
    });
  const confirm = () =>
    attempt(async () => {
      await post(`${path}/confirm`, { revision: sheet.revision });
      await reload();
      toast({ text: "나눔지를 확정했습니다. 이제 인쇄할 수 있습니다." });
    });
  const print = () =>
    attempt(async () => {
      const found = await get<Paper>(`${path}/print`);
      addEventListener("afterprint", () => setPaper(null), { once: true });
      flushSync(() => setPaper(found));
      window.print();
    });
  const note = problem ? <Trouble>{problem}</Trouble> : null;
  return (
    <>
      <div className="pb-4">
        <div className="mb-1 flex items-start gap-3">
          <h2 className="min-w-0 flex-1 text-[1.75rem] leading-snug font-bold tracking-tight phone:text-[1.4375rem]">{sheet.title}</h2>
          <State confirmed={sheet.confirmed !== null} />
        </div>
        <p className="mb-5 text-soft">
          {koreanDate(sheet.held_on)}
          {sheet.passage && `, ${sheet.passage}`}
        </p>
        {sheet.can_edit && (
          <div className="grid grid-cols-2 gap-4 phone:grid-cols-1">
            <Field label="설교 제목" required maxLength={100} value={written.title} onChange={(event) => setWritten({ ...written, title: event.target.value })} />
            <Field label="성경 본문" maxLength={100} value={written.passage} onChange={(event) => setWritten({ ...written, passage: event.target.value })} />
          </div>
        )}
        <details className="mt-4 rounded-2xl bg-paper px-5">
          <summary className="flex min-h-12 cursor-pointer items-center gap-2 font-semibold">
            <Icon name="scroll-text" className="size-5 text-button" />
            설교 원고
          </summary>
          <p className="pb-5 leading-relaxed whitespace-pre-line">{sheet.text}</p>
        </details>
        {written.grades.map(({ grade, questions }) => (
          <Section key={grade} title={`${grade}학년`}>
            {sheet.can_edit ? (
              <ol className="space-y-2">
                {questions.map((question, at) => (
                  <li key={at} className="flex flex-wrap items-center gap-2 phone:gap-y-1">
                    <span aria-hidden className="w-6 shrink-0 text-right font-semibold text-button tabular-nums">
                      {at + 1}
                    </span>
                    <TextBox
                      aria-label={`${grade}학년 질문 ${at + 1}`}
                      maxLength={MOST_LETTERS}
                      autoFocus={question.text === "" && at === questions.length - 1 && changed}
                      className="field min-w-0 flex-1 phone:basis-[calc(100%-2rem)]"
                      value={question.text}
                      onChange={(event) => change(grade, questions.map((each, index) => (index === at ? { ...each, text: event.target.value } : each)))}
                    />
                    <Origin question={question} />
                    <Button tone="text" className="phone:ml-auto" aria-label={`${grade}학년 질문 ${at + 1} 삭제`} onClick={() => change(grade, questions.filter((_, index) => index !== at))}>
                      삭제
                    </Button>
                  </li>
                ))}
                {questions.length < MOST_QUESTIONS && (
                  <li>
                    <Button tone="text" icon="plus" onClick={() => change(grade, [...questions, { text: "", draft: null }])}>
                      질문 추가
                    </Button>
                  </li>
                )}
              </ol>
            ) : questions.length === 0 ? (
              <p className="text-soft">아직 질문이 없습니다.</p>
            ) : (
              <ol className="list-decimal space-y-1.5 pl-6 leading-relaxed marker:font-semibold marker:text-button">
                {questions.map((question, at) => (
                  <li key={at}>
                    {question.text} <Origin question={question} />
                  </li>
                ))}
              </ol>
            )}
          </Section>
        ))}
      </div>
      {changed ? (
        <Bar title="아직 저장하지 않았습니다" note={note ?? (sheet.confirmed && "저장하면 확정이 풀리고 다시 확정해야 합니다.")}>
          <Button tone="plain" disabled={busy} onClick={() => setWritten(first)}>
            변경 취소
          </Button>
          <Button icon="check" disabled={busy || !written.title.trim()} onClick={save}>
            저장
          </Button>
        </Bar>
      ) : sheet.confirmed ? (
        <Bar title="확정한 나눔지입니다" note={note ?? `${sheet.confirmed.by} 선생님이 확정했습니다. 학년마다 한 쪽씩 나옵니다.`}>
          <Button icon="printer" disabled={busy} onClick={print}>
            인쇄
          </Button>
        </Bar>
      ) : sheet.can_edit ? (
        <Bar
          title={empty.length > 0 ? "질문이 없는 학년이 있습니다" : "질문을 모두 읽었으면 확정해 주세요"}
          note={note ?? (empty.length > 0 ? `${empty.map((each) => `${each.grade}학년`).join(", ")}에 질문을 적어 주세요.` : "확정한 나눔지만 인쇄할 수 있습니다.")}
        >
          <Button icon="check" disabled={busy || empty.length > 0} onClick={confirm}>
            확정
          </Button>
        </Bar>
      ) : (
        <Bar title="아직 확정하지 않은 나눔지입니다" note="교역자나 담임 선생님이 확정하면 인쇄할 수 있습니다." />
      )}
      {paper && <PrintPaper paper={paper} />}
    </>
  );
}

/** AI가 쓴 질문의 표시. 고치는 동안에도 바로 바뀐다. 종이에는 나오지 않는다. */
const Origin = ({ question: { text, draft } }: { question: Question }) =>
  draft !== null && (
    <span className="rounded-full bg-white px-2.5 text-base leading-7 font-medium whitespace-nowrap inset-ring inset-ring-rim phone:ml-8">
      {draft === text.trim() ? "AI 초안" : "AI 초안 수정함"}
    </span>
  );

/** 인쇄할 때만 보이는 종이. A4 한 쪽에 한 학년이고, 질문 사이의 빈 곳에 답을 적는다. */
const PrintPaper = ({ paper }: { paper: Paper }) =>
  createPortal(
    <article className="paper text-[14pt] leading-normal">
      {paper.pages.map((page) => (
        <section key={page.heading} className="flex min-h-[258mm] flex-col break-after-page last:break-after-auto">
          <header className="border-b-2 border-ink pb-3">
            <p className="flex justify-between text-[10.5pt] text-soft">
              <span>
                {paper.church} {paper.ministry}
              </span>
              <span>{koreanDate(paper.held_on)}</span>
            </p>
            <h1 className="mt-2 text-[22pt] leading-tight font-bold">{page.heading}</h1>
            <p className="mt-1 text-[14pt] font-semibold">{paper.title}</p>
            {paper.passage && <p>{paper.passage}</p>}
          </header>
          <ol className="flex flex-1 flex-col pt-4">
            {page.questions.map((question, at) => (
              <li key={at} className="flex flex-1 gap-3">
                <b className="shrink-0 font-bold">{at + 1}.</b>
                <span className="font-medium">{question}</span>
              </li>
            ))}
          </ol>
        </section>
      ))}
    </article>,
    document.body,
  );

/** 지운 나눔지는 되살릴 수 없으므로 확인을 받는다. */
function Remove({ id }: { id: string }) {
  const [asking, setAsking] = useState(false);
  return (
    <>
      <Button tone="text" icon="trash-2" className="font-normal text-soft" onClick={() => setAsking(true)}>
        삭제
      </Button>
      {asking && (
        <Confirm
          title="이 나눔지를 삭제할까요?"
          action="나눔지 삭제"
          onClose={() => setAsking(false)}
          onConfirm={async () => {
            await call("DELETE", `/lesson/sheets/${id}`);
            location.hash = LESSON;
          }}
        >
          <p>학년마다 적은 질문이 모두 지워집니다. 되살릴 수 없습니다.</p>
        </Confirm>
      )}
    </>
  );
}
