import { useEffect, useState } from "react";
import { useOpens } from "../../modules";
import { Loaded, useLoad } from "../../ui";
import type { Seed } from "./talk";

const TYPING_MS = 400;

/** 뽑히지 않은 카드. 비슷한 이야기가 나오면 여기에서 다시 꺼내 본다. */
export function SeedsScreen() {
  const [text, setText] = useState("");
  const [asked, setAsked] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setAsked(text.trim()), TYPING_MS);
    return () => clearTimeout(timer);
  }, [text]);
  const [load, reload] = useLoad<Seed[]>(`/discussions/seeds?like=${encodeURIComponent(asked)}`);
  const opens = useOpens();
  return (
    <div className="w-full max-w-208">
      <p className="mb-3 text-soft">지난 토론에서 뽑히지 않은 생각을 모아 두었습니다. 단어를 적으면 비슷한 생각을 찾습니다.</p>
      <input type="search" aria-label="아이디어 찾기" placeholder="예: 새 친구, 캠프 저녁" className="field max-w-120" value={text} onChange={(event) => setText(event.target.value)} />
      <div className="mt-5">
        <Loaded load={load} retry={reload}>
          {(seeds) =>
            seeds.length === 0 ? (
              <p className="border-y border-line py-5 text-soft">{asked ? "비슷한 생각을 찾지 못했습니다." : "아직 모인 생각이 없습니다. 토론에서 결정을 마치면 남은 카드가 여기에 모입니다."}</p>
            ) : (
              <ul className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,16rem),1fr))] gap-3">
                {seeds.map((seed) => (
                  <li key={seed.id}>
                    <a href={opens("#/discussions") ? `#/discussions/${seed.discussion_id}` : undefined} className="press flex h-full min-h-28 flex-col rounded-3xl bg-paper p-5 leading-snug inset-ring inset-ring-line hover:bg-leaf">
                      <span className="flex-1 text-lg leading-snug font-semibold">{seed.text}</span>
                      <span className="mt-2 text-soft">{seed.question}</span>
                    </a>
                  </li>
                ))}
              </ul>
            )
          }
        </Loaded>
      </div>
    </div>
  );
}
