import { useEffect, useState } from "react";
import { type Church, type Duty, type Me, post } from "../api";
import { Icon } from "../icons";
import { Button, LinkButton, Loaded, shortDate, useAction, useLoad, useToast } from "../ui";
import { readAway } from "./cover/Cover";
import { useOpens } from "../modules";
import { DUTY, dutyPath } from "./duties";

/** 기도와 광고 순서. 맡은 선생님이 여기에서 교체를 요청한다. */
export function WorshipScreen({ church, me }: { church: Church; me: Me }) {
  const [plan, reload] = useLoad<Duty[]>("/duties");
  const toast = useToast();
  const { busy, run } = useAction();
  /** 못 오는 날 등록을 쓰는 교회인지. 그때는 요청과 수락을 '일정과 대타'와 맞춘다. */
  const roster = church.modules.includes("roster");
  const cover = useOpens()("#/cover");
  const word = roster ? "대타" : "교체";
  const [away, setAway] = useState<string[]>([]);
  const match = async () => {
    if (roster) setAway(await readAway());
  };
  useEffect(() => void match().catch(() => undefined), []);
  const send = (duty: Duty, action: string, body: unknown, text: string) =>
    run(async () => {
      await post(`${roster && action === "take" ? "/cover" : ""}${dutyPath(duty)}/${action}`, body);
      await match();
      toast({ text });
      reload();
    });
  return (
    <div className="mx-auto w-full max-w-180">
      <h2 className="mb-2 text-xl font-bold tracking-tight">기도와 광고 순서</h2>
      {roster && cover && (
        <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl bg-paper py-2.5 pr-2.5 pl-5 leading-snug">
          <p className="min-w-48 flex-1">주일에 못 오시면 못 오는 날을 등록해 주세요. 맡은 순서의 대타를 앱이 찾습니다.</p>
          <LinkButton href="#/cover" icon="calendar-x-2">
            못 오는 날 등록
          </LinkButton>
        </div>
      )}
      <Loaded load={plan} retry={reload}>
        {(duties) => (
          <ul className="space-y-3">
            {[...new Set(duties.map((duty) => duty.held_on))].map((day) => (
              <li key={day} className="card px-5 py-3">
                <h3 className="font-semibold text-soft">{shortDate(day)}</h3>
                <ul>
                  {duties
                    .filter((duty) => duty.held_on === day)
                    .map((duty) => (
                      <li key={duty.kind} className="flex min-h-14 flex-wrap items-center gap-x-4 gap-y-1">
                        <Icon name={DUTY[duty.kind].icon} className="size-5.5 text-button" />
                        <span className="w-12 text-soft">{DUTY[duty.kind].name}</span>
                        <b className="font-semibold">{duty.teacher} 선생님</b>
                        {duty.swap_wanted && <span className="rounded-full bg-sun px-3 py-0.5 text-base font-semibold text-sun-ink">{word} 요청 중</span>}
                        <span className="ml-auto">
                          {duty.teacher_id === me.id && away.includes(duty.held_on) && cover ? (
                            <a href="#/cover" className="press flex min-h-11 items-center px-3 font-semibold text-button">
                              내가 못 오는 날
                            </a>
                          ) : duty.teacher_id === me.id ? (
                            <Button
                              tone="plain"
                              disabled={busy}
                              onClick={() =>
                                send(
                                  duty,
                                  "swap",
                                  { wanted: !duty.swap_wanted },
                                  duty.swap_wanted ? `${word} 요청을 취소했습니다.` : `다른 선생님들께 ${word}를 요청했습니다.`,
                                )
                              }
                            >
                              {duty.swap_wanted ? "요청 취소" : `${word} 요청`}
                            </Button>
                          ) : (
                            duty.swap_wanted && (
                              <Button
                                tone="plain"
                                disabled={busy}
                                onClick={() => send(duty, "take", undefined, "순서를 맡았습니다. 감사합니다.")}
                              >
                                {word} 수락
                              </Button>
                            )
                          )}
                        </span>
                      </li>
                    ))}
                </ul>
              </li>
            ))}
          </ul>
        )}
      </Loaded>
    </div>
  );
}
