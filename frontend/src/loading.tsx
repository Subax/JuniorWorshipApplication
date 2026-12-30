import { type ReactNode, createContext, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { reading } from "./api";

/** 이보다 빨리 끝나면 막대가 나오지 않는다. style.css의 .sprouting이 같은 시간을 기다린다. */
const QUIET_MS = 150;
/** 막대가 나왔으면 깜빡이지 않도록 이만큼은 보여 준다. */
const SHOWN_MS = 250;
/** 한 가지를 읽은 뒤에 이어서 읽기 시작하는 것을 기다리는 시간. */
const SETTLE_MS = 50;
/** 하나가 오래 걸려도 이 시간이 지나면 먼저 온 것부터 보여 준다. */
const LIMIT_MS = 6_000;

type Phase = "plain" | "shut" | "opened";
const LOOKS: Record<Phase, string> = { plain: "", shut: "covered", opened: "arrive" };

/** 읽는 쪽이 쓰는 것. 바뀌지 않으므로 가리고 여는 동안 안쪽을 다시 그리지 않는다. */
const Gate = createContext<{ hold: () => () => void; restart: () => void } | null>(null);
const Now = createContext<Phase>("plain");

/** index.html에 적어 둔 막대가 이미 나와 있는지. 앱이 이어받을 때 막대가 사라졌다 나오지 않게 한다. */
let drawn = document.querySelector(".sprouting") !== null;

/**
 * 안쪽에서 처음 시작한 읽기를 모두 기다린다. 기다리는 동안 Curtain이 내용을 가리고, 끝나면 한꺼번에 보여 준다.
 * 한 번 연 뒤에 시작한 읽기는 기다리지 않는다. 다른 Together 안에 있으면 바깥도 함께 기다린다.
 */
export function Together({
  app = false,
  children,
}: {
  /** 앱 전체. 메뉴의 숫자처럼 useLoad를 쓰지 않는 읽기까지 기다린다. */
  app?: boolean;
  children: ReactNode;
}) {
  const [phase, setPhase] = useState<Phase>("plain");
  const [turn, setTurn] = useState(0);
  const held = useRef(0);
  const released = useRef<() => void>(() => undefined);
  const gate = useMemo(
    () => ({
      hold: () => {
        held.current += 1;
        return () => {
          held.current -= 1;
          if (held.current === 0) released.current();
        };
      },
      restart: () => setTurn((now) => now + 1),
    }),
    [],
  );

  // 안쪽의 읽기가 먼저 손을 들고 나서 실행된다. 화면이 그려지기 전이라 내용이 잠깐 비치지 않는다.
  useLayoutEffect(() => setPhase((now) => (held.current > 0 || now === "shut" ? "shut" : "plain")), [turn]);

  const shut = phase === "shut";
  useHold(shut);
  useLayoutEffect(() => {
    if (!shut) return;
    const since = app && drawn ? 0 : performance.now();
    let timer = 0;
    const open = () => {
      if (held.current > 0) return;
      if (app && reading.count > 0) timer = window.setTimeout(open, SETTLE_MS);
      else setPhase("opened");
    };
    released.current = () => {
      const passed = performance.now() - since;
      clearTimeout(timer);
      timer = window.setTimeout(open, passed < QUIET_MS ? SETTLE_MS : Math.max(SETTLE_MS, QUIET_MS + SHOWN_MS - passed));
    };
    if (held.current === 0) released.current();
    const limit = setTimeout(() => setPhase("opened"), LIMIT_MS);
    return () => {
      released.current = () => undefined;
      clearTimeout(timer);
      clearTimeout(limit);
    };
  }, [app, shut, turn]);
  useEffect(() => {
    if (app && phase === "opened") drawn = false;
  }, [app, phase]);

  return (
    <Gate value={gate}>
      <Now value={phase}>{children}</Now>
    </Gate>
  );
}

/** waiting인 동안 가까운 Together를 열지 않는다. */
export function useHold(waiting: boolean) {
  const hold = useContext(Gate)?.hold;
  useLayoutEffect(() => (waiting ? hold?.() : undefined), [waiting, hold]);
}

/** 값이 바뀌면 새 화면으로 보고 처음부터 다시 모은다. */
export function useTurn(turn?: string) {
  const restart = useContext(Gate)?.restart;
  useLayoutEffect(() => restart?.(), [turn, restart]);
}

/** 가까운 Together가 아직 가리고 있는지. */
export const useCovered = () => useContext(Now) === "shut";

/** 가까운 Together가 여는 내용. 가려진 동안에는 가장 가까운 relative 상자의 가운데에 막대가 나온다. */
export function Curtain({
  turn,
  keep = false,
  app = false,
  className = "",
  children,
}: {
  /** 값이 바뀌면 안쪽을 새로 만들고 다시 모은다. */
  turn?: string;
  /** turn이 바뀌어도 안쪽을 새로 만들지 않는다. */
  keep?: boolean;
  /** 화면 전체의 가운데에 막대를 놓는다. */
  app?: boolean;
  className?: string;
  children: ReactNode;
}) {
  useTurn(turn);
  const phase = useContext(Now);
  return (
    <>
      <div key={keep ? undefined : turn} aria-busy={phase === "shut"} className={`${className} ${LOOKS[phase]}`}>
        {children}
      </div>
      {phase === "shut" && (
        <div className={app ? "opening" : "pointer-events-none absolute inset-0 grid place-items-center"}>
          <Sprouting now={app && drawn} />
        </div>
      )}
    </>
  );
}

/** 화면 한쪽의 내용만 바뀌는 자리. 목록은 그대로 두고 고른 것만 기다렸다가 보여 준다. */
export const Pane = ({ turn, keep, children }: { turn: string; keep?: boolean; children: ReactNode }) => (
  <Together>
    <div className="relative flex min-h-0 min-w-0 flex-1">
      <Curtain turn={turn} keep={keep} className="flex min-h-0 min-w-0 flex-1">
        {children}
      </Curtain>
    </div>
  </Together>
);

/** 내용이 들어갈 자리. 처음 여는 동안에는 바깥의 막대 하나만 보이고, 나중에 여는 부분에서는 그 자리에 막대가 나온다. */
export function Loading({
  text,
  slow = false,
}: {
  text?: string;
  /** 큰 파일처럼 오래 걸리는 것. 나머지를 먼저 보여 준다. */
  slow?: boolean;
}) {
  useHold(!slow);
  return (
    <div className="flex flex-1 flex-col items-center justify-center px-6 py-16">
      <Sprouting text={text} />
    </div>
  );
}

/** 새로 그려도 움직임이 처음으로 돌아가지 않도록 모든 막대가 같은 시각에 맞춘다. */
const inStep = (bar: HTMLElement | null) => {
  for (const moving of bar?.getAnimations({ subtree: true }) ?? []) if (moving.effect?.getTiming().iterations === Infinity) moving.startTime = 0;
};

/** 새싹과 막대. index.html과 tablet.html에도 같은 모양이 있다. now는 기다리지 않고 바로 나온다. */
const Sprouting = ({ now = false, text = "불러오는 중" }: { now?: boolean; text?: string }) => (
  <div ref={inStep} role="status" className={`sprouting ${now ? "now" : ""}`}>
    <svg viewBox="0 0 32 32" aria-hidden>
      <path d="M16 28.5V15" />
      <path d="M15.4 17.6C15.4 10.6 10.6 6.9 3.4 6.7c.1 7.2 4.7 11.2 12 10.9Z" />
      <path d="M16.6 14.2c0-6 4.2-9.9 11.9-10.2.1 6.9-4.3 10.5-11.9 10.2Z" />
    </svg>
    <i />
    {text}
  </div>
);

/** 배경 사진과 로고도 첫 화면에 함께 나오게 한다. 읽지 못한 사진은 기다리지 않는다. */
export function useHoldPictures(urls: (string | null | undefined)[]) {
  const wanted = urls.filter(Boolean).join("\n");
  const [ready, setReady] = useState("");
  useHold(ready !== wanted);
  useEffect(() => {
    let here = true;
    const load = (url: string) => {
      const picture = new Image();
      picture.src = url;
      return picture.decode();
    };
    void Promise.allSettled(wanted.split("\n").filter(Boolean).map(load)).then(() => here && setReady(wanted));
    return () => {
      here = false;
    };
  }, [wanted]);
}
