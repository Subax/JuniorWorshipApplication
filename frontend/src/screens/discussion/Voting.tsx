import { type ReactNode, useState } from "react";
import type { Me } from "../../api";
import { Icon } from "../../icons";
import { Actions, Bar, Button, Confirm, Dialog, Pill, useAction, useAttempt, useToast } from "../../ui";
import { BundleAdvice, ViewAdvice } from "./Advice";
import { Axes } from "./Axes";
import { kidsPollFor } from "./KidsPoll";
import { Layout, Replies } from "./parts";
import { type Change, type Idea, type Talk, VOTE, cardsOf, nameOf, useKept } from "./talk";
import { TextBox, Trouble } from "./writing";

const VOTES = 3;
type View = "vote" | "bundle" | "axes";

interface Props {
  talk: Talk;
  me: Me;
  change: Change;
}

/** 4단계. 비슷한 카드를 묶고 세 표를 쓴 뒤, 마감하면 걱정 카드를 쓰고 결정한다. */
export function Voting({ talk, me, change }: Props) {
  const [view, setView] = useState<View>("vote");
  const now = talk.voting_closed && view === "bundle" ? "vote" : view;
  const views: { view: View; name: string }[] = [
    { view: "vote", name: talk.voting_closed ? "투표 결과" : "투표" },
    ...(talk.voting_closed ? [] : [{ view: "bundle" as const, name: "카드 묶음" }]),
    { view: "axes", name: "두 축 배치" },
  ];
  const tabs = (
    <div role="group" aria-label="보기" className="mb-4 flex flex-wrap gap-2">
      {views.map((each) => (
        <Pill key={each.view} pressed={each.view === now} onClick={() => setView(each.view)}>
          {each.name}
        </Pill>
      ))}
    </div>
  );
  const aside = kidsPollFor(talk, change);
  if (now === "axes")
    return (
      <Layout aside={aside}>
        {tabs}
        <Axes talk={talk} change={change} />
      </Layout>
    );
  if (now === "bundle") return <Bundling talk={talk} change={change} tabs={tabs} />;
  if (talk.voting_closed) return <Results talk={talk} me={me} change={change} tabs={tabs} aside={aside} />;
  return <Votes talk={talk} change={change} tabs={tabs} aside={aside} />;
}

/** 안에 든 카드와 의견. */
function Texts({ talk, idea }: { talk: Talk; idea: Idea }) {
  return cardsOf(talk, idea).map((card) => (
    <div key={card.id} className="mt-3 first:mt-0">
      <p className="text-lg leading-snug font-semibold">{card.text}</p>
      <Replies list={card.replies} />
    </div>
  ));
}

const GRID = "grid grid-cols-[repeat(auto-fill,minmax(min(100%,19rem),1fr))] gap-3";

function Votes({ talk, change, tabs, aside }: { talk: Talk; change: Change; tabs: ReactNode; aside: ReactNode }) {
  const { busy, run } = useAction();
  const toast = useToast();
  const [closing, setClosing] = useState(false);
  const mine = talk.ideas.filter((idea) => idea.my_vote).map((idea) => idea.id);
  const vote = (idea: Idea) => {
    if (!idea.my_vote && talk.votes_left === 0) return toast({ text: "세 표를 모두 썼습니다. 다른 표를 먼저 취소해 주세요." });
    void run(async () => void (await change("PUT", "/votes", { ideas: idea.my_vote ? mine.filter((id) => id !== idea.id) : [...mine, idea.id] })));
  };
  return (
    <Layout
      aside={aside}
      dock={
        <Bar
          title={talk.votes_left === 0 ? "세 표를 모두 투표했습니다" : `남은 표 ${talk.votes_left}장`}
          note={talk.leads ? "모두 투표했는지 물어본 뒤 마감해 주세요." : "누르면 바로 저장됩니다. 마감하면 결과가 나옵니다."}
        >
          {talk.leads && <Button onClick={() => setClosing(true)}>투표 마감</Button>}
        </Bar>
      }
    >
      {tabs}
      <p className="mb-4 text-soft">마음에 드는 아이디어를 {VOTES}개까지 고릅니다. 다른 사람의 표는 마감할 때까지 보이지 않습니다.</p>
      <ul className={GRID}>
        {talk.ideas.map((idea) => (
          <li key={idea.id} className={`card flex flex-col p-5 ${idea.my_vote ? "bg-paper shadow-[0_0_0_2px_var(--color-button)]" : ""}`}>
            <div className="flex-1">
              <Texts talk={talk} idea={idea} />
            </div>
            <Pill
              pressed={idea.my_vote}
              aria-label={`${nameOf(talk, idea)} 투표`}
              className="mt-4 justify-center font-semibold"
              disabled={busy}
              onClick={() => vote(idea)}
            >
              <Icon name={idea.my_vote ? "check" : "star"} className="size-4.5 text-button" />
              {idea.my_vote ? "내 표" : "투표"}
            </Pill>
          </li>
        ))}
      </ul>
      <ViewAdvice talk={talk} />
      {closing && (
        <Confirm
          title="투표를 마감할까요?"
          action="투표 마감"
          onClose={() => setClosing(false)}
          onConfirm={async () => {
            await change("POST", "/votes/close");
            setClosing(false);
          }}
        >
          <p>마감하면 결과가 모두에게 보입니다. 다시 투표할 수 없고 카드 묶음도 바꿀 수 없습니다.</p>
        </Confirm>
      )}
    </Layout>
  );
}

function Bundling({ talk, change, tabs }: { talk: Talk; change: Change; tabs: ReactNode }) {
  const [picked, setPicked] = useState<string[]>([]);
  const { busy, run } = useAction();
  const toast = useToast();
  const chosen = talk.ideas.filter((idea) => picked.includes(idea.id));
  const put = (groups: string[][]) =>
    run(async () => {
      for (const cards of groups) await change("POST", "/bundle", { cards });
    });
  const bundle = () =>
    run(async () => {
      await change("POST", "/bundle", { cards: chosen.flatMap((idea) => idea.cards) });
      setPicked([]);
      toast({ text: "비슷한 카드를 묶었습니다.", undo: () => void put(chosen.map((idea) => idea.cards)) });
    });
  const applyAdvice = (cards: string[], before: Idea[]) =>
    run(async () => {
      await change("POST", "/bundle", { cards });
      setPicked([]);
      toast({ text: "제안한 묶음을 적용했습니다.", undo: () => void put(before.map((idea) => idea.cards)) });
    });
  const split = (idea: Idea) =>
    run(async () => {
      for (const card of idea.cards.slice(1)) await change("POST", "/bundle", { cards: [card] });
      toast({ text: "묶음을 풀었습니다.", undo: () => void put([idea.cards]) });
    });
  return (
    <Layout
      dock={
        <Bar title={chosen.length === 0 ? "비슷한 카드를 두 장 이상 선택해 주세요" : `${chosen.length}개 선택`} note="묶은 카드는 투표할 때 하나로 셉니다.">
          <Button disabled={busy || chosen.length < 2} onClick={bundle}>
            묶음 생성
          </Button>
        </Bar>
      }
    >
      {tabs}
      <BundleAdvice talk={talk} busy={busy} onApply={applyAdvice} />
      <ul className={GRID}>
        {talk.ideas.map((idea) => {
          const on = picked.includes(idea.id);
          return (
            <li key={idea.id} className={`card flex flex-col p-2 ${on ? "bg-paper shadow-[0_0_0_2px_var(--color-button)]" : ""}`}>
              <label className="flex min-h-14 flex-1 items-start gap-3 rounded-2xl p-3">
                <input
                  type="checkbox"
                  className="mt-0.5 size-6 shrink-0 accent-button"
                  checked={on}
                  onChange={() => setPicked(on ? picked.filter((id) => id !== idea.id) : [...picked, idea.id])}
                />
                <span className="space-y-2">
                  {cardsOf(talk, idea).map((card) => (
                    <span key={card.id} className="block leading-snug font-semibold">
                      {card.text}
                    </span>
                  ))}
                </span>
              </label>
              {idea.cards.length > 1 && (
                <Button tone="text" className="self-end" disabled={busy} onClick={() => split(idea)}>
                  묶음 해제
                </Button>
              )}
            </li>
          );
        })}
      </ul>
    </Layout>
  );
}

function Results({ talk, me, change, tabs, aside }: Props & { tabs: ReactNode; aside: ReactNode }) {
  const [worrying, setWorrying] = useState<Idea | null>(null);
  const [deciding, setDeciding] = useState(false);
  const toast = useToast();
  const top = talk.ideas.filter((idea) => idea.top);
  const rest = talk.ideas.filter((idea) => !idea.top);
  return (
    <Layout
      aside={aside}
      dock={
        talk.decides ? (
          <Bar title="이제 하나를 골라 주세요" note="표와 다르게 골라도 됩니다. 이유가 기록에 남습니다.">
            <Button onClick={() => setDeciding(true)}>아이디어 결정</Button>
          </Bar>
        ) : (
          <Bar title="결정할 선생님이 아이디어를 고르고 있습니다" note="그동안 걱정되는 점을 걱정 카드에 적어 주세요." />
        )
      }
    >
      {tabs}
      {top.length > 0 && <p className="mb-4 text-soft">표를 많이 받은 아이디어에 걱정 카드를 씁니다. 결정하기 전에 약한 부분을 찾습니다.</p>}
      <ol className="space-y-3">
        {top.map((idea) => (
          <li key={idea.id} className="card p-5">
            <div className="flex items-start gap-4">
              <div className="min-w-0 flex-1">
                <Texts talk={talk} idea={idea} />
              </div>
              <Tally idea={idea} />
            </div>
            <Worries list={idea.worries} />
            <Button tone="plain" icon="plus" className="mt-4" onClick={() => setWorrying(idea)}>
              걱정 카드
            </Button>
          </li>
        ))}
      </ol>
      {rest.length > 0 && (
        <ul className={`divide-y divide-line border-y border-line ${top.length > 0 ? "mt-5" : ""}`}>
          {rest.map((idea) => (
            <li key={idea.id} className="flex items-start gap-4 px-1 py-3">
              <div className="min-w-0 flex-1">
                <Texts talk={talk} idea={idea} />
              </div>
              <Tally idea={idea} />
            </li>
          ))}
        </ul>
      )}
      {worrying && (
        <Dialog title="걱정 카드" onClose={() => setWorrying(null)}>
          <Worry
            name={nameOf(talk, worrying)}
            keep={`${me.id}/${talk.id}/${VOTE}/worry-${worrying.id}`}
            onClose={() => setWorrying(null)}
            onSend={async (text) => {
              await change("POST", `/ideas/${worrying.id}/worries`, { text });
              setWorrying(null);
              toast({ text: "걱정 카드를 등록했습니다." });
            }}
          />
        </Dialog>
      )}
      {deciding && (
        <Dialog title="아이디어 결정" onClose={() => setDeciding(false)}>
          <Decide talk={talk} keep={`${me.id}/${talk.id}/${VOTE}/reason`} change={change} onClose={() => setDeciding(false)} />
        </Dialog>
      )}
    </Layout>
  );
}

const Tally = ({ idea }: { idea: Idea }) => (
  <span className={`shrink-0 rounded-full px-3 py-0.5 font-bold ${idea.votes ? "bg-leaf-deep" : "bg-paper text-soft"}`}>{idea.votes}표</span>
);

export const Worries = ({ list }: { list: string[] }) =>
  list.length > 0 && (
    <div className="mt-4 rounded-2xl bg-paper px-4 py-3">
      <h3 className="font-semibold">실패한다면 이유는</h3>
      <ul className="mt-1 list-disc space-y-1 pl-5 leading-snug marker:text-button">
        {list.map((worry, index) => (
          <li key={index}>{worry}</li>
        ))}
      </ul>
    </div>
  );

function Worry({ name, keep, onSend, onClose }: { name: string; keep: string; onSend: (text: string) => Promise<void>; onClose: () => void }) {
  const [text, setText] = useKept(keep, "");
  const { busy, problem, submit } = useAttempt();
  return (
    <form
      onSubmit={submit(async () => {
        await onSend(text.trim());
        setText("");
      })}
    >
      <p className="text-soft">{name}</p>
      <label className="mt-3 block">
        <span className="font-semibold">이 계획이 실패했다면 이유는 무엇일까요?</span>
        <TextBox autoFocus required rows={2} className="field mt-1 min-h-20" value={text} onChange={(event) => setText(event.target.value)} />
      </label>
      <p className="mt-1 text-soft">누가 썼는지는 보이지 않습니다. 등록한 뒤에는 고칠 수 없습니다.</p>
      <div className="mt-2">
        <Trouble>{problem}</Trouble>
      </div>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" disabled={busy || !text.trim()}>
          등록
        </Button>
      </Actions>
    </form>
  );
}

function Decide({ talk, keep, change, onClose }: { talk: Talk; keep: string; change: Change; onClose: () => void }) {
  const [chosen, setChosen] = useState<string | null>(null);
  const [reason, setReason] = useKept(keep, "");
  const { busy, problem, submit } = useAttempt();
  const most = Math.max(...talk.ideas.map((idea) => idea.votes ?? 0));
  const votes = talk.ideas.find((idea) => idea.id === chosen)?.votes ?? most;
  return (
    <form
      onSubmit={submit(async () => {
        await change("POST", "/decision", { idea: chosen, reason: reason.trim() });
        setReason("");
      })}
    >
      <fieldset>
        <legend className="font-semibold">해 볼 아이디어</legend>
        <div className="mt-1 divide-y divide-line border-y border-line">
          {talk.ideas.map((idea) => (
            <label key={idea.id} className="flex min-h-13 items-center gap-3 py-2 leading-snug has-checked:font-semibold">
              <input type="radio" name="idea" required className="size-6 shrink-0 accent-button" checked={chosen === idea.id} onChange={() => setChosen(idea.id)} />
              <span className="flex-1">{nameOf(talk, idea)}</span>
              <span className="shrink-0 text-soft">{idea.votes}표</span>
            </label>
          ))}
        </div>
      </fieldset>
      <label className="mt-5 block">
        <span className="font-semibold">고른 이유 한 줄</span>
        <TextBox required className="field mt-1" value={reason} onChange={(event) => setReason(event.target.value)} />
      </label>
      <p className="mt-1 text-soft">
        {votes < most ? "표를 가장 많이 받은 아이디어와 다른 결정입니다. 이유를 자세히 적어 주세요. " : ""}
        등록한 뒤에는 바꿀 수 없습니다.
      </p>
      <div className="mt-2">
        <Trouble>{problem}</Trouble>
      </div>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" disabled={busy || chosen === null || !reason.trim()}>
          결정 등록
        </Button>
      </Actions>
    </form>
  );
}
