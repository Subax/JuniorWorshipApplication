import { useEffect, useRef, useState } from "react";
import { call, post } from "../../api";
import { Icon } from "../../icons";
import { useWidth } from "../../screen";
import { Button, Field, LinkButton, Loaded, Notice, Problem, Section, useAttempt, useLoad } from "../../ui";
import { PASSWORD_MS, useIdle } from "../LeaveDialog";
import { PinPad, usePin } from "../PinPad";
import { Away, type Happening, Points, Roll, useCounts } from "./Check";

/** 만지지 않으면 이 시간 뒤에 잠그고 아이들 화면으로 돌아간다. 서버도 같은 시간에 이름을 닫는다. */
const IDLE_MS = 5 * 60_000;
/** 만지는 동안 이 간격으로만 서버에 알린다. */
const KEEP_MS = 10_000;

const goHome = () => (location.hash = "#/");

/** 선생님을 확인한 동안에만 열린다. 화면을 떠나거나 다시 열면 서버에서도 닫는다. */
function useUnlocked() {
  const [open, setOpen] = useState(false);
  useIdle(goHome, open ? IDLE_MS : PASSWORD_MS);
  useEffect(() => {
    const close = () => void call("DELETE", "/tablet/events/unlock").catch(() => undefined);
    close();
    return close;
  }, []);
  const kept = useRef(0);
  useEffect(() => {
    if (!open) return;
    kept.current = Date.now();
    const touched = () => {
      if (Date.now() - kept.current < KEEP_MS) return;
      kept.current = Date.now();
      // 연결이 잠시 단절된 것으로는 잠그지 않는다.
      void post<{ open: boolean }>("/tablet/events/keep").then((answer) => setOpen(answer.open), () => undefined);
    };
    addEventListener("pointerdown", touched);
    return () => removeEventListener("pointerdown", touched);
  }, [open]);
  return { open, unlock: () => setOpen(true) };
}

/** 태블릿에서 선생님이 쓰는 인원 확인. 아이들 화면과 바탕색과 모양이 달라 섞이지 않는다. path는 주소에서 check 뒤에 붙은 값. */
export function CheckTablet({ path: [eventId, kind, point], dedicated }: { path: string[]; dedicated: boolean }) {
  const { open, unlock } = useUnlocked();
  const { load, reload, away } = useCounts<Happening[]>("/tablet/events");
  const { phone, tight } = useWidth();

  const events = load.state === "ready" ? load.data : [];
  const event = events.find(({ id }) => `${id}` === eventId);
  const picked = open && event?.points.find((each) => each.kind === kind && `${each.id}` === point);
  return (
    <main data-phone={phone || undefined} data-tight={tight || undefined} className="flex h-dvh flex-col bg-white">
      <header className="flex min-h-16 shrink-0 flex-wrap items-center gap-x-3 border-b-4 border-button bg-white px-4 py-2">
        <a href={picked ? "#/check" : "#/"} className="press flex min-h-12 items-center gap-1 rounded-xl px-2 font-semibold text-button">
          <Icon name="chevron-left" />
          {picked ? "목록" : "아이들 화면"}
        </a>
        <h1 className="flex-1 text-xl leading-tight font-bold tracking-tight">{event?.name ?? "인원 확인"}</h1>
        <span className="inline-flex min-h-8 items-center gap-1.5 rounded-full bg-ink px-3 text-base font-semibold text-white">
          <Icon name="user-round" className="size-4.5" />
          선생님 화면
        </span>
      </header>
      <div key={`${eventId}/${kind}/${point}`} className="relative flex min-h-0 flex-1 flex-col overflow-y-auto overscroll-contain px-7 py-6 phone:px-5 phone:pt-5">
        <Loaded load={load} retry={reload}>
          {() =>
            events.length === 0 ? (
              <Notice icon="tent" title="오늘은 진행 중인 행사가 없습니다.">
                <LinkButton href="#/">아이들 화면</LinkButton>
              </Notice>
            ) : !open ? (
              <Unlock dedicated={dedicated} onOpen={unlock} />
            ) : event && picked ? (
              <Roll eventId={event.id} point={picked} away={away} />
            ) : (
              <>
                {away && <Away />}
                {events.map(({ id, name, points }) => (
                  <Section key={id} title={name} icon="tent">
                    <Points points={points} base={`#/check/${id}`} />
                  </Section>
                ))}
              </>
            )
          }
        </Loaded>
      </div>
    </main>
  );
}

/** 공용 비밀번호를 먼저 묻는다. 정하지 않았거나 잠겼으면 선생님의 비밀번호로 연다. */
function Unlock({ dedicated, onOpen }: { dedicated: boolean; onOpen: () => void }) {
  const pin = usePin();
  const [own, setOwn] = useState(false);
  const { busy, problem, attempt } = useAttempt();
  if (pin.reading) return <Notice title="불러오는 중" />;
  if (own || !pin.usable) return <PasswordForm dedicated={dedicated} locked={pin.locked} onOpen={onOpen} onPin={pin.usable ? () => setOwn(false) : undefined} />;
  const send = (entered: string) =>
    attempt(async () => {
      try {
        await post("/tablet/events/unlock", { pin: entered });
      } catch (error) {
        await pin.reload();
        throw error;
      }
      onOpen();
    });
  return (
    <div className="mx-auto w-full max-w-md">
      <h2 className="text-2xl font-bold tracking-tight">선생님 확인</h2>
      <p className="mt-2 mb-5 text-soft">태블릿 공용 비밀번호로 열립니다. 5분 동안 만지지 않으면 다시 잠깁니다.</p>
      <PinPad busy={busy} onEnter={send} />
      <Problem>{problem}</Problem>
      <Button tone="text" className="mt-3 w-full" onClick={() => setOwn(true)}>
        선생님 비밀번호
      </Button>
    </div>
  );
}

interface PasswordProps {
  dedicated: boolean;
  /** 공용 비밀번호가 잠겨 이 칸이 나왔다. */
  locked: boolean;
  onOpen: () => void;
  onPin?: () => void;
}

/** 학생용 화면을 연 선생님은 비밀번호만 입력한다. 교회에 두는 태블릿은 연 선생님이 없어 아이디도 받는다. */
function PasswordForm({ dedicated, locked, onOpen, onPin }: PasswordProps) {
  const [other, setOther] = useState(dedicated);
  const [loginId, setLoginId] = useState("");
  const [password, setPassword] = useState("");
  const { busy, problem, submit } = useAttempt();
  const send = submit(async () => {
    try {
      await post("/tablet/events/unlock", { login_id: other ? loginId.trim() : null, password });
    } catch (error) {
      setPassword("");
      throw error;
    }
    onOpen();
  });
  return (
    <form onSubmit={send} className="mx-auto w-full max-w-md space-y-5">
      <div>
        <h2 className="text-2xl font-bold tracking-tight">선생님 확인</h2>
        <p className="mt-2 text-soft">
          {locked && "공용 비밀번호는 여러 번 틀려 잠시 잠겼습니다. "}
          {other ? "선생님의 아이디와 비밀번호로 열립니다." : "이 화면을 연 선생님의 비밀번호로 열립니다."} 5분 동안 만지지 않으면 다시 잠깁니다.
        </p>
      </div>
      {/* 아이들이 쓰는 기기라서 저장된 비밀번호를 자동으로 채우지 않게 한다. */}
      {other && <Field label="아이디" autoComplete="off" autoCapitalize="none" required value={loginId} onChange={(event) => setLoginId(event.target.value)} />}
      <Field label="비밀번호" type="password" autoComplete="new-password" required value={password} onChange={(event) => setPassword(event.target.value)} />
      <Problem>{problem}</Problem>
      <Button type="submit" disabled={busy} className="w-full">
        인원 확인 열기
      </Button>
      {!dedicated && (
        <Button tone="text" className="w-full" onClick={() => setOther(!other)}>
          {other ? "화면을 연 선생님" : "다른 선생님"}
        </Button>
      )}
      {onPin && (
        <Button tone="text" className="w-full" onClick={onPin}>
          공용 비밀번호
        </Button>
      )}
    </form>
  );
}

/** 행사 날에만 아이들 화면의 위쪽에 나오는 작은 길. */
export function CheckLink() {
  const [load] = useLoad<Happening[]>("/tablet/events");
  if (load.state !== "ready" || load.data.length === 0) return null;
  return (
    <a href="#/check" className="press inline-flex min-h-12 items-center gap-2 rounded-full bg-white px-5 text-lg font-semibold shadow-[0_0_0_1px_var(--color-rim)]">
      <Icon name="list-checks" className="size-5.5 text-button" />
      선생님용 인원 확인
    </a>
  );
}
