import { useMemo, useRef, useState } from "react";
import { Icon } from "../../icons";
import { Button, useAction } from "../../ui";
import { type Change, type Idea, type Talk, nameOf } from "./talk";

const STEP = 10;
const MIDDLE = 50;
/** 이만큼 움직이기 전에는 끌기가 아니라 누르기로 본다. */
const DRAG_PX = 5;
const clamp = (value: number) => Math.min(100, Math.max(0, Math.round(value)));

interface Spot {
  id: string;
  good: number;
  easy: number;
}

/** 한눈에 비교. 끌어서 옮기거나, 번호를 고른 뒤 빈 곳이나 버튼을 눌러 옮긴다. */
export function Axes({ talk, change }: { talk: Talk; change: Change }) {
  const board = useRef<HTMLDivElement>(null);
  /** 끌기를 시작한 자리. 손을 떼면 비운다. */
  const grabbed = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  /** 저장을 기다리는 동안 먼저 보여 주는 자리. */
  const [moving, setMoving] = useState<Spot | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const { run } = useAction();

  // 투표를 마감하면 순서가 바뀌므로, 번호는 바뀌지 않는 기준으로 매긴다.
  const order = useMemo(() => talk.ideas.map((idea) => idea.id).sort(), [talk.ideas]);
  const ideas = order.map((id) => talk.ideas.find((idea) => idea.id === id)!);
  const spotOf = (idea: Idea): Spot | null =>
    moving?.id === idea.id ? moving : idea.good === null || idea.easy === null ? null : { id: idea.id, good: idea.good, easy: idea.easy };

  const place = (spot: Spot) => {
    setMoving(spot);
    void run(async () => {
      try {
        await change("PUT", `/ideas/${spot.id}/place`, { good: spot.good, easy: spot.easy });
      } finally {
        setMoving((now) => (now === spot ? null : now));
      }
    });
  };
  const spotAt = (id: string, event: { clientX: number; clientY: number }): Spot => {
    const box = board.current!.getBoundingClientRect();
    return { id, easy: clamp(((event.clientX - box.left) / box.width) * 100), good: clamp(((box.bottom - event.clientY) / box.height) * 100) };
  };
  const nudge = (idea: Idea, good: number, easy: number) => {
    const from = spotOf(idea) ?? { id: idea.id, good: MIDDLE, easy: MIDDLE };
    place({ id: idea.id, good: clamp(from.good + good), easy: clamp(from.easy + easy) });
  };

  return (
    <>
      <p className="mb-4 text-soft">번호를 끌어서 옮기거나, 아래에서 아이디어를 고르고 옮길 곳을 누릅니다. 오른쪽 위에 있을수록 먼저 해 보기 좋습니다.</p>
      <div className="max-w-136">
        <p className="mb-1.5 flex items-center justify-center gap-1.5 font-semibold">
          <Icon name="arrow-up" className="size-4.5" />
          아이들에게 좋음
        </p>
        <div
          className="rounded-3xl bg-paper p-7 inset-ring inset-ring-rim"
          onClick={(event) => picked && place(spotAt(picked, event))}
        >
          <div ref={board} className="relative aspect-4/3 phone:aspect-square">
            <span aria-hidden className="absolute -top-7 -right-7 h-[calc(50%+1.75rem)] w-[calc(50%+1.75rem)] rounded-tr-3xl bg-leaf" />
            <span aria-hidden className="absolute -inset-x-7 top-1/2 border-t-2 border-dashed border-rim" />
            <span aria-hidden className="absolute -inset-y-7 left-1/2 border-l-2 border-dashed border-rim" />
            {ideas.map((idea, at) => {
              const spot = spotOf(idea);
              return (
                spot && (
                  <button
                    key={idea.id}
                    type="button"
                    aria-label={`${at + 1}번 ${nameOf(talk, idea)}`}
                    aria-pressed={picked === idea.id}
                    className="absolute grid size-11 -translate-x-1/2 translate-y-1/2 cursor-grab touch-none! place-items-center rounded-full bg-white text-lg font-bold shadow-lift inset-ring-2 inset-ring-button active:cursor-grabbing aria-pressed:z-10 aria-pressed:bg-button aria-pressed:text-white"
                    style={{ left: `${spot.easy}%`, bottom: `${spot.good}%` }}
                    onPointerDown={(event) => {
                      event.currentTarget.setPointerCapture(event.pointerId);
                      grabbed.current = { x: event.clientX, y: event.clientY, moved: false };
                    }}
                    onPointerMove={(event) => {
                      const from = grabbed.current;
                      if (!from) return;
                      from.moved ||= Math.hypot(event.clientX - from.x, event.clientY - from.y) > DRAG_PX;
                      if (from.moved) setMoving(spotAt(idea.id, event));
                    }}
                    onPointerUp={(event) => {
                      if (grabbed.current?.moved) place(spotAt(idea.id, event));
                      grabbed.current = null;
                    }}
                    onPointerCancel={() => {
                      grabbed.current = null;
                      setMoving(null);
                    }}
                    onClick={(event) => {
                      event.stopPropagation();
                      setPicked(idea.id);
                    }}
                  >
                    {at + 1}
                  </button>
                )
              );
            })}
          </div>
        </div>
        <p className="mt-1.5 flex justify-between font-semibold">
          <span className="flex items-center gap-1.5">
            <Icon name="arrow-left" className="size-4.5" />
            준비가 어려움
          </span>
          <span className="flex items-center gap-1.5">
            준비가 쉬움
            <Icon name="arrow-right" className="size-4.5" />
          </span>
        </p>
      </div>
      <ol className="mt-5 max-w-136 divide-y divide-line border-y border-line">
        {ideas.map((idea, at) => (
          <li key={idea.id}>
            <button
              type="button"
              aria-pressed={picked === idea.id}
              className="flex min-h-13 w-full items-center gap-3 rounded-xl px-2 py-2 text-left leading-snug hover:bg-paper aria-pressed:font-semibold"
              onClick={() => setPicked(picked === idea.id ? null : idea.id)}
            >
              <span className={`grid size-8 shrink-0 place-items-center rounded-full font-bold ${picked === idea.id ? "bg-button text-white" : "bg-leaf-deep"}`}>{at + 1}</span>
              <span className="flex-1">{nameOf(talk, idea)}</span>
              {!spotOf(idea) && <span className="shrink-0 text-soft">자리 미정</span>}
            </button>
            {picked === idea.id && (
              <div role="group" aria-label={`${at + 1}번 옮기기`} className="grid grid-cols-2 gap-2 pb-3 sm:grid-cols-4">
                <Button tone="plain" className="px-2" onClick={() => nudge(idea, STEP, 0)}>
                  더 좋음
                </Button>
                <Button tone="plain" className="px-2" onClick={() => nudge(idea, -STEP, 0)}>
                  덜 좋음
                </Button>
                <Button tone="plain" className="px-2" onClick={() => nudge(idea, 0, STEP)}>
                  더 쉬움
                </Button>
                <Button tone="plain" className="px-2" onClick={() => nudge(idea, 0, -STEP)}>
                  더 어려움
                </Button>
              </div>
            )}
          </li>
        ))}
      </ol>
    </>
  );
}
