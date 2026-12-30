import { type ReactNode, useState } from "react";
import type { Me } from "../../api";
import { Icon } from "../../icons";
import { Bar, Button, Choices, LinkButton, Section, koreanDate, useAttempt, useToast } from "../../ui";
import { WikiSummary } from "./Advice";
import { kidsPollFor } from "./KidsPoll";
import { Decision, PlanForm } from "./Planning";
import { Worries } from "./Voting";
import { Layout, Replies } from "./parts";
import { type Change, RESULTS, type Result, type Talk, cardsOf, useKept } from "./talk";
import { TextBox, Trouble } from "./writing";

const MOST_NOTE = 500;

interface Props {
  talk: Talk;
  me: Me;
  change: Change;
}

/** 끝난 토론의 기록. 해 볼 일을 마치면 여기에서 돌아본다. */
export function TalkRecord({ talk, me, change }: Props) {
  const [editing, setEditing] = useState<"plan" | "review" | null>(null);
  const plan = talk.plan!;
  const { title, owner_id, due_on, look_for } = plan;
  if (editing === "plan") return <PlanForm talk={talk} me={me} change={change} first={{ title, owner_id, due_on, look_for }} onClose={() => setEditing(null)} />;

  const reviewing = plan.result === null || editing === "review";
  return (
    <Review key={`${reviewing}`} talk={talk} me={me} change={change} open={reviewing} onClose={() => setEditing(null)}>
      {(review) => (
        <>
          <Section
            title="해 볼 일"
            icon="flag"
            action={
              plan.result === null && (
                <Button tone="text" icon="pencil" onClick={() => setEditing("plan")}>
                  계획 수정
                </Button>
              )
            }
          >
            <div className="card p-5">
              <p className="text-xl leading-snug font-bold">{title}</p>
              <dl className="mt-3 grid grid-cols-[6rem_minmax(0,1fr)] gap-x-3 gap-y-1.5">
                <dt className="text-soft">맡은 사람</dt>
                <dd className="font-medium">{plan.owner} 선생님</dd>
                <dt className="text-soft">날짜</dt>
                <dd className="font-medium">{koreanDate(due_on)}까지</dd>
                <dt className="text-soft">확인할 것</dt>
                <dd className="font-medium">{look_for}</dd>
              </dl>
            </div>
          </Section>
          <Section
            title="해 본 결과"
            icon="history"
            action={
              !reviewing && (
                <Button tone="text" icon="pencil" onClick={() => setEditing("review")}>
                  결과 수정
                </Button>
              )
            }
          >
            {review}
          </Section>
          <WikiSummary talk={talk} />
          <Section title="결정" icon="circle-check">
            <Decision talk={talk} />
          </Section>
          <Section title="아이디어와 의견" icon="lightbulb">
            <ul className="divide-y divide-line border-y border-line">
              {talk.ideas.map((idea) => (
                <li key={idea.id} className="py-4">
                  <div className="flex items-start gap-4">
                    <div className="min-w-0 flex-1">
                      {cardsOf(talk, idea).map((card) => (
                        <div key={card.id} className="mt-3 first:mt-0">
                          <p className="leading-snug font-semibold">
                            {card.text}
                            {card.by && <span className="ml-1.5 font-normal whitespace-nowrap text-button">{card.by}</span>}
                          </p>
                          <Replies list={card.replies} />
                        </div>
                      ))}
                    </div>
                    <span className="shrink-0 font-semibold text-soft">{idea.votes}표</span>
                  </div>
                  <Worries list={idea.worries} />
                </li>
              ))}
            </ul>
            <LinkButton tone="text" icon="sprout" href="#/seeds" className="mt-2">
              아이디어 보관함
            </LinkButton>
          </Section>
          {talk.names && (
            <Section title="함께한 사람" icon="users-round">
              <p>{talk.names.people.map((name) => `${name} 선생님`).join(", ")}</p>
            </Section>
          )}
        </>
      )}
    </Review>
  );
}

/** 해 본 결과를 적는 동안에는 아래 줄에 등록 버튼이 있다. 이미 적었으면 결과만 보인다. */
function Review({
  talk,
  me,
  change,
  open,
  onClose,
  children,
}: Props & { open: boolean; onClose: () => void; children: (review: ReactNode) => ReactNode }) {
  const plan = talk.plan!;
  const saved = { result: plan.result, note: plan.note ?? "" };
  const [draft, setDraft] = useKept<{ result: Result | null; note: string }>(`${me.id}/${talk.id}/5/review`, saved);
  const { busy, problem, attempt } = useAttempt();
  const toast = useToast();
  const aside = kidsPollFor(talk, change);
  if (!open) {
    const result = RESULTS.find((each) => each.value === plan.result)!;
    return (
      <Layout aside={aside}>
        {children(
          <div className="flex items-start gap-3 rounded-3xl bg-paper p-5">
            <Icon name="history" className="mt-0.5 size-6 text-button" />
            <div>
              <p className="text-lg leading-snug font-bold">{result.label}</p>
              <p>{plan.note || result.note}</p>
            </div>
          </div>,
        )}
      </Layout>
    );
  }
  return (
    <Layout
      aside={aside}
      dock={
        <Bar
          title={draft.result ? "해 본 결과를 등록해 주세요" : "해 본 뒤에 결과를 하나 선택해 주세요"}
          note={<Trouble>{problem}</Trouble>}
        >
          {plan.result !== null && (
            <Button
              tone="plain"
              disabled={busy}
              onClick={() => {
                setDraft(saved);
                onClose();
              }}
            >
              취소
            </Button>
          )}
          <Button
            disabled={busy || !draft.result}
            onClick={() =>
              attempt(async () => {
                await change("PUT", "/review", draft);
                setDraft(saved);
                onClose();
                toast({ text: "해 본 결과를 등록했습니다." });
              })
            }
          >
            결과 등록
          </Button>
        </Bar>
      }
    >
      {children(
        <div className="space-y-3">
          <Choices label="해 보니 어땠나요?" options={RESULTS} value={draft.result} onChange={(result) => setDraft({ ...draft, result })} />
          <p className="min-h-7 text-soft">{RESULTS.find((each) => each.value === draft.result)?.note}</p>
          <label className="block">
            <span className="font-semibold">
              알게 된 점 <span className="font-normal text-soft">(선택)</span>
            </span>
            <TextBox rows={2} maxLength={MOST_NOTE} className="field mt-1 min-h-20" value={draft.note} onChange={(event) => setDraft({ ...draft, note: event.target.value })} />
          </label>
        </div>,
      )}
    </Layout>
  );
}
