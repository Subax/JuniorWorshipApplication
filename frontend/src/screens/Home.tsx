import type { ReactNode } from "react";
import { type Church, type Duty, type Me, type Today, post } from "../api";
import { Icon, type IconName, Mark } from "../icons";
import { Button, LinkButton, Loaded, monthDay, shortDate, todayInKorea, useAction, useLoad, useToast } from "../ui";
import { Finder } from "./Finder";
import { DUTY, dutyPath } from "./duties";

const QUICK: { href: string; icon: IconName; name: string }[] = [
  { href: "#/attendance", icon: "clipboard-check", name: "출석 체크" },
  { href: "#/children", icon: "pencil", name: "아이 기록" },
  { href: "#/talents", icon: "gem", name: "달란트 지급" },
  { href: "#/upload", icon: "camera", name: "사진 등록" },
  { href: "#/newcomers", icon: "sprout", name: "새 친구" },
  { href: "#/events", icon: "tent", name: "행사 준비" },
];

const DAY_MS = 86_400_000;
const daysUntil = (sunday: string) => Math.round((Date.parse(sunday) - Date.parse(todayInKorea())) / DAY_MS);

export function HomeScreen({ church, me }: { church: Church; me: Me }) {
  const [today, reloadToday] = useLoad<Today>("/today");
  const [plan, reloadPlan] = useLoad<Duty[]>("/duties");
  const toast = useToast();
  const { busy, run } = useAction();
  const act = (path: string, text: string) =>
    run(async () => {
      await post(path);
      toast({ text });
      reloadToday();
      reloadPlan();
    });

  const todos = (info: Today): { id: string; icon: IconName; text: string; note?: string; action?: ReactNode }[] =>
    [
      ...(info.backup_problem ? [{ id: "backup", icon: "database" as const, text: info.backup_problem }] : []),
      ...info.greetings.map((person) => ({
        id: `greet-${person.id}`,
        icon: "message-square-text" as const,
        text: `${person.name} 선생님께 안부를 전해 주세요`,
        note: `첫 출석 ${shortDate(person.first_sunday)}`,
        action: (
          <Button
            tone="plain"
            disabled={busy}
            onClick={() => act(`/manittos/${person.id}/greeted`, "안부 전달을 기록했습니다.")}
          >
            전달 완료
          </Button>
        ),
      })),
      ...info.swaps.map((duty) => ({
        id: `swap-${duty.held_on}-${duty.kind}`,
        icon: "refresh-cw" as const,
        text: `${DUTY[duty.kind].name} 순서를 맡아 줄 선생님을 찾습니다`,
        note: shortDate(duty.held_on),
        action: (
          <Button
            tone="plain"
            disabled={busy}
            onClick={() => act(`${dutyPath(duty)}/take`, "순서를 맡았습니다. 감사합니다.")}
          >
            교체 수락
          </Button>
        ),
      })),
      ...(info.photo_questions > 0
        ? [
            {
              id: "photos",
              icon: "scan-face" as const,
              text: `이름 확인이 필요한 사진이 ${info.photo_questions}장 있습니다`,
              action: <LinkButton href="#/review">확인</LinkButton>,
            },
          ]
        : []),
      ...(info.newcomers > 0
        ? [
            {
              id: "newcomers",
              icon: "sprout" as const,
              text: `환영 과정 중인 새 친구가 ${info.newcomers}명 있습니다`,
              action: <LinkButton href="#/newcomers">확인</LinkButton>,
            },
          ]
        : []),
    ].slice(0, 3);

  const left = today.state === "ready" ? daysUntil(today.data.sunday) : null;
  return (
    <div className="mx-auto w-full max-w-204 pb-4 phone:pb-26">
      <div className="mb-5 text-center phone:mb-4 phone:text-left">
        <Mark className="mx-auto size-9 phone:hidden" />
        <h1 className="text-[2.375rem] leading-tight font-bold tracking-tighter phone:text-[1.75rem]">{me.name} 선생님, 안녕하세요</h1>
        <p className="min-h-7 text-soft">
          {left === 0 ? "오늘은 주일입니다." : left !== null && `이번 주일까지 ${left}일 남았습니다.`}
        </p>
      </div>
      <Finder me={me} />
      <ul className="mx-auto mt-3 grid max-w-172 grid-cols-6 phone:mt-0 phone:grid-cols-3 phone:gap-2">
        {QUICK.map(({ href, icon, name }) => (
          <li key={href}>
            <a
              href={href}
              className="press flex min-h-18 flex-col items-center justify-center gap-1 rounded-2xl px-1 py-2 text-center leading-snug font-medium hover:bg-white/75 phone:min-h-22 phone:bg-white/80 phone:shadow-[0_0_0_1px_var(--color-line)]"
            >
              <Icon name={icon} className="size-6 text-button" />
              {name}
            </a>
          </li>
        ))}
      </ul>
      <Loaded load={today} retry={reloadToday}>
        {(info) => (
          <>
            <Block title="확인이 필요한 일">
              {todos(info).length === 0 && <li className="px-5 py-4 text-soft">지금은 확인할 일이 없습니다.</li>}
              {todos(info).map((todo) => (
                <li key={todo.id} className="flex min-h-16 items-center gap-4 py-2 pr-2.5 pl-5">
                  <Icon name={todo.icon} className="size-5.5 text-button" />
                  <p className="flex-1 leading-snug font-semibold">
                    {todo.text}
                    {todo.note && <span className="ml-3 text-base font-normal text-soft phone:ml-0 phone:block">{todo.note}</span>}
                  </p>
                  {todo.action}
                </li>
              ))}
            </Block>
            <Block title={`${monthDay(info.sunday)} 주일 순서`} href="#/worship">
              {plan.state === "ready" && <Sunday duties={plan.data.filter((duty) => duty.held_on === info.sunday)} me={me} />}
            </Block>
          </>
        )}
      </Loaded>
      {church.motto && (
        <p lang="en" className="mt-8 hidden text-center font-semibold tracking-wider text-soft phone:block">
          {church.motto}
        </p>
      )}
    </div>
  );
}

const Block = ({ title, href, children }: { title: string; href?: string; children: ReactNode }) => (
  <section className="mt-5">
    <div className="mb-1.5 flex min-h-11 items-center justify-between px-1">
      <h2 className="text-xl font-bold tracking-tight">{title}</h2>
      {href && (
        <LinkButton tone="text" href={href}>
          전체 순서
        </LinkButton>
      )}
    </div>
    <ul className="divide-y divide-line rounded-3xl bg-white/85 shadow-[0_0_0_1px_var(--color-line),var(--shadow-lift)]">{children}</ul>
  </section>
);

function Sunday({ duties, me }: { duties: Duty[]; me: Me }) {
  if (duties.length === 0) return <li className="px-5 py-4 text-soft">아직 정해진 순서가 없습니다.</li>;
  return duties.map((duty) => (
    <li key={duty.kind} className="flex min-h-14 items-center gap-4 px-5 py-2">
      <Icon name={DUTY[duty.kind].icon} className="size-5.5 text-button" />
      <span className="w-12 shrink-0 text-soft">{DUTY[duty.kind].name}</span>
      <span className="font-semibold">{duty.teacher} 선생님</span>
      {duty.teacher_id === me.id && <span className="rounded-full bg-leaf px-3 py-0.5 text-base font-semibold">내 순서</span>}
    </li>
  ));
}
