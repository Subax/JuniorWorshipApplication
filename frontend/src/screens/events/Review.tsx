import { useState } from "react";
import { call } from "../../api";
import { Bar, Button, Loaded, Notice, Problem, Section, useAttempt, useLoad, useToast } from "../../ui";
import type { Signup } from "./event";

type Question = "good" | "bad" | "next";
type Answers = Record<Question, string>;
export interface ReviewSheet {
  can_write: boolean;
  questions: Record<Question, string>;
  mine: Partial<Answers>;
  /** 쓴 사람은 나오지 않는다. */
  answers: { id: number; question: Question; text: string }[];
  /** 후기를 쓴 선생님의 수. */
  written: number;
}
/** 질문마다 떠올리기 쉬운 말. 누르면 글의 앞에 들어간다. */
const ASKED: Record<Question, { title: string; hint: string; starts: string[] }> = {
  good: { title: "좋았던 점은 무엇인가요?", hint: "예: 저녁 산책에서 처음 만난 아이들이 친해졌습니다.", starts: ["프로그램", "식사", "숙소", "안전", "선생님 협력"] },
  bad: { title: "아쉬웠던 점은 무엇인가요?", hint: "예: 버스가 20분 늦게 출발했습니다.", starts: ["시간표", "준비물", "식사", "이동", "안내"] },
  next: { title: "다음에는 무엇을 바꿀까요?", hint: "예: 출발 시각을 30분 당기면 좋겠습니다.", starts: ["더 일찍", "더 많이", "줄이기", "새로 하기", "그대로"] },
};
const ORDER: Question[] = ["good", "bad", "next"];

/** 후기. 한 화면에 질문 하나씩, 휴대폰에서 2분 안에 끝난다. */
export function Review({ signup }: { signup: Signup }) {
  const path = `/events/${signup.id}/review`;
  const [load, reload] = useLoad<ReviewSheet>(path);
  const [writing, setWriting] = useState(false);
  return (
    <Loaded load={load} retry={reload}>
      {(sheet) =>
        !sheet.can_write ? (
          <Notice icon="clock" title="후기는 행사가 끝난 다음 날부터 작성할 수 있습니다." />
        ) : writing || Object.keys(sheet.mine).length === 0 ? (
          <Write
            sheet={sheet}
            path={path}
            onDone={async () => {
              await reload();
              setWriting(false);
            }}
            onClose={writing ? () => setWriting(false) : undefined}
          />
        ) : (
          <Read sheet={sheet} onEdit={() => setWriting(true)} />
        )
      }
    </Loaded>
  );
}

function Write({ sheet, path, onDone, onClose }: { sheet: ReviewSheet; path: string; onDone: () => Promise<void>; onClose?: () => void }) {
  const [answers, setAnswers] = useState<Answers>({ good: "", bad: "", next: "", ...sheet.mine });
  const [at, setAt] = useState(0);
  const { busy, problem, attempt } = useAttempt();
  const toast = useToast();
  const question = ORDER[at]!;
  const { title, hint, starts } = ASKED[question];
  const text = answers[question];
  const last = at === ORDER.length - 1;
  const empty = Object.values(answers).every((answer) => !answer.trim());
  const write = (next: string) => setAnswers({ ...answers, [question]: next.slice(0, 500) });
  const send = () =>
    attempt(async () => {
      const { warning } = await call<ReviewSheet & { warning: string | null }>("PUT", path, answers);
      await onDone();
      toast({ text: warning ?? "후기를 등록했습니다. 감사합니다." });
    });
  return (
    <form
      className="flex flex-1 flex-col"
      onSubmit={(event) => {
        event.preventDefault();
        if (last) void send();
        else setAt(at + 1);
      }}
    >
      <div className="w-full max-w-160 flex-1 pb-2">
        <div role="img" aria-label={`질문 ${ORDER.length}개 중 ${at + 1}번째`} className="flex gap-1.5">
          {ORDER.map((each, number) => (
            <i key={each} className={`h-1.5 flex-1 rounded-full ${number <= at ? "bg-button" : "bg-line"}`} />
          ))}
        </div>
        <label className="mt-6 block">
          <span className="block text-[1.75rem] leading-tight font-bold tracking-tight">{title}</span>
          <textarea
            key={question}
            autoFocus
            rows={5}
            maxLength={500}
            placeholder={hint}
            className="field mt-4 text-lg leading-relaxed"
            value={text}
            onChange={(event) => write(event.target.value)}
          />
        </label>
        <div role="group" aria-label="첫 낱말 넣기" className="mt-3 flex flex-wrap gap-2">
          {starts.map((word) => (
            <button key={word} type="button" className="press min-h-11 rounded-full bg-leaf px-4 font-medium" onClick={() => write(text.trim() ? `${text.trimEnd()}\n${word}: ` : `${word}: `)}>
              {word}
            </button>
          ))}
        </div>
        <p className="mt-5 text-soft">아이 이름은 적지 않습니다. 다른 선생님에게는 누가 썼는지 보이지 않습니다.</p>
        <Problem>{problem}</Problem>
      </div>
      <Bar title={`질문 ${ORDER.length}개 중 ${at + 1}번째`} note={last && empty ? "한 가지 이상 적으면 등록할 수 있습니다." : "생각나지 않으면 비워 두고 넘어갑니다."}>
        {at > 0 ? (
          <Button tone="plain" onClick={() => setAt(at - 1)}>
            이전
          </Button>
        ) : (
          onClose && (
            <Button tone="plain" onClick={onClose}>
              취소
            </Button>
          )
        )}
        <Button type="submit" icon={last ? "check" : undefined} disabled={busy || (last && empty)}>
          {last ? "후기 등록" : text.trim() ? "다음 질문" : "질문 생략"}
        </Button>
      </Bar>
    </form>
  );
}

const Read = ({ sheet, onEdit }: { sheet: ReviewSheet; onEdit: () => void }) => (
  <>
    <div className="w-full max-w-184 flex-1 pb-2">
      <p className="mb-6 text-soft">선생님 {sheet.written}명이 작성했습니다. 이름은 나오지 않습니다.</p>
      {ORDER.map((question) => {
        const answers = sheet.answers.filter((answer) => answer.question === question);
        return (
          answers.length > 0 && (
            <Section key={question} title={sheet.questions[question]}>
              <ul className="divide-y divide-line border-y border-line">
                {answers.map((answer) => (
                  <li key={answer.id} className="py-3.5 text-lg leading-snug whitespace-pre-line">
                    {answer.text}
                  </li>
                ))}
              </ul>
            </Section>
          )
        );
      })}
    </div>
    <Bar title="후기를 남겨 주셔서 감사합니다" note="다음 행사를 준비하는 선생님이 읽습니다.">
      <Button tone="plain" icon="pencil" onClick={onEdit}>
        내 후기 수정
      </Button>
    </Bar>
  </>
);
