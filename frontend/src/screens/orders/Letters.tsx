import { type ReactNode, useEffect, useState } from "react";
import { post } from "../../api";
import { Bar, Button, Confirm, Loaded, Notice, Section, momentOf, useAction, useLoad, usePolling, useToast } from "../../ui";
import { Chip } from "./order";

interface Letter {
  id: number;
  /** 신청 번호. */
  number: number;
  name: string;
  text: string;
  state: "draft" | "waiting" | "sending" | "sent" | "failed" | "unsure";
  reason: string | null;
  send_after: string | null;
  sent_at: string | null;
  created_at: string;
}
/** 승인한 뒤 취소할 수 있는 시간(초). */
const WAIT = 10;
const MOVING_MS = 2_000;
const CALM_MS = 15_000;
const SENT_SHOWN = 20;

/** 보호자에게 보내는 신청 확인과 입금 확인. 사람이 볼 것을 위에 둔다. */
export function Letters({ can, onChanged }: { can: boolean; onChanged: () => Promise<void> }) {
  const [load, reload] = useLoad<Letter[]>("/orders/letters");
  const letters = load.state === "ready" ? load.data : [];
  usePolling(reload, letters.some(({ state }) => state === "waiting" || state === "sending") ? MOVING_MS : CALM_MS);
  const refresh = async () => {
    await Promise.all([reload(), onChanged()]);
  };
  return (
    <Loaded load={load} retry={reload}>
      {() =>
        letters.length === 0 ? (
          <Notice icon="message-square-text" title="아직 보낼 안내가 없습니다.">
            <p className="-mt-2 max-w-md text-soft">신청이 들어오거나 입금을 확인하면 보호자에게 보낼 안내가 이곳에 생깁니다.</p>
          </Notice>
        ) : (
          <Box letters={letters} can={can} refresh={refresh} />
        )
      }
    </Loaded>
  );
}

function Box({ letters, can, refresh }: { letters: Letter[]; can: boolean; refresh: () => Promise<void> }) {
  const [skipped, setSkipped] = useState<number[]>([]);
  const [dropping, setDropping] = useState<Letter | null>(null);
  const [all, setAll] = useState(false);
  const toast = useToast();
  const { busy, run } = useAction();
  const of = (...states: Letter["state"][]) => letters.filter((letter) => states.includes(letter.state));
  const stopped = of("unsure", "failed");
  const drafts = of("draft");
  const moving = of("waiting", "sending");
  const sent = of("sent");
  const chosen = drafts.filter(({ id }) => !skipped.includes(id));
  const act = (path: string, body: unknown, text: string) =>
    run(async () => {
      await post(`/orders/letters/${path}`, body);
      await refresh();
      toast({ text });
    });
  const resend = (letter: Letter) => act(`${letter.id}/resend`, { not_received: letter.state === "unsure" }, `${WAIT}초 뒤에 다시 보냅니다. 그 전에 취소할 수 있습니다.`);

  return (
    <>
      <div className="w-full max-w-184 pb-2">
        {stopped.length > 0 && (
          <Section title="확인 필요" icon="triangle-alert">
            <ul className="space-y-3">
              {stopped.map((letter) => (
                <Row key={letter.id} letter={letter} chip={<Chip tone="sun">{letter.state === "unsure" ? "결과 모름" : "보내지 못함"}</Chip>} note={letter.reason}>
                  {can && letter.state === "unsure" && (
                    <>
                      <Button tone="plain" icon="check" disabled={busy} onClick={() => act(`${letter.id}/settle`, undefined, "보낸 안내로 기록했습니다.")}>
                        발송 확인
                      </Button>
                      <Button tone="plain" icon="undo-2" disabled={busy} onClick={() => resend(letter)}>
                        미발송, 다시 보내기
                      </Button>
                    </>
                  )}
                  {can && letter.state === "failed" && (
                    <>
                      <Button tone="plain" icon="undo-2" disabled={busy} onClick={() => resend(letter)}>
                        다시 보내기
                      </Button>
                      <Button tone="text" className="text-danger" onClick={() => setDropping(letter)}>
                        발송 제외
                      </Button>
                    </>
                  )}
                </Row>
              ))}
            </ul>
          </Section>
        )}
        {moving.length > 0 && (
          <Section title="곧 보낼 안내" icon="clock">
            <ul className="space-y-3">
              {moving.map((letter) => (
                <Row key={letter.id} letter={letter} chip={<Countdown letter={letter} />} note={letter.reason}>
                  {can && letter.state === "waiting" && (
                    <Button tone="plain" icon="x" disabled={busy} onClick={() => act(`${letter.id}/cancel`, undefined, "발송을 취소했습니다. 이 안내는 보내지 않습니다.")}>
                      발송 취소
                    </Button>
                  )}
                </Row>
              ))}
            </ul>
          </Section>
        )}
        {drafts.length > 0 && (
          <Section title="승인 대기" icon="message-square-text">
            <p className="mb-3 text-soft">선생님이 확인한 뒤에 보내는 안내입니다.</p>
            <ul className="space-y-3">
              {drafts.map((letter) => (
                <Row
                  key={letter.id}
                  letter={letter}
                  check={
                    can && {
                      on: !skipped.includes(letter.id),
                      turn: (on) => setSkipped((now) => (on ? now.filter((id) => id !== letter.id) : [...now, letter.id])),
                    }
                  }
                >
                  {can && (
                    <Button tone="text" className="text-danger" onClick={() => setDropping(letter)}>
                      발송 제외
                    </Button>
                  )}
                </Row>
              ))}
            </ul>
          </Section>
        )}
        {sent.length > 0 && (
          <Section title="보낸 안내" icon="circle-check">
            <ul className="divide-y divide-line border-y border-line">
              {sent.slice(0, all ? undefined : SENT_SHOWN).map((letter) => (
                <li key={letter.id} className="flex flex-wrap items-baseline justify-between gap-x-4 py-2.5">
                  <span>
                    {letter.name}, 신청 {letter.number}번
                  </span>
                  {letter.sent_at && <span className="text-soft">{momentOf(letter.sent_at)}</span>}
                </li>
              ))}
            </ul>
            {sent.length > SENT_SHOWN && !all && (
              <Button tone="text" className="mt-2" onClick={() => setAll(true)}>
                모두 보기 {sent.length}건
              </Button>
            )}
          </Section>
        )}
      </div>
      {can && drafts.length > 0 && (
        <Bar title={`안내 ${chosen.length}건 선택`} note={`누르고 ${WAIT}초 동안은 취소할 수 있습니다.`}>
          <Button
            icon="message-circle"
            disabled={busy || chosen.length === 0}
            onClick={() => act("approve", { ids: chosen.map(({ id }) => id) }, `${WAIT}초 뒤에 ${chosen.length}건을 보냅니다.`)}
          >
            {chosen.length}건 발송
          </Button>
        </Bar>
      )}
      {dropping && (
        <Confirm
          title="이 안내를 보내지 않을까요?"
          action="발송 제외"
          onClose={() => setDropping(null)}
          onConfirm={async () => {
            await post(`/orders/letters/${dropping.id}/cancel`);
            await refresh();
            setDropping(null);
            toast({ text: "보낼 안내에서 제외했습니다." });
          }}
        >
          <p>
            신청 {dropping.number}번의 {dropping.name} 안내입니다. 제외하면 목록에서 사라지고 다시 보낼 수 없습니다. 신청은 그대로 남습니다.
          </p>
        </Confirm>
      )}
    </>
  );
}

function Row({
  letter,
  chip,
  note,
  check = false,
  children,
}: {
  letter: Letter;
  chip?: ReactNode;
  note?: string | null;
  check?: false | { on: boolean; turn: (on: boolean) => void };
  children?: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const title = (
    <b className="text-lg font-semibold">
      {letter.name}, 신청 {letter.number}번
    </b>
  );
  return (
    <li className="card px-5 py-3.5">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        {check ? (
          <label className="flex min-h-11 flex-1 items-center gap-3">
            <input type="checkbox" className="size-6 accent-button" checked={check.on} onChange={(event) => check.turn(event.target.checked)} />
            {title}
          </label>
        ) : (
          <p className="flex min-h-11 flex-1 items-center">{title}</p>
        )}
        {chip}
      </div>
      {note && <p className="leading-snug">{note}</p>}
      {open && <p className="mt-2 rounded-xl bg-paper p-4 whitespace-pre-line">{letter.text}</p>}
      <div className="mt-1 -ml-3 flex flex-wrap items-center gap-2">
        <Button tone="text" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "내용 접기" : "내용 보기"}
        </Button>
        <span className="ml-auto flex flex-wrap gap-2 empty:hidden">{children}</span>
      </div>
    </li>
  );
}

/** 보내기 전까지 남은 초. 발송 업체의 장애로 미룬 안내는 다음 시각을 알린다. */
function Countdown({ letter }: { letter: Letter }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(timer);
  }, []);
  if (letter.state === "sending" || !letter.send_after) return <Chip tone="plain">보내는 중</Chip>;
  const left = Math.ceil((new Date(letter.send_after).getTime() - now) / 1000);
  if (letter.reason && left > 0) return <Chip tone="plain">{momentOf(letter.send_after)} 다시 시도</Chip>;
  return <Chip tone="plain">{left > 0 ? <span className="tabular-nums">{Math.min(left, WAIT)}초 뒤 발송</span> : "발송 순서 대기"}</Chip>;
}
