import { useEffect, useState } from "react";
import { ApiError, type Duty, type Me, call, get, post } from "../../api";
import { Icon, type IconName } from "../../icons";
import { useModule } from "../../modules";
import { Button, LinkButton, Loaded, Section, messageOf, monthDay, shortDate, todayInKorea, useAction, useLoad, useToast } from "../../ui";
import { shiftDay, sundayBefore } from "../DayPicker";
import { DUTY } from "../duties";

interface Request {
  held_on: string;
  kind: Duty["kind"] | "homeroom";
  /** 반의 대타일 때만 있다. */
  id: number | null;
  name: string;
  taken_name: string | null;
  can_take: boolean;
  /** 내가 맡은 대타. */
  mine: boolean;
}
export interface Cover {
  /** 내가 담임인 반. */
  my_classes: string[];
  /** 내가 못 오는 날. */
  mine: string[];
  away: { held_on: string; teacher: string }[];
  requests: Request[];
}

const MONTHS_SHOWN = 3;
const WEEKS = 52;
const iconOf = (kind: Request["kind"]): IconName => (kind === "homeroom" ? "users-round" : DUTY[kind].icon);
const titleOf = (request: Request) => `${monthDay(request.held_on)} ${request.name}`;
const pathOf = (request: Request) =>
  request.kind === "homeroom" ? `/cover/classes/${request.id}/take` : `/cover/duties/${request.held_on}/${request.kind}/take`;
const isMyRoomToday = ({ kind, mine, held_on }: Request) => kind === "homeroom" && mine && held_on === todayInKorea();

/** onMe는 오늘 맡은 반이 바뀌었을 때 메뉴를 새로 맞춘다. */
export function CoverScreen({ me, onMe }: { me: Me; onMe: () => Promise<void> }) {
  const [load, reload] = useLoad<Cover>("/cover");
  const [plan, reloadPlan] = useLoad<Duty[]>("/duties");
  /** 한발 늦게 누른 자리. 목록에서 사라지므로 까닭을 남겨 둔다. */
  const [late, setLate] = useState<string | null>(null);
  const toast = useToast();
  const { busy, run } = useAction();
  const refresh = async () => {
    await Promise.all([reload(), reloadPlan()]);
  };
  const duties = plan.state === "ready" ? plan.data.filter((duty) => duty.teacher_id === me.id) : [];

  const setAway = (day: string, away: boolean) =>
    run(async () => {
      await (away ? post("/cover/away", { held_on: day }) : call("DELETE", `/cover/away/${day}`));
      const { my_classes, requests } = await get<Cover>("/cover");
      const mine = [
        ...duties.filter((duty) => duty.held_on === day).map((duty) => DUTY[duty.kind].name),
        ...my_classes.map((name) => `${name} 담임`).filter((name) => requests.some((each) => each.held_on === day && each.name === name)),
      ];
      await refresh();
      toast({
        text: away
          ? `${monthDay(day)}을 못 오는 날로 등록했습니다.${mine.length > 0 ? ` ${mine.join(", ")} 대타를 찾습니다.` : ""}`
          : `${monthDay(day)} 등록을 취소했습니다.`,
        undo: () => void setAway(day, !away),
      });
    });
  const take = (request: Request) =>
    run(async () => {
      setLate(null);
      try {
        await post(pathOf(request));
        toast({ text: `${titleOf(request)}, 맡아 주셔서 감사합니다.`, undo: () => void giveBack(request) });
      } catch (error) {
        if (!(error instanceof ApiError && error.status === 409)) throw error;
        setLate(`${titleOf(request)}: ${messageOf(error)}`);
      }
      await refresh();
    });
  const giveBack = (request: Request) =>
    run(async () => {
      await call("DELETE", pathOf(request));
      await refresh();
      toast({ text: `${titleOf(request)}, 수락을 취소했습니다. 다른 선생님에게 다시 요청합니다.` });
    });
  const covering = load.state === "ready" ? load.data.requests.some(isMyRoomToday) : null;
  useEffect(() => {
    if (covering !== null && covering !== (me.covering !== null)) void onMe().catch(() => undefined);
  }, [covering, me.covering, onMe]);

  return (
    <div className="mx-auto w-full max-w-208">
      <Loaded load={load} retry={reload}>
        {({ my_classes, mine, away, requests }) => (
          <>
            <Section title="도움이 필요한 자리" icon="hand-heart">
              {late && (
                <p role="status" className="mb-2 flex items-start gap-3 rounded-2xl bg-leaf px-4 py-3 leading-snug">
                  <Icon name="users-round" className="mt-0.5 size-5 text-button" />
                  {late}
                </p>
              )}
              {requests.length === 0 ? (
                <p className="border-y border-line py-5 text-soft">지금은 대타가 필요한 자리가 없습니다.</p>
              ) : (
                <ul className="divide-y divide-line border-y border-line">
                  {requests.map((request) => (
                    <li key={`${request.held_on}-${request.kind}-${request.id}`} className="flex min-h-17 flex-wrap items-center gap-x-4 gap-y-1.5 py-2 leading-snug">
                      <Icon name={iconOf(request.kind)} className="size-6 text-button" />
                      <span className="min-w-36 flex-1">
                        <b className="block text-lg font-semibold">{request.name}</b>
                        <span className="text-soft">{shortDate(request.held_on)}</span>
                        {request.kind === "homeroom" && request.can_take && my_classes.length > 0 && (
                          <span className="block">내 반({my_classes.join(", ")})과 함께 맡습니다.</span>
                        )}
                      </span>
                      {request.can_take ? (
                        <Button tone="plain" icon="check" disabled={busy} onClick={() => void take(request)}>
                          대타 수락
                        </Button>
                      ) : (
                        <Holder request={request} busy={busy} onGiveBack={() => void giveBack(request)} away={mine.includes(request.held_on)} other={requests.find((each) => each.mine && each.held_on === request.held_on)} job={duties.find((duty) => duty.held_on === request.held_on)} />
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </Section>
            <Section
              title="내가 못 오는 날"
              icon="calendar-x-2"
              action={
                <LinkButton tone="text" href="#/worship">
                  전체 순서
                </LinkButton>
              }
            >
              <p className="mb-3 text-soft">못 오는 주일을 누르면 바로 등록되고, 맡은 순서의 대타를 앱이 찾습니다. 한 번 더 누르면 취소됩니다.</p>
              <Sundays away={mine} duties={duties} busy={busy} onPick={setAway} />
            </Section>
            {away.length > 0 && (
              <Section title="선생님들이 못 오는 날" icon="users-round">
                <ul className="divide-y divide-line border-y border-line">
                  {[...new Set(away.map((each) => each.held_on))].map((day) => (
                    <li key={day} className="flex min-h-13 flex-wrap items-center gap-x-5 py-2">
                      <span className="min-w-28 text-soft">{shortDate(day)}</span>
                      <span className="font-medium">{away.filter((each) => each.held_on === day).map((each) => `${each.teacher} 선생님`).join(", ")}</span>
                    </li>
                  ))}
                </ul>
              </Section>
            )}
          </>
        )}
      </Loaded>
    </div>
  );
}

interface HolderProps {
  request: Request;
  away: boolean;
  /** 같은 날 내가 이미 맡은 반의 대타. */
  other?: Request;
  /** 같은 날 내가 맡은 기도나 광고. */
  job?: Duty;
  busy: boolean;
  onGiveBack: () => void;
}

function Holder({ request, away, other, job, busy, onGiveBack }: HolderProps) {
  const safety = useModule("safety");
  if (request.mine)
    return (
      <span className="flex flex-wrap items-center gap-2">
        <span className="rounded-full bg-leaf px-3 text-base leading-8 font-semibold">내가 맡음</span>
        {isMyRoomToday(request) && (
          <LinkButton icon="clipboard-check" href="#/attendance">
            출석 체크
          </LinkButton>
        )}
        {isMyRoomToday(request) && safety && (
          <LinkButton icon="shield-plus" href="#/safety">
            안전 카드
          </LinkButton>
        )}
        <Button tone="text" disabled={busy} onClick={onGiveBack}>
          수락 취소
        </Button>
      </span>
    );
  if (request.taken_name) return <span className="rounded-full bg-leaf px-3 text-base leading-8 font-medium">{request.taken_name} 선생님이 맡음</span>;
  if (away) return <span className="text-soft">내가 못 오는 날, 대타를 찾는 중</span>;
  if (other && request.kind === "homeroom") return <span className="text-soft">같은 날 {other.name} 대타를 맡고 있음</span>;
  if (job && request.kind !== "homeroom") return <span className="text-soft">같은 날 {DUTY[job.kind].name} 순서를 맡고 있음</span>;
  return <span className="text-soft">다른 선생님의 답을 기다리는 중</span>;
}

/** 주일만 모은 달력. 고를 수 없는 날은 나오지 않는다. */
function Sundays({ away, duties, busy, onPick }: { away: string[]; duties: Duty[]; busy: boolean; onPick: (day: string, away: boolean) => void }) {
  const [more, setMore] = useState(false);
  const today = todayInKorea();
  const first = sundayBefore(shiftDay(today, 6));
  const days = Array.from({ length: WEEKS }, (_, week) => shiftDay(first, week * 7));
  const months = [...new Set(days.map((day) => day.slice(0, 7)))];
  return (
    <>
      <div className="grid grid-cols-3 gap-x-6 gap-y-5 tight:grid-cols-2 phone:grid-cols-1">
        {months.slice(0, more ? undefined : MONTHS_SHOWN).map((month) => (
          <div key={month} role="group" aria-label={`${Number(month.slice(5))}월의 주일`}>
            <p className="mb-1.5 font-semibold">
              {month.slice(0, 4)}년 {Number(month.slice(5))}월
            </p>
            <div className="grid grid-cols-3 gap-1.5 phone:grid-cols-4">
              {days
                .filter((day) => day.startsWith(month))
                .map((day) => {
                  const off = away.includes(day);
                  const jobs = duties.filter((duty) => duty.held_on === day).map((duty) => DUTY[duty.kind].name);
                  return (
                    <button
                      key={day}
                      type="button"
                      disabled={busy}
                      aria-pressed={off}
                      className="press flex min-h-16 flex-col items-center justify-center rounded-xl px-1 leading-snug tabular-nums inset-ring inset-ring-rim hover:bg-paper disabled:opacity-100 aria-pressed:bg-leaf-deep aria-pressed:font-semibold aria-pressed:inset-ring-button"
                      onClick={() => onPick(day, !off)}
                    >
                      {Number(day.slice(8))}일
                      {(off || jobs.length > 0) && <span className={`text-base ${off ? "" : "text-soft"}`}>{off ? "못 옴" : jobs.join(", ")}</span>}
                    </button>
                  );
                })}
            </div>
          </div>
        ))}
      </div>
      <Button tone="text" className="mt-3 -ml-3" aria-expanded={more} onClick={() => setMore(!more)}>
        {more ? "접기" : "이후 달 표시"}
      </Button>
    </>
  );
}

/** 순서 화면에서 쓴다. 읽을 때 서버가 못 오는 날과 대타 요청을 새로 맞춘다. */
export const readAway = async () => (await get<Cover>("/cover")).mine;
