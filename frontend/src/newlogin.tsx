import { type CSSProperties, useCallback, useEffect, useState } from "react";
import { get, post } from "./api";
import { Icon } from "./icons";
import { Actions, Button, Dialog, Problem, messageOf, usePolling, useToast } from "./ui";

export interface LoginCode {
  code: string;
  /** 서버가 답할 때 남아 있던 시간. */
  seconds: number;
  minutes: number;
}
const WARN_S = 60;

/** 새 기기에 입력할 확인 번호. 모든 선생님이 함께 쓰는 번호라서, 살아 있는 동안에는 언제 열어도 같은 번호와 남은 시간이 보인다. */
export function CodeDialog({ device, onClose }: { device?: string; onClose: () => void }) {
  const [made, setMade] = useState<(LoginCode & { until: number }) | null>(null);
  const [left, setLeft] = useState(0);
  const [problem, setProblem] = useState<string | null>(null);
  const make = useCallback(async () => {
    setProblem(null);
    try {
      const next = await post<LoginCode>("/me/devices/code");
      setLeft(next.seconds);
      setMade({ ...next, until: Date.now() + next.seconds * 1000 });
    } catch (error) {
      setProblem(messageOf(error));
    }
  }, []);
  useEffect(() => void make(), [make]);
  useEffect(() => {
    if (!made) return;
    // 휴대폰을 껐다 켜도 맞도록, 세지 않고 끝나는 시각에서 뺀다.
    const tick = () => setLeft(Math.max(0, Math.ceil((made.until - Date.now()) / 1000)));
    const timer = setInterval(tick, 250);
    return () => clearInterval(timer);
  }, [made]);
  const over = made !== null && left === 0;
  return (
    <Dialog title="새 기기 확인 번호" onClose={onClose}>
      {device && <p className="-mt-2 mb-4 text-soft">{device}에서 로그인하고 있습니다.</p>}
      {made && (
        <>
          <Ring left={left} whole={made.minutes * 60} />
          <p
            className={`mt-5 rounded-2xl py-4 text-center text-5xl font-bold tracking-wide whitespace-nowrap tabular-nums phone:text-4xl ${over ? "bg-paper text-soft line-through" : "bg-leaf"}`}
          >
            {made.code.slice(0, 4)} {made.code.slice(4)}
          </p>
          {over ? (
            <p role="status" className="mt-4 font-semibold">
              시간이 지나 이 번호는 쓸 수 없습니다. 새 번호를 만들어 주세요.
            </p>
          ) : (
            <>
              <p className="mt-4">새 기기에서 아이디와 비밀번호를 입력한 뒤, 이어서 나오는 칸에 입력합니다.</p>
              <p className="mt-2 text-soft">시간이 남아 있는 동안 모든 선생님이 같은 번호를 씁니다. 선생님이 아닌 사람에게는 알려 주지 마세요.</p>
            </>
          )}
        </>
      )}
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone={over || !made ? "plain" : "solid"} onClick={onClose}>
          닫기
        </Button>
        {(over || (problem && !made)) && (
          <Button icon="refresh-cw" onClick={() => void make()}>
            {over ? "새 번호 만들기" : "다시 시도"}
          </Button>
        )}
      </Actions>
    </Dialog>
  );
}

const RADIUS = 52;
const AROUND = 2 * Math.PI * RADIUS;

/** 남은 시간만큼만 남아 있는 동그라미. */
function Ring({ left, whole }: { left: number; whole: number }) {
  const soon = left <= WARN_S;
  const clock = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
  return (
    <div role="timer" aria-label={`남은 시간 ${Math.floor(left / 60)}분 ${left % 60}초`} className="relative mx-auto size-40">
      <svg viewBox="0 0 120 120" aria-hidden className="size-full -rotate-90">
        <circle cx="60" cy="60" r={RADIUS} fill="none" strokeWidth="9" className="stroke-leaf" />
        <circle
          cx="60"
          cy="60"
          r={RADIUS}
          fill="none"
          strokeWidth="9"
          strokeLinecap="round"
          className={`transition-[stroke-dashoffset,stroke] duration-1000 ease-linear motion-reduce:transition-none ${soon ? "stroke-danger" : "stroke-button"} ${left === 0 ? "opacity-0" : ""}`}
          style={{ strokeDasharray: AROUND, strokeDashoffset: AROUND * (1 - left / whole) } as CSSProperties}
        />
      </svg>
      <div aria-hidden className="absolute inset-0 grid place-content-center text-center">
        <span className="text-base text-soft">남은 시간</span>
        <span className={`text-3xl leading-tight font-bold tabular-nums ${soon ? "text-danger" : ""}`}>{clock}</span>
      </div>
    </div>
  );
}

interface Waiting {
  device: string;
  started_at: string;
}
const ASK_MS = 4_000;

/** 내 비밀번호로 다른 기기에서 로그인하면 지금 화면 위에 알린다. 누르면 화면을 옮기지 않고 확인 번호가 뜬다. */
export function NewLoginNotice() {
  const [waiting, setWaiting] = useState<Waiting | null>(null);
  const [closed, setClosed] = useState<string | null>(null);
  const [showing, setShowing] = useState<Waiting | null>(null);
  const toast = useToast();
  const ask = useCallback(async () => {
    const found = await get<{ waiting: Waiting | null }>("/me/devices/waiting").catch(() => null);
    if (found) setWaiting(found.waiting);
  }, []);
  useEffect(() => void ask(), [ask]);
  usePolling(ask, ASK_MS);
  // 새 기기에서 번호를 입력하면 이 창은 할 일을 마쳤다.
  const done = showing !== null && waiting === null;
  useEffect(() => {
    if (!done) return;
    setShowing(null);
    toast({ text: "새 기기의 확인이 끝났습니다." });
  }, [done, toast]);

  if (showing) return <CodeDialog device={showing.device} onClose={() => (setClosed(showing.started_at), setShowing(null))} />;
  if (!waiting || waiting.started_at === closed) return null;
  return (
    <div
      role="alert"
      className="rise fixed top-4 left-1/2 z-40 flex w-[min(30rem,calc(100vw-1.5rem))] -translate-x-1/2 items-start gap-1 rounded-3xl bg-white p-2 text-ink shadow-float ring-1 ring-line"
    >
      <button type="button" className="press flex min-w-0 flex-1 items-start gap-3 rounded-2xl p-3 text-left leading-snug hover:bg-leaf" onClick={() => setShowing(waiting)}>
        <Icon name="key-round" className="mt-0.5 size-6 text-button" />
        <span className="min-w-0">
          <b className="block font-semibold">다른 기기에서 로그인하고 있습니다</b>
          <span className="block text-soft">{waiting.device}. 내가 아니면 비밀번호를 바꿔 주세요.</span>
          <span className="mt-1.5 block font-semibold text-button">확인 번호 보기</span>
        </span>
      </button>
      <button type="button" aria-label="알림 닫기" className="press grid size-11 shrink-0 place-items-center rounded-xl text-soft hover:bg-leaf" onClick={() => setClosed(waiting.started_at)}>
        <Icon name="x" />
      </button>
    </div>
  );
}
