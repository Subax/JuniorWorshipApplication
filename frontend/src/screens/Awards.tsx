import { useEffect, useRef, useState } from "react";
import { type AwardKind, type Ballot, type Church, type Me, call } from "../api";
import { Icon, type IconName } from "../icons";
import { Private } from "../privacy";
import { Button, Field, Loaded, Notice, Section, todayInKorea, useAction, useLoad, useToast } from "../ui";

const AWARDS: { kind: AwardKind; icon: IconName; emoji: string; name: string; note: string }[] = [
  { kind: "perfect", icon: "award", emoji: "🏅", name: "개근상", note: "한 주도 빠지지 않은 친구" },
  { kind: "on_time", icon: "clock", emoji: "⏰", name: "정시 출석상", note: "매주 예배 시작 전에 온 친구" },
  { kind: "attitude", icon: "hand-heart", emoji: "🌟", name: "예배 태도상", note: "예배를 기쁘게 드린 친구" },
];

export function AwardsScreen({ church, me }: { church: Church; me: Me }) {
  const [month, setMonth] = useState(() => todayInKorea().slice(0, 7));
  const [load, reload] = useLoad<Ballot>(`/awards/${month}`);
  return (
    <div className="mx-auto w-full max-w-160">
      <Field label="달" type="month" value={month} onChange={(e) => e.target.value && setMonth(e.target.value)} />
      <div className="mt-6">
        <Loaded load={load} retry={reload}>
          {(ballot) =>
            ballot.sundays === 0 ? (
              <Notice icon="award" title="이 달에는 아직 주일 출석 기록이 없습니다." />
            ) : (
              <Decide key={month} month={month} ballot={ballot} church={church} me={me} reload={reload} />
            )
          }
        </Loaded>
      </div>
    </div>
  );
}

function Decide({
  month,
  ballot,
  church,
  me,
  reload,
}: {
  month: string;
  ballot: Ballot;
  church: Church;
  me: Me;
  reload: () => Promise<void>;
}) {
  const [chosen, setChosen] = useState(() => new Set(ballot.winners.map((w) => `${w.kind}:${w.id}`)));
  const [ceremony, setCeremony] = useState(false);
  const toast = useToast();
  const { busy, run } = useAction();
  const admin = me.role === "admin";

  const toggle = (key: string) =>
    setChosen((now) => {
      const next = new Set(now);
      if (!next.delete(key)) next.add(key);
      return next;
    });

  return (
    <>
      <p className="mb-4 text-soft">주일 {ballot.sundays}번의 기록으로 모은 후보입니다.</p>
      {AWARDS.map((award) => (
        <Section key={award.kind} icon={award.icon} title={award.name}>
          {ballot.candidates[award.kind].length === 0 ? (
            <p className="text-soft">후보가 없습니다.</p>
          ) : (
            <ul className="flex flex-wrap gap-2">
              {ballot.candidates[award.kind].map((person) => {
                const key = `${award.kind}:${person.id}`;
                return (
                  <li key={key}>
                    <button
                      type="button"
                      aria-pressed={chosen.has(key)}
                      disabled={!admin}
                      onClick={() => toggle(key)}
                      className="press inline-flex min-h-12 items-center gap-1.5 rounded-full px-5 font-semibold inset-ring inset-ring-rim aria-pressed:bg-leaf-deep aria-pressed:inset-ring-button"
                    >
                      {chosen.has(key) && <Icon name="check" className="size-4.5" />}
                      <Private>{person.name}</Private>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </Section>
      ))}
      <div className="mt-8 flex flex-wrap gap-3">
        {admin && (
          <Button
            disabled={busy}
            onClick={() =>
              run(async () => {
                const winners = [...chosen].map((key) => {
                  const [kind, id] = key.split(":");
                  return { kind, student_id: Number(id) };
                });
                await call("PUT", `/awards/${month}`, { winners });
                await reload();
                toast({ text: "수상자를 저장했습니다." });
              })
            }
          >
            수상자 확정
          </Button>
        )}
        <Button tone="plain" icon="play" disabled={ballot.winners.length === 0} onClick={() => setCeremony(true)}>
          시상식 시작
        </Button>
      </div>
      {ceremony && <Ceremony ballot={ballot} church={church} month={month} onClose={() => setCeremony(false)} />}
    </>
  );
}

function Ceremony({
  ballot,
  church,
  month,
  onClose,
}: {
  ballot: Ballot;
  church: Church;
  month: string;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [index, setIndex] = useState(0);
  const slides = AWARDS.flatMap((award) => {
    const names = ballot.winners.filter((w) => w.kind === award.kind).map((w) => w.name);
    return names.length > 0 ? [{ ...award, names: null }, { ...award, names }] : [];
  });
  const slide = slides[index - 1];
  const last = index > slides.length;

  useEffect(() => dialog.current?.showModal(), []);

  const next = () => (last ? dialog.current?.close() : setIndex(index + 1));

  return (
    <dialog
      ref={dialog}
      aria-label="시상식"
      onClose={onClose}
      onKeyDown={(e) => {
        if (e.key === "ArrowRight") next();
        if (e.key === "ArrowLeft") setIndex(Math.max(0, index - 1));
      }}
      className="m-0 h-dvh max-h-none w-full max-w-none overflow-hidden bg-main text-ink"
    >
      <button type="button" autoFocus onClick={next} className="relative flex size-full flex-col items-center justify-center p-8">
        {church.motto && (
          <span
            aria-hidden
            lang="en"
            className="absolute inset-x-0 bottom-6 text-center text-[6.5vw] leading-none font-black whitespace-nowrap text-white/40"
          >
            {church.motto}
          </span>
        )}
        <span aria-live="polite" className="relative flex flex-col items-center gap-[3vh] text-center">
          <span aria-hidden className="text-[16vh] leading-none">
            {last ? "👏" : (slide?.emoji ?? "🏆")}
          </span>
          <span className="text-[9vmin] leading-tight font-extrabold">
            {last ? "모두 축하해요!" : slide ? slide.name : `${Number(month.slice(5))}월 시상식`}
          </span>
          {slide && !slide.names && <span className="text-[4.5vmin]">{slide.note}</span>}
          {slide?.names && (
            <span className="flex flex-wrap justify-center gap-[2vmin]">
              {slide.names.map((name) => (
                <span key={name} className="rounded-full bg-white px-[4vmin] py-[1.5vmin] text-[7vmin] font-extrabold">
                  {name}
                </span>
              ))}
            </span>
          )}
        </span>
      </button>
    </dialog>
  );
}
