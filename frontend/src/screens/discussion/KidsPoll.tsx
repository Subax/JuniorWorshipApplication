import { useState } from "react";
import { Actions, Button, Confirm, Dialog, useAttempt } from "../../ui";
import { Panel } from "./parts";
import { type Change, type PollOption, type Talk, nameOf } from "./talk";
import { Trouble } from "./writing";

const PICTURES = ["⭐", "🌈", "🎁", "🎵", "🎨", "⚽", "🎲", "🎬", "📖", "🔦", "🧩", "🎤", "🍕", "🍦", "🍪", "🤝", "💌", "🏃", "🪁", "🌳", "🐶", "🎪", "🙏", "😊"];
const MOST = 20;

/** 진행하는 사람이 준비하고, 결과는 모두 본다. */
export const kidsPollFor = (talk: Talk, change: Change) => (talk.leads || talk.poll) && <KidsPoll talk={talk} change={change} />;

/** 아이들의 선택. 태블릿 첫 화면에 그림 세 개를 띄우고 누른 수만 센다. */
function KidsPoll({ talk, change }: { talk: Talk; change: Change }) {
  const [asking, setAsking] = useState<"options" | "close" | null>(null);
  const { poll } = talk;
  const total = poll?.counts.reduce((sum, count) => sum + count, 0) ?? 0;
  const done = () => setAsking(null);
  return (
    <Panel icon="tablet" title="아이들의 선택">
      {poll ? (
        <>
          <p className="text-soft">{poll.open ? "태블릿 첫 화면에 표시하고 있습니다." : "마감했습니다."} 이름은 저장하지 않습니다.</p>
          <ul className="mt-3 space-y-3">
            {poll.options.map((option, at) => (
              <li key={at}>
                <span className="flex items-center gap-2 leading-snug">
                  <span aria-hidden className="text-2xl">
                    {option.emoji}
                  </span>
                  <span className="flex-1 font-semibold">{option.label}</span>
                  <span className="font-bold tabular-nums">{poll.counts[at]}명</span>
                </span>
                <span aria-hidden className="mt-1 block h-2 overflow-hidden rounded-full bg-leaf">
                  <span className="block h-full rounded-full bg-main" style={{ width: `${total ? (poll.counts[at]! / total) * 100 : 0}%` }} />
                </span>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p className="text-soft">후보 세 개를 태블릿에 그림으로 띄우고 아이들이 고르게 합니다.</p>
      )}
      {talk.leads && (
        <Button tone="plain" className="mt-4 w-full" onClick={() => setAsking(poll?.open ? "close" : "options")}>
          {poll?.open ? "선택 마감" : poll ? "다시 표시" : "후보 선택"}
        </Button>
      )}
      {asking === "options" && (
        <Dialog title="아이들의 선택" onClose={done}>
          <Options
            first={poll?.options ?? suggest(talk)}
            again={total}
            onClose={done}
            onOpen={async (options) => {
              await change("PUT", "/poll", { options });
              done();
            }}
          />
        </Dialog>
      )}
      {asking === "close" && (
        <Confirm
          title="아이들의 선택을 마감할까요?"
          action="선택 마감"
          onClose={done}
          onConfirm={async () => {
            await change("POST", "/poll/close");
            done();
          }}
        >
          <p>태블릿이 원래 첫 화면으로 돌아갑니다. 다시 표시하면 수를 처음부터 셉니다.</p>
        </Confirm>
      )}
    </Panel>
  );
}

/** 앞에 있는 안 세 개. 마감한 뒤에는 표를 많이 받은 순서다. */
const suggest = (talk: Talk): PollOption[] =>
  [0, 1, 2].map((at) => ({ emoji: PICTURES[at]!, label: talk.ideas[at] ? nameOf(talk, { ...talk.ideas[at], cards: talk.ideas[at].cards.slice(0, 1) }).slice(0, MOST) : "" }));

function Options({
  first,
  again,
  onOpen,
  onClose,
}: {
  first: PollOption[];
  /** 지난번에 누른 아이들의 수. 다시 표시하면 지워진다. */
  again: number;
  onOpen: (options: PollOption[]) => Promise<void>;
  onClose: () => void;
}) {
  const [options, setOptions] = useState(first);
  /** 그림을 고르는 줄. */
  const [row, setRow] = useState(0);
  const { busy, problem, submit } = useAttempt();
  const put = (at: number, next: Partial<PollOption>) => setOptions(options.map((option, index) => (index === at ? { ...option, ...next } : option)));
  return (
    <form onSubmit={submit(() => onOpen(options.map((option) => ({ ...option, label: option.label.trim() }))))}>
      <p className="text-soft">아이들이 읽기 쉽게 짧게 적고 어울리는 그림을 고릅니다.</p>
      <ul className="mt-3 space-y-2">
        {options.map((option, at) => (
          <li key={at} className="flex items-center gap-2">
            <button
              type="button"
              aria-label={`후보 ${at + 1}의 그림`}
              aria-pressed={row === at}
              className="press grid size-13 shrink-0 place-items-center rounded-2xl text-3xl leading-none inset-ring inset-ring-rim aria-pressed:bg-leaf-deep aria-pressed:inset-ring-2 aria-pressed:inset-ring-button"
              onClick={() => setRow(at)}
            >
              {option.emoji}
            </button>
            <input
              aria-label={`후보 ${at + 1}의 이름`}
              required
              maxLength={MOST}
              className="field"
              value={option.label}
              onFocus={() => setRow(at)}
              onChange={(event) => put(at, { label: event.target.value })}
            />
          </li>
        ))}
      </ul>
      <div role="group" aria-label={`후보 ${row + 1}의 그림 선택`} className="mt-3 grid grid-cols-[repeat(auto-fill,minmax(2.75rem,1fr))] gap-1 rounded-2xl bg-paper p-2">
        {PICTURES.map((emoji) => (
          <button
            key={emoji}
            type="button"
            aria-label={`그림 ${emoji}`}
            aria-pressed={options[row]!.emoji === emoji}
            className="press grid min-h-11 place-items-center rounded-xl text-2xl leading-none aria-pressed:bg-leaf-deep"
            onClick={() => put(row, { emoji })}
          >
            {emoji}
          </button>
        ))}
      </div>
      {again > 0 && <p className="mt-3 rounded-2xl bg-sun px-4 py-2.5 leading-snug font-medium text-sun-ink">지난번에 아이들이 고른 {again}명의 기록이 지워집니다.</p>}
      <div className="mt-3">
        <Trouble>{problem}</Trouble>
      </div>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" icon="tablet" disabled={busy || options.some((option) => !option.label.trim())}>
          태블릿 표시
        </Button>
      </Actions>
    </form>
  );
}
