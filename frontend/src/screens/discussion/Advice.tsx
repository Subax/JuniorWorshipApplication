import { type ReactNode, useEffect, useRef, useState } from "react";
import { post } from "../../api";
import { Icon } from "../../icons";
import { useModule } from "../../modules";
import { Button, LinkButton, Section, useAttempt, useLoad } from "../../ui";
import { AiWait } from "../AiWait";
import { type AiStatus, type Contents, WIKI } from "../wiki/data";
import type { Idea, Talk } from "./talk";
import { Trouble } from "./writing";

function useAiOn() {
  const [status] = useLoad<AiStatus>("/ai/status");
  return status.state === "ready" && status.data.on;
}

/** AI가 낸 것이라는 표시가 붙은 상자. 적용하기 전에는 토론을 바꾸지 않는다. */
const Advice = ({ label, children, onClose }: { label: string; children: ReactNode; onClose: () => void }) => (
  <div role="status" className="rise rounded-3xl bg-paper p-5 inset-ring inset-ring-line">
    <div className="flex items-center gap-2">
      <p className="mr-auto flex items-center gap-2 font-semibold">
        <Icon name="sparkles" className="size-5 text-button" />
        {label}
      </p>
      <Button tone="text" onClick={onClose}>
        제안 숨김
      </Button>
    </div>
    {children}
  </div>
);

const Asking = ({ busy }: { busy: boolean }) =>
  busy && (
    <p role="status" className="text-soft">
      <AiWait />
    </p>
  );

interface Bundles {
  label: string;
  bundles: { cards: string[]; reason: string }[];
}

/** 뜻이 비슷한 카드의 묶음 제안. 하나씩 읽고 적용한다. */
export function BundleAdvice({ talk, busy, onApply }: { talk: Talk; busy: boolean; onApply: (cards: string[], before: Idea[]) => void }) {
  const on = useAiOn();
  const [found, setFound] = useState<Bundles | null>(null);
  const { busy: asking, problem, attempt } = useAttempt();
  if (!on) return null;
  // 이미 적용했거나 다른 사람이 같은 카드를 묶었으면 목록에서 뺀다.
  const left = found?.bundles.filter(({ cards }) => !talk.ideas.some((idea) => cards.every((card) => idea.cards.includes(card))));
  return (
    <div className="mb-4 space-y-3">
      {found && left ? (
        <Advice label={found.label} onClose={() => setFound(null)}>
          {left.length === 0 ? (
            <p className="mt-1">{found.bundles.length > 0 ? "제안한 묶음을 모두 적용했습니다." : "묶을 만큼 비슷한 카드를 찾지 못했습니다."}</p>
          ) : (
            <ul className="divide-y divide-line">
              {left.map(({ cards, reason }) => (
                <li key={cards.join()} className="flex flex-wrap items-center gap-3 py-3">
                  <div className="min-w-56 flex-1 leading-snug">
                    <p className="text-soft">{reason}</p>
                    <ul className="mt-1 list-disc space-y-1 pl-5 font-semibold marker:text-button">
                      {talk.cards.filter((card) => cards.includes(card.id)).map((card) => (
                        <li key={card.id}>{card.text}</li>
                      ))}
                    </ul>
                  </div>
                  <Button tone="plain" disabled={busy} onClick={() => onApply(cards, talk.ideas.filter((idea) => idea.cards.some((card) => cards.includes(card))))}>
                    묶음 적용
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </Advice>
      ) : (
        <Button tone="plain" icon="sparkles" disabled={asking} onClick={() => attempt(async () => setFound(await post<Bundles>(`/discussions/${talk.id}/ai/bundles`)))}>
          {asking ? "카드를 읽는 중" : "AI 묶음 제안"}
        </Button>
      )}
      <Asking busy={asking} />
      <Trouble>{problem}</Trouble>
    </div>
  );
}

/** 아직 아무도 다루지 않은 관점을 묻는 질문 하나. 토론에는 저장하지 않는다. */
export function ViewAdvice({ talk }: { talk: Talk }) {
  const on = useAiOn();
  const [found, setFound] = useState<{ label: string; question: string } | null>(null);
  const { busy, problem, attempt } = useAttempt();
  const box = useRef<HTMLDivElement>(null);
  // 카드 아래에 나오므로 아래쪽 막대에 가리지 않게 가운데로 옮긴다.
  useEffect(() => {
    if (found || problem) box.current?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [found, problem]);
  if (!on) return null;
  return (
    <div ref={box} className="mt-5 space-y-3">
      {found ? (
        <Advice label={found.label} onClose={() => setFound(null)}>
          <p className="mt-1 text-lg leading-snug font-semibold">{found.question}</p>
          <p className="mt-1 text-soft">투표하기 전에 함께 이야기해 볼 질문입니다. 토론 기록에는 남지 않습니다.</p>
        </Advice>
      ) : (
        <Button tone="plain" icon="sparkles" disabled={busy} onClick={() => attempt(async () => setFound(await post(`/discussions/${talk.id}/ai/question`)))}>
          {busy ? "카드를 읽는 중" : "빠진 관점 질문"}
        </Button>
      )}
      <Asking busy={busy} />
      <Trouble>{problem}</Trouble>
    </div>
  );
}

/** 끝난 토론을 위키의 아이디어 페이지 초안으로 옮긴다. 위키를 쓰지 않는 교회에서는 나오지 않는다. */
export const WikiSummary = (props: { talk: Talk }) => (useModule("wiki") ? <Summary {...props} /> : null);

function Summary({ talk }: { talk: Talk }) {
  const [wiki, reload] = useLoad<Contents>("/wiki");
  const on = useAiOn();
  const { busy, problem, attempt } = useAttempt();
  if (wiki.state !== "ready" || !(wiki.data.can_edit || talk.leads)) return null;
  const draft = wiki.data.drafts.find((each) => each.discussion_id === talk.id);
  const start = (byHand: boolean) =>
    attempt(async () => {
      const { draft_id } = await post<{ draft_id: number }>(`/discussions/${talk.id}/ai/summary`, { by_hand: byHand });
      location.hash = `${WIKI}/drafts/${draft_id}`;
      await reload();
    });
  return (
    <Section title="위키로 정리" icon="library">
      {draft ? (
        <>
          <p className="mb-3">저장하지 않은 초안이 있습니다.</p>
          <LinkButton href={`${WIKI}/drafts/${draft.id}`}>초안 확인</LinkButton>
        </>
      ) : (
        <>
          <p className="mb-3 text-soft">고른 아이디어와 해 본 결과를 위키의 아이디어 페이지로 남깁니다. {wiki.data.can_edit ? "저장하기 전에 확인합니다." : "초안을 확인하고 고치면 교역자나 행사 담당 선생님이 저장합니다."}</p>
          <div className="flex flex-wrap gap-2">
            {on && (
              <Button tone="plain" icon="sparkles" disabled={busy} onClick={() => start(false)}>
                {busy ? "초안을 만드는 중" : "AI 초안"}
              </Button>
            )}
            <Button tone="plain" icon="pencil" disabled={busy} onClick={() => start(true)}>
              직접 작성
            </Button>
          </div>
        </>
      )}
      <div className="mt-2">
        <Asking busy={busy} />
        <Trouble>{problem}</Trouble>
      </div>
    </Section>
  );
}
