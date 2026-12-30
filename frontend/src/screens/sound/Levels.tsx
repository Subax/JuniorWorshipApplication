import { useEffect, useState } from "react";
import { call, post } from "../../api";
import { Icon } from "../../icons";
import { Button, Dock, LinkButton, Section, momentOf, useAction, useToast } from "../../ui";
import { type Channel, LOUDNESS_HINT, type Move, type SoundInfo, db, loudness, moveText } from "./data";

/** 승인은 이 시간 안에 방송실 도우미가 받아 가야 적용된다. */
const VALID_MS = 10_000;

interface Props {
  sound: SoundInfo;
  /** 서버와 끊겨 마지막 화면만 남은 상태. */
  lost: boolean;
  reload: () => Promise<void>;
}

/** 채널마다의 볼륨 제안. 시작은 사람이 누르고, 승인한 하나만 콘솔에 전달된다. */
export function Levels({ sound, lost, reload }: Props) {
  const { service, channels, moves, limits, can_edit, backup } = sound;
  const connected = !!sound.console?.connected;
  const [more, setMore] = useState(false);
  const toast = useToast();
  const { busy, run } = useAction();
  if (channels.length === 0 && !can_edit) return null;
  return (
    <>
      <Section title="볼륨 조절 제안" icon="sliders-horizontal">
        <p className="mb-3 text-soft">
          한 번에 {limits.step_db}dB, 예배를 시작할 때의 볼륨에서 위아래 {limits.span_db}dB까지만 제안합니다. 전체 볼륨과 마이크 전원은 콘솔에서만 바꿉니다.
        </p>
        {!service && can_edit && channels.length > 0 && (
          <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl bg-paper py-2.5 pr-2.5 pl-5 leading-snug">
            <p className="min-w-48 flex-1">{connected ? "예배를 시작할 때 누르면 지금 볼륨이 기준이 됩니다." : "음향 콘솔이 연결되면 시작할 수 있습니다."}</p>
            <Button
              tone="plain"
              icon="play"
              disabled={busy || !connected || lost}
              onClick={() =>
                run(async () => {
                  await post("/sound/service");
                  await reload();
                  toast({ text: "볼륨 조절 제안을 시작했습니다." });
                })
              }
            >
              제안 시작
            </Button>
          </div>
        )}
        {channels.length === 0 ? (
          <div className="flex flex-wrap items-center justify-between gap-3 border-y border-line py-3">
            <p className="text-soft">등록한 채널이 없습니다.</p>
            <LinkButton href="#/sound/setup">채널 등록</LinkButton>
          </div>
        ) : (
          <ul className="divide-y divide-line border-y border-line">
            {channels.map((channel) => (
              <Row
                key={channel.id}
                channel={channel}
                move={service ? moves.find((move) => move.number === channel.number) : undefined}
                running={service !== null}
                editable={can_edit && !lost}
                approvable={backup !== null}
                reload={reload}
              />
            ))}
          </ul>
        )}
        {moves.length > 0 && (
          <>
            <Button tone="text" className="mt-2 -ml-3" aria-expanded={more} onClick={() => setMore(!more)}>
              오늘의 조절 기록 {moves.length}건
            </Button>
            {more && (
              <ol className="divide-y divide-line border-y border-line">
                {moves.map((move) => (
                  <li key={move.id} className="flex flex-wrap gap-x-4 py-2.5 leading-snug">
                    <span className="text-soft">{momentOf(move.approved_at).split(" ").slice(2).join(" ")}</span>
                    <b className="font-semibold">{channels.find(({ number }) => number === move.number)?.name ?? `${move.number}번`}</b>
                    <span className="tabular-nums">
                      {db(move.from_db)}에서 {db(move.to_db)}
                    </span>
                    <span className="text-soft">
                      {RESULTS[move.state]}, {move.teacher} 선생님
                    </span>
                  </li>
                ))}
              </ol>
            )}
          </>
        )}
      </Section>
      {service && can_edit && (
        <Dock>
          <div className="min-w-48 flex-1 leading-snug">
            <p className="font-semibold">예배 중, 볼륨 조절 제안을 받고 있습니다</p>
            <p className="text-soft">정지하면 콘솔은 지금 볼륨을 유지합니다.</p>
          </div>
          <Button
            tone="danger"
            icon="circle-stop"
            className="min-h-16 bg-danger! px-8 text-xl text-white! phone:w-full"
            disabled={busy}
            onClick={() =>
              run(async () => {
                await call("DELETE", "/sound/service");
                await reload();
                toast({ text: "조절을 정지했습니다. 콘솔의 볼륨은 그대로입니다." });
              })
            }
          >
            조절 정지
          </Button>
        </Dock>
      )}
    </>
  );
}

const RESULTS: Record<Move["state"], string> = {
  approved: "승인함",
  sent: "콘솔에 전달함",
  applied: "조절 완료",
  refused: "적용하지 않음",
  expired: "시간이 지나 취소됨",
  unknown: "결과를 알 수 없음",
};

function Row({
  channel,
  move,
  running,
  editable,
  approvable,
  reload,
}: {
  channel: Channel;
  move?: Move;
  running: boolean;
  editable: boolean;
  approvable: boolean;
  reload: () => Promise<void>;
}) {
  const [text, setText] = useState("");
  /** 이 기기에서 승인한 순간. 기기의 시계가 서버와 달라도 남은 시간이 맞는다. */
  const [approved, setApproved] = useState<{ id: number; at: number } | null>(null);
  const { busy, run } = useAction();
  const level = loudness(text);
  const change = channel.change_db;
  /** 콘솔에서 손을 댔거나 적용에 실패한 채널은 이 예배 동안 제안하지 않는다. */
  const stopped = channel.note.startsWith("조절 중지");
  const at = move && (approved?.id === move.id ? approved.at : Date.parse(move.approved_at));
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2.5 py-3.5 leading-snug">
      <div className="min-w-52 flex-1">
        <p className="text-lg font-semibold">
          <span className="mr-2 font-normal text-soft">{channel.number}번</span>
          {channel.name}
        </p>
        <p className="tabular-nums">
          지금 {channel.level_db === null ? "모름" : db(channel.level_db)}, 목표 {channel.target_db === null ? "없음" : db(channel.target_db)}
        </p>
        <p className={stopped ? "mt-1 flex w-fit items-center gap-1.5 rounded-full bg-sun px-3 text-base leading-8 font-medium text-sun-ink" : "text-soft"}>
          {stopped && <Icon name="triangle-alert" className="size-4.5" />}
          {channel.note}
        </p>
        {move && !stopped && <Progress key={move.id} move={move} at={at!} />}
      </div>
      {running && editable && !stopped && (
        <form
          className="flex items-end gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (level === null) return;
            void run(async () => {
              await call("PUT", `/sound/channels/${channel.id}/level`, { level_db: level });
              setText("");
              await reload();
            });
          }}
        >
          <label>
            <span className="block text-base text-soft">지금 크기</span>
            <span className="relative block w-26">
              <input
                inputMode="decimal"
                aria-label={`${channel.name}의 지금 크기`}
                title={LOUDNESS_HINT}
                className="field pr-10 pl-7 tabular-nums"
                value={text}
                onChange={(event) => setText(event.target.value)}
              />
              <span aria-hidden className="absolute inset-y-0 left-3 flex items-center">−</span>
              <span aria-hidden className="absolute inset-y-0 right-3 flex items-center text-soft">dB</span>
            </span>
          </label>
          <Button type="submit" tone="plain" disabled={busy || level === null}>
            입력
          </Button>
        </form>
      )}
      {editable && change !== null && (
        <Button
          tone="plain"
          icon={change > 0 ? "arrow-up" : "arrow-down"}
          className="min-h-13 inset-ring-2 inset-ring-button! phone:w-full"
          disabled={busy || !approvable}
          onClick={() =>
            run(async () => {
              const { id } = await post<{ id: number }>("/sound/moves", { channel_id: channel.id, change_db: change });
              setApproved({ id, at: Date.now() });
              await reload();
            })
          }
        >
          {moveText(change)} 승인
        </Button>
      )}
    </li>
  );
}

/** 마지막 승인이 어떻게 됐는지. 전달되기 전에는 남은 시간을 보여 준다. */
function Progress({ move, at }: { move: Move; at: number }) {
  const open = move.state === "approved";
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (!open) return;
    const timer = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(timer);
  }, [open]);
  const left = Math.ceil((at + VALID_MS - now) / 1000);
  const moved = `${moveText(move.to_db - move.from_db)}`;
  if (open && left > 0)
    return (
      <p role="status" className="mt-1 font-semibold">
        {moved} 승인함. 콘솔에 전달하는 중, {Math.min(left, VALID_MS / 1000)}초 남음
      </p>
    );
  if (move.state === "applied") return <p className="mt-1 text-soft">마지막 조절: {moved}, 지금 볼륨 {db(move.to_db)}</p>;
  if (move.state === "sent") return <p role="status" className="mt-1 font-semibold">{moved}, 콘솔에서 조절하는 중</p>;
  return (
    <p role="status" className="mt-1 text-soft">
      {open || move.state === "expired" ? `${moved}: 10초 안에 전달되지 않아 취소했습니다.` : `${moved}: ${move.problem ?? RESULTS[move.state]}`}
    </p>
  );
}
