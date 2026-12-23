import type { ReactNode } from "react";
import { type Duty, type Me, type Today, post } from "../api";
import { Button, Loaded, Section, koreanDate, shortDate, useAction, useLoad, useToast } from "../ui";

const DUTY_NAMES = { prayer: "🙏 기도", notice: "📢 광고" };

export function TodayScreen({ me }: { me: Me }) {
  const [today, reloadToday] = useLoad<Today>("/today");
  const [plan, reloadPlan] = useLoad<Duty[]>("/duties");
  const toast = useToast();
  const { busy, run } = useAction();
  const act = (path: string, body: unknown, text: string) =>
    run(async () => {
      await post(path, body);
      toast({ text });
      reloadToday();
      reloadPlan();
    });
  const dutyPath = (duty: Duty) => `/duties/${duty.held_on}/${duty.kind}`;

  const todos = (info: Today): { id: string; text: ReactNode; action: ReactNode }[] =>
    [
      ...(info.backup_problem
        ? [{ id: "backup", text: <>💾 {info.backup_problem}</>, action: null }]
        : []),
      ...info.greetings.map((person) => ({
        id: `greet-${person.id}`,
        text: (
          <>
            💌 신입 <b>{person.name}</b> 선생님께 안부를 전해 주세요. 첫 출석은 {shortDate(person.first_sunday)}입니다.
          </>
        ),
        action: (
          <Button disabled={busy} onClick={() => act(`/manittos/${person.id}/greeted`, undefined, "안부 전달을 기록했습니다.")}>
            전했어요
          </Button>
        ),
      })),
      ...info.swaps.map((duty) => ({
        id: `swap-${duty.held_on}-${duty.kind}`,
        text: (
          <>
            🔄 {shortDate(duty.held_on)} <b>{DUTY_NAMES[duty.kind]}</b>를 맡아 줄 선생님을 찾습니다.
          </>
        ),
        action: (
          <Button disabled={busy} onClick={() => act(`${dutyPath(duty)}/take`, undefined, "순서를 맡았습니다. 감사합니다!")}>
            제가 할게요
          </Button>
        ),
      })),
      ...(info.photo_questions > 0
        ? [
            {
              id: "photos",
              text: <>🔎 이름 확인이 필요한 사진이 {info.photo_questions}장 있습니다.</>,
              action: <Go href="#/review">확인하기</Go>,
            },
          ]
        : []),
      ...(info.newcomers > 0
        ? [
            {
              id: "newcomers",
              text: <>🌱 환영 과정 중인 새 친구가 {info.newcomers}명 있습니다.</>,
              action: <Go href="#/newcomers">보기</Go>,
            },
          ]
        : []),
    ].slice(0, 3);

  return (
    <div className="mx-auto max-w-2xl">
      <Loaded load={today} retry={reloadToday}>
        {(info) => (
          <>
            <Section title={`${me.name}님, 이번 주일 순서`}>
              <div className="rounded-3xl bg-white p-5">
                <p className="text-soft">{koreanDate(info.sunday)}</p>
                <p className="text-2xl font-extrabold">
                  {info.duties.length > 0 ? info.duties.map((d) => DUTY_NAMES[d.kind]).join(", ") : "맡은 순서가 없습니다"}
                </p>
              </div>
            </Section>
            <Section title="오늘 할 일">
              {todos(info).length === 0 ? (
                <p className="rounded-3xl bg-white p-5">🎉 모두 마쳤습니다.</p>
              ) : (
                <ul className="space-y-3">
                  {todos(info).map((todo) => (
                    <li key={todo.id} className="flex items-center justify-between gap-4 rounded-3xl bg-white p-5">
                      <p>{todo.text}</p>
                      <span className="shrink-0">{todo.action}</span>
                    </li>
                  ))}
                </ul>
              )}
            </Section>
          </>
        )}
      </Loaded>
      <Section title="기도와 광고 순서">
        <Loaded load={plan} retry={reloadPlan}>
          {(duties) => (
            <ul className="divide-y divide-line rounded-3xl bg-white px-5">
              {duties.map((duty) => (
                <li key={`${duty.held_on}-${duty.kind}`} className="flex min-h-16 items-center justify-between gap-3 py-2">
                  <span>
                    <b>{duty.teacher}</b> {DUTY_NAMES[duty.kind]}
                    <span className="block text-sm text-soft">
                      {shortDate(duty.held_on)}
                      {duty.swap_wanted && ", 교체 요청 중"}
                    </span>
                  </span>
                  {duty.teacher_id === me.id && (
                    <Button
                      tone="plain"
                      className="shrink-0"
                      disabled={busy}
                      onClick={() =>
                        act(
                          `${dutyPath(duty)}/swap`,
                          { wanted: !duty.swap_wanted },
                          duty.swap_wanted ? "교체 요청을 취소했습니다." : "다른 선생님들께 교체를 요청했습니다.",
                        )
                      }
                    >
                      {duty.swap_wanted ? "요청 취소" : "교체 요청"}
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Loaded>
      </Section>
    </div>
  );
}

const Go = ({ href, children }: { href: string; children: ReactNode }) => (
  <a href={href} className="inline-flex min-h-12 items-center rounded-xl bg-button px-5 font-semibold text-white">
    {children}
  </a>
);
