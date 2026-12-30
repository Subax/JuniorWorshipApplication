import { useState } from "react";
import type { Me } from "../../api";
import { Bar, Button, Section, useAction, useAttempt } from "../../ui";
import { Layout, Replies } from "./parts";
import { type Card, type Change, REPLY, type Talk, useKept } from "./talk";
import { Composer, TextBox, Trouble } from "./writing";

const mineIn = (card: Card) => card.replies.find((reply) => reply.mine);

/** 3단계. 배달된 다른 사람의 카드를 한 장씩 보고 생각을 덧붙인다. */
export function Replying({ talk, me, change }: { talk: Talk; me: Me; change: Change }) {
  const { busy, run } = useAction();
  /** 더 받으려고 했지만 남은 카드가 없었다. */
  const [empty, setEmpty] = useState(false);
  const keep = `${me.id}/${talk.id}/${REPLY}`;
  const delivered = talk.cards.filter((card) => !card.mine);
  const written = delivered.filter(mineIn);
  const [now] = delivered.filter((card) => !mineIn(card));
  const answered = talk.cards.filter((card) => card.mine && card.replies.length > 0);
  const draw = () =>
    run(async () => {
      const next = await change("POST", "/draw");
      setEmpty(next.stage === REPLY && !next.cards.some((card) => !card.mine && !mineIn(card)));
    });

  if (now)
    return (
      <Layout dock={<ReplyBox key={now.id} card={now} keep={keep} change={change} />}>
        <p className="mb-3 text-soft">
          받은 카드 {delivered.length}장 중 {written.length + 1}번째입니다. 누가 썼는지는 보이지 않습니다.
        </p>
        <article key={now.id} className="rise rounded-3xl bg-paper p-6 inset-ring-2 inset-ring-main phone:p-5">
          <p className="text-2xl leading-snug font-bold tracking-tight phone:text-xl">{now.text}</p>
          <Replies list={now.replies} />
        </article>
        <p className="mt-3 text-soft">좋은 점, 더 쉽게 하는 방법, 함께 하면 좋은 것을 짧게 적어 주세요.</p>
      </Layout>
    );

  const first = delivered.length === 0;
  return (
    <Layout
      dock={
        <Bar
          title={empty ? "지금은 받을 카드가 없습니다" : first ? "다른 선생님의 카드가 기다리고 있습니다" : "받은 카드에 의견을 모두 남겼습니다"}
          note={empty ? "모두 마치면 다음 단계로 넘어갑니다." : first ? "한 번에 두 장까지 받습니다." : "시간이 남으면 의견이 없는 카드를 더 받을 수 있습니다."}
        >
          {first ? (
            <Button disabled={busy} onClick={draw}>
              카드 배달
            </Button>
          ) : (
            <Button tone="plain" disabled={busy} onClick={draw}>
              카드 추가 배달
            </Button>
          )}
        </Bar>
      }
    >
      {first ? (
        <p>다른 선생님의 카드를 받아 생각을 덧붙이는 단계입니다. 적게 읽힌 카드가 먼저 배달됩니다.</p>
      ) : (
        <Section title="내가 남긴 의견">
          <ul className="divide-y divide-line border-y border-line">
            {written.map((card) => (
              <Written key={card.id} card={card} keep={keep} change={change} />
            ))}
          </ul>
        </Section>
      )}
      {answered.length > 0 && (
        <Section title="내 카드에 달린 의견">
          <ul className="divide-y divide-line border-y border-line">
            {answered.map((card) => (
              <li key={card.id} className="py-3">
                <p className="font-semibold">{card.text}</p>
                <Replies list={card.replies} />
              </li>
            ))}
          </ul>
        </Section>
      )}
    </Layout>
  );
}

function ReplyBox({ card, keep, change }: { card: Card; keep: string; change: Change }) {
  const [text, setText] = useKept(`${keep}/reply-${card.id}`, "");
  return (
    <Composer
      label="의견"
      placeholder="이 생각에 덧붙일 의견을 적어 주세요"
      value={text}
      onChange={setText}
      onSend={async (written) => {
        await change("PUT", `/cards/${card.id}/reply`, { text: written });
        setText("");
      }}
    />
  );
}

/** 이미 남긴 의견. 단계가 끝나기 전에는 고칠 수 있다. */
function Written({ card, keep, change }: { card: Card; keep: string; change: Change }) {
  const mine = mineIn(card)!.text;
  const [text, setText] = useKept<string | null>(`${keep}/edit-${card.id}`, null);
  const { busy, problem, attempt } = useAttempt();
  const save = () =>
    text?.trim() &&
    void attempt(async () => {
      await change("PUT", `/cards/${card.id}/reply`, { text: text.trim() });
      setText(null);
    });
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-2 py-3">
      <div className="min-w-48 flex-1 leading-snug">
        <p className="text-soft">{card.text}</p>
        {text === null ? (
          <p className="font-semibold">{mine}</p>
        ) : (
          <TextBox aria-label="의견 수정" autoFocus readOnly={busy} className="field mt-1" value={text} onChange={(event) => setText(event.target.value)} onEnter={save} />
        )}
      </div>
      {text === null ? (
        <Button tone="text" onClick={() => setText(mine)}>
          수정
        </Button>
      ) : (
        <span className="flex gap-1">
          <Button tone="text" disabled={busy} onClick={() => setText(null)}>
            취소
          </Button>
          <Button tone="plain" disabled={busy || !text.trim()} onClick={save}>
            저장
          </Button>
        </span>
      )}
      <Trouble>{text === null ? null : problem}</Trouble>
    </li>
  );
}
