import { Button, Section } from "../../ui";
import { useDraft } from "./drafts";

const MOST = 30;

/** 토론에서 생각이 멈췄을 때 보는 카드. */
export function Perspectives() {
  const [{ cards }, change] = useDraft("perspectives");
  const put = (at: number, next: Partial<(typeof cards)[number]>) =>
    change({ cards: cards.map((card, index) => (index === at ? { ...card, ...next } : card)) });
  return (
    <div className="w-full max-w-184">
      <Section title={`관점 카드 ${cards.length}장`} icon="dice-5">
        <p className="mb-4 text-soft">토론에서 아이디어를 적는 동안 한 장씩 보여 주는 질문입니다.</p>
        <ol className="divide-y divide-line border-y border-line">
          {cards.map((card, index) => (
            <li key={index} className="flex flex-wrap items-center gap-2 py-3">
              <input
                aria-label={`${index + 1}번 카드의 이름`}
                placeholder="이름, 예: 보호자"
                maxLength={40}
                className="field w-40 tight:min-w-0 tight:flex-1"
                value={card.name}
                onChange={(event) => put(index, { name: event.target.value })}
              />
              <input
                aria-label={`${index + 1}번 카드의 질문`}
                placeholder="질문, 예: 집에 돌아간 아이가 무엇을 이야기할까요?"
                maxLength={100}
                className="field min-w-56 flex-1 tight:order-last tight:w-full tight:flex-none"
                value={card.question}
                onChange={(event) => put(index, { question: event.target.value })}
              />
              {cards.length > 1 && (
                <Button tone="text" aria-label={`${card.name} 카드 삭제`} onClick={() => change({ cards: cards.filter((_, at) => at !== index) })}>
                  삭제
                </Button>
              )}
            </li>
          ))}
        </ol>
        {cards.length < MOST && (
          <Button tone="plain" icon="plus" className="mt-4" onClick={() => change({ cards: [...cards, { name: "", question: "" }] })}>
            카드 추가
          </Button>
        )}
      </Section>
    </div>
  );
}
