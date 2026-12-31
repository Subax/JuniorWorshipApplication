import { type ReactNode, createContext, useContext, useEffect, useRef, useState } from "react";
import { ApiError, type Attendee, type Me, call, get, isAway } from "./api";
import { Icon } from "./icons";
import { forgetKept, readKept, writeKept } from "./kept";
import { type Mark, STATES, labelOf } from "./screens/marks";
import { Button, Confirm, Dialog, ToastHost, messageOf, monthDay, useToast } from "./ui";

type What = keyof Mark;
type Value = Mark[What];

/** 아이 한 명의 하루 출석이나 태도 하나. before는 누를 때 화면에 보이던 값이다. */
interface Change {
  student: number;
  day: string;
  what: What;
  before: Value;
  after: Value;
}
/** 서버에 저장될 때까지 이 기기에 두는 것. */
interface Kept extends Change {
  /** 연결이 끊겨 기다리는 것에만 있다. 답을 받지 못했지만 저장됐을 수 있는 값을 담는다. */
  tried?: Value[];
  /** 그 사이 다른 선생님이 바꾼 값. 있으면 선생님이 고를 때까지 저장하지 않는다. */
  asks?: { current: Value };
}

const RETRY_MS = 5_000;
/** 이보다 오래 답이 없으면 끊긴 것으로 본다. */
const SLOW_MS = 8_000;

const inTime = <T,>(work: Promise<T>) =>
  Promise.race([work, new Promise<never>((_, refuse) => setTimeout(() => refuse(new ApiError(0, "답이 늦습니다.")), SLOW_MS))]);
const sheetOf = (day: string) => inTime(get<Attendee[]>(`/attendance?held_on=${day}`));
/** before를 주면 서버의 값이 그것과 같을 때만 저장한다. 다르면 지금 값이 담긴 409가 온다. */
const send = ({ student, day, what, after }: Change, before?: { value: Value }) => {
  const only = before && { before: before.value };
  return inTime(
    what === "state"
      ? call("PUT", `/attendance/${student}`, { held_on: day, state: after, ...only })
      : call("PUT", `/attendance/${student}/attitude`, { held_on: day, score: after, ...only }),
  );
};
const isSignedOut = (error: unknown) => error instanceof ApiError && [401, 403].includes(error.status);
const sameCell = (one: Change, other: Change) => one.student === other.student && one.day === other.day && one.what === other.what;

interface Waiting {
  /** 아직 저장하지 않은 것. 화면은 서버의 값 위에 이것을 덮어 보여 준다. */
  kept: Kept[];
  /** 기다리던 것이 정리될 때마다 커진다. 화면은 이때 서버의 값을 다시 읽는다. */
  settled: number;
  keep: (change: Change, name: string) => void;
  signedOut: boolean;
  names: ReadonlyMap<number, string>;
  retry: () => void;
  /** 로그아웃할 때 모두 지운다. */
  forget: () => void;
  answer: (item: Kept, mine: boolean) => void;
  open: boolean;
  setOpen: (open: boolean) => void;
}
const Context = createContext<Waiting | null>(null);
export function useWaiting() {
  const waiting = useContext(Context);
  if (!waiting) throw new Error("업무 화면 안에서만 쓸 수 있습니다.");
  return waiting;
}

interface HostProps {
  me: Me;
  children: ReactNode;
}
/** 저장 결과를 알려야 하므로 알림의 틀까지 함께 감싼다. */
export const WaitingHost = (props: HostProps) => (
  <ToastHost>
    <Queue {...props} />
  </ToastHost>
);

/** 출석과 태도를 누른 순서대로 저장한다. 서버에 닿지 않으면 기기에 두었다가 연결된 뒤 이어서 저장한다. */
function Queue({ me, children }: HostProps) {
  // 앱을 닫기 전에 보내던 것은 저장됐는지 알 수 없다.
  const [kept, setKept] = useState(() => readKept<Kept>("waiting", me.id).map(({ asks: _, ...item }) => ({ ...item, tried: item.tried ?? [item.after] }) as Kept));
  const [settled, setSettled] = useState(0);
  const [signedOut, setSignedOut] = useState(false);
  const [open, setOpen] = useState(false);
  const toast = useToast();
  /** 이름은 이 화면이 열려 있는 동안에만 기억한다. */
  const names = useRef(new Map<number, string>());
  const list = useRef(kept);
  const sending = useRef<Kept | null>(null);
  const alive = useRef(false);
  const stored = useRef(0);

  const update = (next: Kept[]) => {
    list.current = next;
    // 업무 화면을 떠난 뒤에 온 답은 적지 않는다. 다시 들어오면 서버의 값과 비교한다.
    if (alive.current) writeKept("waiting", me.id, next);
    setKept(next);
  };
  const change = (item: Kept, next: Kept | null) => update(list.current.flatMap((each) => (each === item ? (next ?? []) : each)));

  /** 기다리던 것은 누를 때 보이던 값이 그대로일 때만 저장한다. 다른 선생님이 바꾼 값이면 덮어쓰지 않고 묻는다. */
  const sendKept = async (item: Kept): Promise<"saved" | "ask"> => {
    // 답을 받지 못했지만 저장됐을 수 있는 내 값 위에는 덮어쓴다.
    const mine = [item.before, ...item.tried!];
    let before = item.before;
    for (;;) {
      try {
        await send(item, { value: before });
        return "saved";
      } catch (error) {
        if (!(error instanceof ApiError && error.status === 409 && error.current !== undefined)) throw error;
        const current = error.current as Value;
        if (current !== before && mine.includes(current)) {
          before = current;
          continue;
        }
        // 앱을 다시 연 뒤에는 이름을 모르므로 물을 때만 명단을 읽는다.
        if (!names.current.has(item.student)) for (const { id, name } of await sheetOf(item.day)) names.current.set(id, name);
        change(item, { ...item, asks: { current } });
        return "ask";
      }
    }
  };

  const flush = async () => {
    if (sending.current) return;
    let moved = false;
    for (let item; alive.current && (item = list.current.find((each) => !each.asks)); ) {
      sending.current = item;
      try {
        if (item.tried && (await sendKept(item)) === "ask") {
          setOpen(true);
          moved = true;
          continue;
        }
        if (!item.tried) await send(item);
        setSignedOut(false);
        if (item.tried) {
          stored.current += 1;
          moved = true;
        }
        change(item, null);
      } catch (error) {
        // 열람 전용 계정은 보관해도 저장할 수 없으므로 바로 되돌리고 이유를 알린다.
        if (isAway(error) || (isSignedOut(error) && !me.view_only)) {
          if (list.current.every((each) => !each.tried))
            toast({ text: isAway(error) ? "연결이 끊겨 이 기기에 보관합니다. 연결되면 자동으로 저장합니다." : "로그인이 풀려 이 기기에 보관합니다." });
          update(list.current.map((each) => (each === item ? { ...each, tried: [...new Set([...(each.tried ?? []), each.after])] } : { ...each, tried: each.tried ?? [] })));
          setSignedOut(isSignedOut(error));
          break;
        }
        change(item, null);
        moved = true;
        const name = names.current.get(item.student);
        toast({
          text: (
            <>
              {name && (
                <>
                  {name}:{" "}
                </>
              )}
              {messageOf(error)}
            </>
          ),
        });
      }
    }
    sending.current = null;
    if (!alive.current) return;
    if (moved) setSettled((now) => now + 1);
    if (stored.current > 0 && !list.current.some((each) => each.tried)) {
      toast({ text: `보관했던 ${stored.current}건을 저장했습니다.` });
      stored.current = 0;
    }
  };
  const latest = useRef(flush);
  latest.current = flush;

  useEffect(() => {
    alive.current = true;
    const now = () => void latest.current();
    now();
    addEventListener("online", now);
    return () => {
      alive.current = false;
      removeEventListener("online", now);
    };
  }, []);
  const waits = !signedOut && kept.some((item) => item.tried && !item.asks);
  useEffect(() => {
    if (!waits) return;
    const timer = setInterval(() => void latest.current(), RETRY_MS);
    return () => clearInterval(timer);
  }, [waits]);

  const keep = (made: Change, name: string) => {
    names.current.set(made.student, name);
    // 아직 보내지 않은 같은 칸은 마지막 값만 남긴다. 처음에 보이던 값(before)은 그대로 두어야 비교할 수 있다.
    const old = list.current.find((each) => each !== sending.current && sameCell(each, made));
    if (old) change(old, { ...old, after: made.after });
    else update([...list.current, list.current.some((each) => each.tried) ? { ...made, tried: [] } : made]);
    void flush();
  };
  const forget = () => {
    forgetKept();
    alive.current = false;
  };
  const answer = (item: Kept, mine: boolean) => {
    const { asks, ...rest } = item;
    // 내 값을 고르면 방금 본 값은 덮어써도 되는 값이 된다.
    change(item, mine ? { ...rest, tried: [...(rest.tried ?? []), asks!.current] } : null);
    if (!mine) setSettled((now) => now + 1);
    void flush();
  };

  return (
    <Context value={{ kept, settled, keep, signedOut, names: names.current, retry: () => void flush(), forget, answer, open, setOpen }}>
      {children}
      {open && <WaitingDialog />}
    </Context>
  );
}

const asking = (kept: Kept[]) => kept.filter((item) => item.asks);

/** 화면 위쪽의 '저장 대기 N건'. 끊긴 적이 없으면 나오지 않는다. */
export function WaitingPill() {
  const { kept, setOpen } = useWaiting();
  if (!kept.some((item) => item.tried)) return null;
  const asks = asking(kept).length;
  return (
    <button
      type="button"
      className="press flex min-h-11 shrink-0 items-center gap-1.5 rounded-xl bg-sun px-3 font-semibold whitespace-nowrap text-sun-ink phone:max-w-22 phone:justify-center phone:px-2 phone:text-center phone:leading-tight phone:whitespace-normal"
      onClick={() => setOpen(true)}
    >
      <Icon name={asks > 0 ? "triangle-alert" : "wifi-off"} className="size-5 phone:hidden" />
      {asks > 0 ? `확인 필요 ${asks}건` : `저장 대기 ${kept.length}건`}
    </button>
  );
}

/** 출석은 출석부와 같은 색을 함께 보여 준다. */
function Named({ value }: { value: Value }) {
  const fill = STATES.find(({ state }) => state === value)?.fill;
  return (
    <span className="flex items-center gap-1.5">
      {fill && <span aria-hidden className={`size-3 rounded-full ${fill}`} />}
      {labelOf(value)}
    </span>
  );
}

function WaitingDialog() {
  const { kept, signedOut, names, retry, answer, setOpen } = useWaiting();
  const asks = asking(kept);
  const left = kept.length - asks.length;
  const title = asks.length > 0 ? "다른 선생님이 먼저 바꾼 출석" : left > 0 ? `저장 대기 ${left}건` : "모두 저장했습니다";
  return (
    <Dialog title={title} onClose={() => setOpen(false)}>
      {asks.length > 0 && (
        <>
          <p>연결이 끊긴 동안 다른 선생님이 다르게 저장했습니다. 맞는 것을 골라 주세요.</p>
          <ul className="mt-3 space-y-3">
            {asks.map((item) => (
              <li key={`${item.day}-${item.student}-${item.what}`} className="rounded-2xl bg-paper p-4">
                <p className="font-semibold">
                  {names.get(item.student)}, {monthDay(item.day)} {item.what === "state" ? "출석" : "태도"}
                </p>
                <div className="mt-2 grid grid-cols-2 gap-2">
                  <Button tone="plain" className="h-auto flex-col gap-0 py-2" onClick={() => answer(item, false)}>
                    <span className="text-base font-normal text-soft">저장된 것</span>
                    <Named value={item.asks!.current} />
                  </Button>
                  <Button tone="plain" className="h-auto flex-col gap-0 py-2" onClick={() => answer(item, true)}>
                    <span className="text-base font-normal text-soft">내가 누른 것</span>
                    <Named value={item.after} />
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
      {left > 0 && (
        <p className={asks.length > 0 ? "mt-4 text-soft" : ""}>
          {signedOut
            ? "로그인이 풀려 저장하지 못했습니다. 같은 선생님으로 다시 로그인하면 이어서 저장합니다."
            : `${asks.length > 0 ? `나머지 ${left}건은 ` : ""}이 기기에 보관 중입니다. 다시 연결되면 자동으로 저장합니다. 창을 닫고 계속 입력해도 됩니다.`}
        </p>
      )}
      <div className="mt-6 flex justify-end gap-2 phone:*:flex-1">
        {left > 0 && (
          <Button tone="plain" icon="refresh-cw" onClick={signedOut ? () => location.reload() : retry}>
            {signedOut ? "다시 로그인" : "지금 저장"}
          </Button>
        )}
        <Button onClick={() => setOpen(false)}>확인</Button>
      </div>
    </Dialog>
  );
}

/** 저장하지 않은 것이 있을 때 로그아웃하면 사라지므로 한 번 더 묻는다. */
export function LogoutConfirm({ count, onLogout, onClose }: { count: number; onLogout: () => Promise<void>; onClose: () => void }) {
  return (
    <Confirm title="저장하지 않은 출석이 있습니다" action="로그아웃" onClose={onClose} onConfirm={onLogout}>
      <p>이 기기에 보관한 출석과 태도 {count}건이 아직 저장되지 않았습니다. 지금 로그아웃하면 지워집니다.</p>
    </Confirm>
  );
}
