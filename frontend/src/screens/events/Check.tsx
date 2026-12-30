import { useEffect, useRef, useState } from "react";
import { call, post } from "../../api";
import { Icon } from "../../icons";
import { Private, useNameFor } from "../../privacy";
import { Actions, Button, Confirm, Dialog, Field, Loaded, Notice, Pill, Problem, Section, messageOf, shortDate, todayInKorea, useAttempt, useLoad, usePolling, useToast } from "../../ui";
import { Chip } from "../orders/order";
import { type Signup, isOn, mealName } from "./event";

/** 인원을 확인할 버스나 끼니. */
export interface Point {
  kind: "bus" | "meal";
  id: number;
  name: string;
  /** 끼니에만 있다. */
  day: string | null;
  expected: number;
  here: number;
}
/** 오늘 진행 중인 행사. 선생님과 태블릿이 함께 읽는다. */
export interface Happening {
  id: number;
  name: string;
  points: Point[];
}
interface Kid {
  number: number;
  name: string | null;
  grade: number | null;
  here: boolean;
}
/** 다른 기기에서 누른 것을 맞추는 간격. 인원수만 읽어서 조회 기록이 남지 않는다. */
const LOOK_MS = 5_000;

const nameOf = ({ day, name }: Point) => (day ? mealName({ day, name }) : name);

/** 인원수를 몇 초마다 읽는다. 연결이 잠시 단절되어도 마지막으로 읽은 내용을 그대로 두어, 누르던 이름이 사라지지 않는다. */
export function useCounts<T>(path: string) {
  const [load, reload] = useLoad<T>(path);
  usePolling(reload, LOOK_MS);
  const last = useRef(load);
  const away = load.state === "failed" && load.away && last.current.state === "ready";
  if (!away) last.current = load;
  return { load: last.current, reload, away };
}

export const Away = () => (
  <p role="status" className="flex w-full items-center gap-2 rounded-2xl bg-sun px-4 py-3 leading-snug font-semibold text-sun-ink">
    <Icon name="triangle-alert" className="size-5.5" />
    연결이 단절되어 지금은 저장되지 않습니다. 교회 와이파이를 확인해 주세요.
  </p>
);

/** 업무 화면의 인원 확인. 담당자는 언제나, 다른 선생님은 행사 날에만 연다. */
export function Check({ signup, base, kind, point }: { signup: Signup; base: string; kind?: string; point?: string }) {
  const { id, can_see_list, can_edit } = signup;
  const { load, reload, away } = useCounts<Point[] | Happening[]>(can_see_list ? `/events/${id}/points` : "/tablet/events");
  return (
    <Loaded load={load} retry={reload}>
      {(found) => {
        const points = can_see_list ? (found as Point[]) : ((found as Happening[]).find((event) => event.id === id)?.points ?? []);
        const picked = points.find((each) => each.kind === kind && `${each.id}` === point);
        if (picked) return <Roll eventId={id} point={picked} away={away} />;
        return (
          <div className="w-full max-w-184">
            {away && <Away />}
            {!isOn(signup) && <p className="mb-5 text-soft">행사 날에는 모든 선생님과 교회 태블릿에서 이 화면이 열립니다. 지금은 담당 선생님만 볼 수 있습니다.</p>}
            <Points points={points} base={base} />
            {can_edit && <Buses eventId={id} buses={points.filter((each) => each.kind === "bus")} reload={reload} />}
          </div>
        );
      }}
    </Loaded>
  );
}

/** 버스와 끼니 목록. */
export function Points({ points, base }: { points: Point[]; base: string }) {
  if (points.length === 0) return <Notice icon="list-checks" title="확인할 버스나 끼니가 없습니다." />;
  const today = todayInKorea();
  /** 오늘, 남은 날, 지난 날의 순서. */
  const rank = (day: string) => (day === today ? 0 : day > today ? 1 : 2);
  const days = [...new Set(points.flatMap(({ day }) => day ?? []))].sort((a, b) => rank(a) - rank(b));
  const groups = [
    { name: "버스", points: points.filter(({ kind }) => kind === "bus") },
    ...days.map((day) => ({ name: `${day === today ? "오늘, " : ""}${shortDate(day)}`, points: points.filter((point) => point.day === day) })),
  ];
  return groups.map(
    ({ name, points: rows }) =>
      rows.length > 0 && (
        <Section key={name} title={name}>
          <ul className="grid grid-cols-[repeat(auto-fill,minmax(16rem,1fr))] gap-3">
            {rows.map((point) => {
              const all = point.expected > 0 && point.here === point.expected;
              return (
                <li key={point.id}>
                  <a
                    href={`${base}/${point.kind}/${point.id}`}
                    className={`press flex min-h-20 items-center gap-3.5 rounded-2xl px-4 py-3 leading-snug ${all ? "bg-leaf" : "bg-white inset-ring inset-ring-rim"}`}
                  >
                    <Icon name={all ? "circle-check" : "circle-dashed"} className={`size-7 ${all ? "text-button" : "text-edge"}`} />
                    <span className="min-w-0 flex-1">
                      <b className="block text-lg leading-snug font-semibold">{point.name}</b>
                      <span className="text-soft tabular-nums">
                        {point.expected === 0 ? "신청한 아이 없음" : all ? `${point.expected}명 모두 확인` : `${point.expected}명 중 ${point.here}명 확인`}
                      </span>
                    </span>
                    <Icon name="chevron-right" className="size-5.5 text-edge" />
                  </a>
                </li>
              );
            })}
          </ul>
        </Section>
      ),
  );
}

/** 이름을 눌러 온 아이를 표시한다. 남은 인원이 가장 크게 보인다. */
export function Roll({ eventId, point, away }: { eventId: number; point: Point; away: boolean }) {
  const path = `/tablet/events/${eventId}/${point.kind}/${point.id}`;
  const [load, reload] = useLoad<Kid[]>(path);
  /** 이 기기에서 누른 것. 답을 기다리지 않고 바로 보여 준다. */
  const [pressed, setPressed] = useState<Record<number, boolean>>({});
  const [waiting, setWaiting] = useState(0);
  const [onlyLeft, setOnlyLeft] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const nameFor = useNameFor();

  const kids = load.state === "ready" ? load.data.map((kid) => ({ ...kid, here: pressed[kid.number] ?? kid.here })) : [];
  const here = kids.filter((kid) => kid.here).length;
  // 새로 센 인원이 이 화면과 다르면 다른 기기에서 누른 것이다. 읽는 동안 새로 누른 것은 그대로 둔다.
  useEffect(() => {
    if (load.state !== "ready" || waiting > 0 || (point.here === here && point.expected === kids.length)) return;
    void reload().then(() => setPressed((now) => Object.fromEntries(Object.entries(now).filter(([number, on]) => pressed[Number(number)] !== on))));
  }, [point]);

  const mark = async ({ number, here: before }: Kid) => {
    setPressed((all) => ({ ...all, [number]: !before }));
    setWaiting((count) => count + 1);
    setProblem(null);
    try {
      await call("PUT", `${path}/${number}`, { here: !before });
    } catch (error) {
      setPressed((all) => ({ ...all, [number]: before }));
      setProblem(messageOf(error));
    } finally {
      setWaiting((count) => count - 1);
    }
  };
  return (
    <Loaded load={load} retry={reload}>
      {() => {
        if (kids.length === 0) return <Notice icon="users-round" title={`${nameOf(point)}에 신청한 아이가 없습니다.`} />;
        const left = kids.length - here;
        const shown = onlyLeft ? kids.filter((kid) => !kid.here) : kids;
        return (
          <div className="w-full">
            <div className={`sticky -top-6 z-10 -mx-7 -mt-6 mb-5 flex flex-wrap items-center gap-x-6 gap-y-2 px-7 py-5 phone:-top-5 phone:-mx-5 phone:-mt-5 phone:px-5 phone:py-4 ${left === 0 ? "bg-leaf-deep" : "bg-leaf"}`}>
              <p aria-live="polite" className="min-w-56 flex-1 leading-none">
                <span className="block text-lg leading-snug font-semibold">{nameOf(point)}</span>
                {left === 0 ? (
                  <b className="mt-1 flex items-center gap-3 text-[3rem] leading-tight font-bold tracking-tight phone:text-[2.25rem]">
                    <Icon name="circle-check" className="size-11 text-button phone:size-9" />
                    모두 왔습니다
                  </b>
                ) : (
                  <span className="mt-1 flex flex-wrap items-baseline gap-x-4">
                    <b className="text-[4.5rem] leading-none font-bold tracking-tighter tabular-nums phone:text-[3.5rem]">
                      {left}
                      <span className="ml-1 text-2xl tracking-normal">명 남음</span>
                    </b>
                    <span className="text-lg tabular-nums">
                      {kids.length}명 중 {here}명 확인
                    </span>
                  </span>
                )}
              </p>
              {(left > 0 || onlyLeft) && here > 0 && (
                <Pill pressed={onlyLeft} className="bg-white" onClick={() => setOnlyLeft(!onlyLeft)}>
                  {onlyLeft && <Icon name="check" className="size-4.5 text-button" />}
                  남은 아이만
                </Pill>
              )}
              {away && <Away />}
              {problem && !away && (
                <div className="w-full [&_p]:mt-0">
                  <Problem>저장하지 못했습니다. {problem}</Problem>
                </div>
              )}
            </div>
            <ul className="grid grid-cols-[repeat(auto-fill,minmax(11rem,1fr))] gap-2.5 phone:grid-cols-2">
              {shown.map((kid) => (
                <li key={kid.number}>
                  <button
                    type="button"
                    aria-pressed={kid.here}
                    aria-label={`${nameFor(kid.name ?? "")} ${kid.grade}학년`}
                    className="press flex min-h-20 w-full items-center gap-3 rounded-2xl bg-white px-4 py-2 text-left leading-snug inset-ring inset-ring-rim aria-pressed:bg-leaf-deep aria-pressed:inset-ring-2 aria-pressed:inset-ring-button phone:px-3"
                    onClick={() => void mark(kid)}
                  >
                    <Icon name={kid.here ? "circle-check" : "circle-dashed"} className={`size-7 ${kid.here ? "text-button" : "text-edge"}`} />
                    <span className="min-w-0">
                      <b className="block text-xl leading-tight font-semibold">{kid.name ? <Private>{kid.name}</Private> : "삭제한 이름"}</b>
                      {kid.grade !== null && <span className="text-soft">{kid.grade}학년</span>}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
            <p className="mt-5 text-soft">온 아이를 누르면 확인됩니다. 다시 누르면 취소됩니다.</p>
          </div>
        );
      }}
    </Loaded>
  );
}

/** 버스를 더하고 뺀다. 끼니는 신청 양식에서 정한다. */
function Buses({ eventId, buses, reload }: { eventId: number; buses: Point[]; reload: () => Promise<void> }) {
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<Point | null>(null);
  const toast = useToast();
  return (
    <Section
      title="버스 관리"
      action={
        <Button tone="text" icon="plus" onClick={() => setAdding(true)}>
          버스 추가
        </Button>
      }
    >
      {buses.length === 0 ? (
        <p className="border-y border-line py-5 text-soft">버스를 더하면 타기 전에 인원을 확인할 수 있습니다. 가는 길과 오는 길을 따로 만들면 편합니다.</p>
      ) : (
        <ul className="divide-y divide-line border-y border-line">
          {buses.map((bus) => (
            <li key={bus.id} className="flex min-h-14 items-center gap-3 px-2">
              <span className="flex-1 font-semibold">{bus.name}</span>
              {bus.here > 0 && <Chip tone="plain">{bus.here}명 확인</Chip>}
              <Button tone="text" icon="trash-2" className="text-danger" aria-label={`${bus.name} 삭제`} onClick={() => setRemoving(bus)}>
                삭제
              </Button>
            </li>
          ))}
        </ul>
      )}
      {adding && (
        <Dialog title="버스 추가" onClose={() => setAdding(false)}>
          <AddBus
            onClose={() => setAdding(false)}
            onSave={async (name) => {
              await post(`/events/${eventId}/buses`, { name });
              await reload();
              setAdding(false);
              toast({ text: "버스를 추가했습니다." });
            }}
          />
        </Dialog>
      )}
      {removing && (
        <Confirm
          title={`${removing.name} 삭제`}
          action="삭제"
          onClose={() => setRemoving(null)}
          onConfirm={async () => {
            await call("DELETE", `/events/${eventId}/buses/${removing.id}`);
            await reload();
            setRemoving(null);
            toast({ text: "버스를 삭제했습니다." });
          }}
        >
          <p>{removing.here > 0 ? `이미 확인한 ${removing.here}명의 기록도 함께 사라집니다.` : "아직 확인한 기록은 없습니다."}</p>
        </Confirm>
      )}
    </Section>
  );
}

function AddBus({ onSave, onClose }: { onSave: (name: string) => Promise<void>; onClose: () => void }) {
  const [name, setName] = useState("");
  const { busy, problem, submit } = useAttempt();
  return (
    <form onSubmit={submit(() => onSave(name.trim()))}>
      <Field label="버스 이름" placeholder="예: 가는 버스 1호차" required maxLength={20} autoComplete="off" value={name} onChange={(event) => setName(event.target.value)} />
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" disabled={busy}>
          추가
        </Button>
      </Actions>
    </form>
  );
}
