import { type Duty, type Me, post } from "../api";
import { Icon } from "../icons";
import { Button, Loaded, shortDate, useAction, useLoad, useToast } from "../ui";
import { DUTY, dutyPath } from "./duties";

/** 기도와 광고 순서. 맡은 선생님이 여기에서 교체를 요청한다. */
export function WorshipScreen({ me }: { me: Me }) {
  const [plan, reload] = useLoad<Duty[]>("/duties");
  const toast = useToast();
  const { busy, run } = useAction();
  const send = (duty: Duty, action: string, body: unknown, text: string) =>
    run(async () => {
      await post(`${dutyPath(duty)}/${action}`, body);
      toast({ text });
      reload();
    });
  return (
    <div className="mx-auto w-full max-w-180">
      <h2 className="mb-2 text-xl font-bold tracking-tight">기도와 광고 순서</h2>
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
                        {duty.swap_wanted && <span className="rounded-full bg-sun px-3 py-0.5 text-base font-semibold text-sun-ink">교체 요청 중</span>}
                        <span className="ml-auto">
                          {duty.teacher_id === me.id ? (
                            <Button
                              tone="plain"
                              disabled={busy}
                              onClick={() =>
                                send(
                                  duty,
                                  "swap",
                                  { wanted: !duty.swap_wanted },
                                  duty.swap_wanted ? "교체 요청을 취소했습니다." : "다른 선생님들께 교체를 요청했습니다.",
                                )
                              }
                            >
                              {duty.swap_wanted ? "요청 취소" : "교체 요청"}
                            </Button>
                          ) : (
                            duty.swap_wanted && (
                              <Button
                                tone="plain"
                                disabled={busy}
                                onClick={() => send(duty, "take", undefined, "순서를 맡았습니다. 감사합니다.")}
                              >
                                교체 수락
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
