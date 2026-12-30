import { useState } from "react";
import { type Award, type Ballot, type Church, type Me, call } from "../api";
import { Icon, type IconName } from "../icons";
import { Button, Field, Loaded, Notice, Section, todayInKorea, useAction, useLoad, useToast } from "../ui";
import { Ceremony } from "./ceremony/Ceremony";

/** 후보를 모으는 방법에 따라 정해지는 그림과 설명. 이름은 설정에서 바꿀 수 있다. */
const RULES: Record<Award["rule"], { icon: IconName; emoji: string; note: string }> = {
  perfect: { icon: "award", emoji: "🏅", note: "한 주도 빠지지 않은 친구" },
  on_time: { icon: "clock", emoji: "⏰", note: "매주 예배 시작 전에 온 친구" },
  attitude: { icon: "hand-heart", emoji: "🌟", note: "예배를 기쁘게 드린 친구" },
  choice: { icon: "gift", emoji: "🎉", note: "선생님들이 함께 고른 친구" },
};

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
  const candidates = (award: Award) => ballot.candidates[award.id] ?? [];

  const toggle = (key: string) =>
    setChosen((now) => {
      const next = new Set(now);
      if (!next.delete(key)) next.add(key);
      return next;
    });

  return (
    <>
      <p className="mb-4 text-soft">주일 {ballot.sundays}번의 기록으로 모은 후보입니다.</p>
      {ballot.kinds.map((award) => (
        <Section key={award.id} icon={RULES[award.rule].icon} title={award.name}>
          {candidates(award).length === 0 ? (
            <p className="text-soft">후보가 없습니다.</p>
          ) : (
            <ul className="flex flex-wrap gap-2">
              {candidates(award).map((person) => {
                const key = `${award.id}:${person.id}`;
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
                      {person.name}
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
      {ceremony && (
        <Ceremony
          prizes={ballot.kinds
            .map(({ id, name, rule }) => ({ id, name, ...RULES[rule], names: ballot.winners.filter((w) => w.kind === id).map((w) => w.name) }))
            .filter(({ names }) => names.length > 0)}
          church={church}
          month={month}
          onClose={() => setCeremony(false)}
        />
      )}
    </>
  );
}
