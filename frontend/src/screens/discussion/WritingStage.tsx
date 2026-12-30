import { useState } from "react";
import type { Me } from "../../api";
import { Icon, Mark } from "../../icons";
import { Bar, Button, useAction, useAttempt, useLoad, useToast } from "../../ui";
import { Layout, Panel } from "./parts";
import { type Card, type Change, type Talk, WRITE, useKept } from "./talk";
import { Composer, TextBox, Trouble } from "./writing";

/** 가린 카드는 이만큼만 그린다. 전체 수는 글로 알려 준다. */
const BACKS = 6;

/** 2단계. 내 카드만 보이고, 다른 사람은 몇 명이 마쳤는지만 보인다. */
export function WritingStage({ talk, me, change }: { talk: Talk; me: Me; change: Change }) {
  const [text, setText] = useKept(`${me.id}/${talk.id}/${WRITE}/card`, "");
  const { busy, run } = useAction();
  const toast = useToast();
  const add = async (written: string) => {
    const next = await change("POST", "/cards", { text: written });
    setText("");
    return next;
  };
  const finish = async () => {
    if (text.trim()) {
      const { warning } = await add(text.trim());
      // 이름일 수 있는 낱말을 고칠 수 있도록 완료하지 않고 둔다.
      if (warning) return;
    }
    const { stage } = await change("PUT", "/done", { done: true });
    if (stage === WRITE) toast({ text: "작성을 마쳤습니다.", undo: () => void run(reopen) });
  };
  const reopen = async () => void (await change("PUT", "/done", { done: false }));
  const remove = (card: Card) =>
    run(async () => {
      await change("DELETE", `/cards/${card.id}`);
      toast({ text: "카드를 삭제했습니다.", undo: () => void run(async () => void (await change("POST", "/cards", { text: card.text }))) });
    });

  const others = talk.hidden_cards;
  return (
    <Layout
      aside={
        <>
          <Perspective />
          <Progress talk={talk} />
        </>
      }
      dock={
        talk.i_am_done ? (
          <Bar title="작성을 마쳤습니다" note="모두 마치거나 시간이 끝나면 자동으로 다음 단계로 넘어갑니다.">
            <Button tone="plain" icon="pencil" disabled={busy} onClick={() => run(reopen)}>
              계속 작성
            </Button>
          </Bar>
        ) : (
          <Composer label="아이디어" placeholder="떠오르는 생각을 하나만 적어 주세요" value={text} onChange={setText} onSend={async (written) => void (await add(written))}>
            {(tools) => (
              <Button tone="plain" disabled={tools.busy} onClick={() => tools.attempt(finish)}>
                작성 완료
              </Button>
            )}
          </Composer>
        )
      }
    >
      <p className="mb-4 text-soft">
        카드 한 장에 생각 하나를 적습니다.
        {others > 0 ? ` 다른 선생님의 카드 ${others}장은 다음 단계까지 가려져 있습니다.` : " 다른 선생님의 카드는 다음 단계까지 가립니다."}
      </p>
      <ul className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,15rem),1fr))] gap-3">
        {talk.cards.map((card) => (
          <MyCard key={card.id} card={card} keep={`${me.id}/${talk.id}/${WRITE}/edit-${card.id}`} change={change} busy={busy} onRemove={() => remove(card)} />
        ))}
        {Array.from({ length: Math.min(others, BACKS) }, (_, at) => (
          <li
            key={at}
            aria-hidden
            className="grid min-h-32 place-items-center rounded-3xl bg-linear-to-br from-[color-mix(in_srgb,var(--color-main)_24%,#ffffb3)] to-main shadow-lift phone:hidden"
          >
            <Mark className="size-9" />
          </li>
        ))}
      </ul>
    </Layout>
  );
}

function MyCard({ card, keep, change, busy, onRemove }: { card: Card; keep: string; change: Change; busy: boolean; onRemove: () => void }) {
  /** 고치는 중이 아니면 null. */
  const [text, setText] = useKept<string | null>(keep, null);
  const { busy: saving, problem, attempt } = useAttempt();
  const save = () =>
    text?.trim() &&
    void attempt(async () => {
      await change("PUT", `/cards/${card.id}`, { text: text.trim() });
      setText(null);
    });
  return (
    <li className="flex min-h-32 flex-col rounded-3xl bg-paper p-4 inset-ring-2 inset-ring-main">
      {text === null ? (
        <p className="flex-1 px-1 text-lg leading-snug">{card.text}</p>
      ) : (
        <TextBox aria-label="카드 수정" autoFocus readOnly={saving} className="field flex-1" value={text} onChange={(event) => setText(event.target.value)} onEnter={save} />
      )}
      <Trouble>{text !== null ? problem : null}</Trouble>
      <div className="mt-2 flex items-center gap-1">
        {text === null ? (
          <>
            <span className="mr-auto pl-1 text-soft">내 카드</span>
            <Button tone="text" disabled={busy} onClick={() => setText(card.text)}>
              수정
            </Button>
            <Button tone="text" disabled={busy} onClick={onRemove}>
              삭제
            </Button>
          </>
        ) : (
          <>
            <Button tone="text" className="ml-auto" disabled={saving} onClick={() => setText(null)}>
              취소
            </Button>
            <Button tone="plain" disabled={saving || !text.trim()} onClick={save}>
              저장
            </Button>
          </>
        )}
      </div>
    </li>
  );
}

const Progress = ({ talk }: { talk: Talk }) => (
  <Panel icon="users-round" title="함께하는 사람">
    <p>
      {talk.people}명 중 <b className="font-bold">{talk.done}명</b>이 작성을 마쳤습니다.
    </p>
    <span aria-hidden className="mt-3 block h-2.5 overflow-hidden rounded-full bg-leaf">
      <span className="block h-full rounded-full bg-main" style={{ width: `${(talk.done / Math.max(talk.people, 1)) * 100}%` }} />
    </span>
  </Panel>
);

interface PerspectiveCard {
  name: string;
  question: string;
}

/** 생각이 멈췄을 때 보는 질문. 내용은 설정의 '토론 관점 카드'에서 고친다. */
function Perspective() {
  const [load] = useLoad<PerspectiveCard[]>("/discussions/perspectives");
  const [at, setAt] = useState(() => Math.floor(Math.random() * 1000));
  if (load.state === "failed") return <p className="text-soft">{load.message}</p>;
  if (load.state === "loading") return null;
  const card = load.data[at % load.data.length]!;
  return (
    <section aria-live="polite" className="rounded-3xl bg-linear-to-br from-[color-mix(in_srgb,var(--color-main)_12%,#ffffd9)] to-leaf-deep p-5">
      <h2 className="flex items-center gap-2 font-medium">
        <Icon name="dice-5" />
        관점 카드: {card.name}
      </h2>
      <p key={at} className="rise mt-1.5 text-xl leading-snug font-bold">
        {card.question}
      </p>
      {load.data.length > 1 && (
        <Button tone="text" icon="shuffle" className="mt-3 bg-white/80" onClick={() => setAt(at + 1 + Math.floor(Math.random() * (load.data.length - 1)))}>
          카드 교체
        </Button>
      )}
    </section>
  );
}
