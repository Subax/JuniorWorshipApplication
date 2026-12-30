import { type ReactNode, useState } from "react";
import { Avatar, Stage } from "../../Stage";
import { matches } from "../../hangul";
import { Private, PrivateInput, useHidden } from "../../privacy";
import { useWidth } from "../../screen";
import { Loaded, Notice, useLoad } from "../../ui";
import { classOf, letterOf } from "../child/student";
import { CardView } from "./CardView";
import type { SafetyCard } from "./card";

/** 급할 때 여는 화면. 왼쪽에서 이름을 찾으면 오른쪽에 알레르기와 전화 버튼이 크게 나온다. */
export function SafetyScreen({ open, tabs }: { open?: string; tabs: ReactNode }) {
  const [load, reload] = useLoad<SafetyCard[]>("/safety/cards");
  const { phone } = useWidth();
  const picked = load.state === "ready" ? load.data.find((card) => `${card.id}` === open) : undefined;
  const inside = phone && open !== undefined;
  return (
    <Stage title={inside ? "안전 카드" : "아이들"} back={inside ? "#/safety" : undefined} tabs={inside ? undefined : tabs}>
      <Loaded load={load} retry={reload}>
        {(cards) =>
          cards.length === 0 ? (
            <Notice icon="shield-plus" title="볼 수 있는 아이가 없습니다. 담당 반의 아이만 나옵니다." />
          ) : (
            <>
              {!inside && <List cards={cards} open={open} />}
              {picked ? (
                <CardView key={picked.id} card={picked} />
              ) : (
                (!phone || inside) && <Notice icon="shield-plus" title={open ? "아이를 찾을 수 없습니다." : "아이를 선택하면 알레르기와 연락처가 크게 나옵니다."} />
              )}
            </>
          )
        }
      </Loaded>
    </Stage>
  );
}

function List({ cards, open }: { cards: SafetyCard[]; open?: string }) {
  const [text, setText] = useState("");
  const hidden = useHidden();
  const shown = cards.filter((card) => matches(card.name, text));
  return (
    <div className="flex w-72 shrink-0 flex-col border-r border-line bg-linear-to-b from-paper to-white to-60% rail:w-64 phone:w-full phone:border-0">
      <form
        role="search"
        className="p-3.5 pb-2"
        onSubmit={(event) => {
          event.preventDefault();
          if (shown[0]) location.hash = `#/safety/${shown[0].id}`;
        }}
      >
        <PrivateInput type="search" autoFocus aria-label="아이 찾기" placeholder="이름이나 초성" className="field min-h-13 text-lg" value={text} onChange={(e) => setText(e.target.value)} />
      </form>
      <ul className="min-h-0 flex-1 overflow-y-auto px-2 pb-4">
        {shown.map((card) => (
          <li key={card.id}>
            <a
              href={`#/safety/${card.id}`}
              aria-current={`${card.id}` === open ? "page" : undefined}
              className="press flex min-h-15 items-center gap-3 rounded-2xl px-3 py-1.5 leading-snug hover:bg-paper aria-[current]:bg-leaf"
            >
              <Avatar id={card.id} letter={hidden ? "" : letterOf(card.name)} />
              <span className="min-w-0 flex-1">
                <span className="block font-semibold">
                  <Private>{card.name}</Private>
                </span>
                <span className="block text-base text-soft">{classOf(card)}</span>
              </span>
              {!hidden && !!card.allergies?.length && (
                <span className="max-w-24 truncate rounded-full bg-sun px-2.5 text-base leading-7 font-semibold text-sun-ink">{card.allergies.join(", ")}</span>
              )}
            </a>
          </li>
        ))}
        {shown.length === 0 && <li className="px-3 py-8 text-center text-soft">찾는 이름이 없습니다.</li>}
      </ul>
    </div>
  );
}
