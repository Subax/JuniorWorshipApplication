import { type ReactNode, useState } from "react";
import type { Me } from "../../api";
import { Stage } from "../../Stage";
import { Icon } from "../../icons";
import { Bar, LinkButton, Loaded, Section, useLoad, usePolling } from "../../ui";
import { NewQuestion } from "./Question";
import { TalkScreen } from "./TalkScreen";
import { ASK, MODES, type Mode, RESULTS, type Result, STAGE_NAMES, leftText } from "./talk";

interface Row {
  id: number;
  question: string;
  mode: Mode;
  stage: number;
  due_at: string | null;
  finished: boolean;
  result: Result | null;
  cards: number;
  people: number;
}
const LIST_MS = 10_000;

/** 토론 목록, 새 토론, 토론 한 건. */
export function DiscussionsScreen({ me, open, tabs }: { me: Me; open?: string; tabs: ReactNode }) {
  /** 등록하자마자 받은 안내. 그 토론을 열었을 때 이어서 보여 준다. */
  const [warning, setWarning] = useState<string | null>(null);
  if (open === undefined)
    return (
      <Stage title="토론" tabs={tabs} scrollKey="list">
        <List />
      </Stage>
    );
  if (open === "new")
    return (
      <Stage title="새 토론" back="#/discussions" scrollKey="new">
        <NewQuestion
          me={me}
          onAdded={(talk, warned) => {
            setWarning(warned);
            location.hash = `#/discussions/${talk.id}`;
          }}
        />
      </Stage>
    );
  return <TalkScreen key={open} id={open} me={me} warning={warning} onWarning={setWarning} />;
}

function List() {
  const [load, reload] = useLoad<Row[]>("/discussions");
  usePolling(reload, LIST_MS);
  return (
    <Loaded load={load} retry={reload}>
      {(rows) => {
        const going = rows.filter((row) => !row.finished);
        const past = rows.filter((row) => row.finished);
        return (
          <>
            <div className="max-w-208 pb-2">
              {rows.length === 0 && <Welcome />}
              {going.length > 0 && (
                <Section title="진행 중인 토론" icon="lightbulb">
                  <Rows rows={going} />
                </Section>
              )}
              {past.length > 0 && (
                <Section title="결과 기록" icon="history">
                  <Rows rows={past} />
                </Section>
              )}
            </div>
            <Bar title="함께 정할 일이 있나요?" note="질문 한 개로 시작해서 해 볼 일 한 개로 끝납니다.">
              <LinkButton tone="solid" icon="plus" href="#/discussions/new">
                새 토론
              </LinkButton>
            </Bar>
          </>
        );
      }}
    </Loaded>
  );
}

const STAGE_NOTES = [
  "질문 한 개와 결정할 사람을 정합니다.",
  "각자 떠오르는 생각을 적습니다. 다른 사람의 카드는 가립니다.",
  "다른 사람의 카드를 받아 생각을 덧붙입니다.",
  "한 사람이 세 표씩 투표하고, 결정할 사람이 하나를 고릅니다.",
  "해 볼 일, 맡을 사람, 날짜를 정합니다.",
];

const Welcome = () => (
  <Section title="다섯 단계로 진행합니다" icon="lightbulb">
    <ol className="divide-y divide-line border-y border-line">
      {STAGE_NAMES.map((name, at) => (
        <li key={name} className="flex items-baseline gap-3 py-3 leading-snug">
          <span className="w-5 shrink-0 font-bold text-button tabular-nums">{at + 1}</span>
          <span>
            <b className="font-semibold">{name}</b>
            <span className="block text-soft">{STAGE_NOTES[at]}</span>
          </span>
        </li>
      ))}
    </ol>
  </Section>
);

const Rows = ({ rows }: { rows: Row[] }) => (
  <ul className="divide-y divide-line border-y border-line">
    {rows.map((row) => (
      <li key={row.id}>
        <a href={`#/discussions/${row.id}`} className="flex min-h-18 items-center gap-3 rounded-xl px-2 py-3 leading-snug hover:bg-paper">
          <span className="min-w-0 flex-1">
            <span className="block text-lg leading-snug font-semibold">{row.question}</span>
            <span className="mt-0.5 block text-soft">{noteOf(row)}</span>
          </span>
          <Icon name="chevron-right" className="size-5.5 text-edge" />
        </a>
      </li>
    ))}
  </ul>
);

function noteOf(row: Row): string {
  const mode = MODES.find((each) => each.value === row.mode)!.label;
  if (row.finished) return row.result ? `해 본 결과: ${RESULTS.find((each) => each.value === row.result)!.label}` : "결과 등록 전";
  if (row.stage === ASK) return `시작 전, ${mode}`;
  const left = row.due_at ? `, ${leftText(Date.parse(row.due_at) - Date.now())}` : "";
  return `${row.stage}단계 ${STAGE_NAMES[row.stage - 1]}${left}, ${row.people}명, 카드 ${row.cards}장`;
}
