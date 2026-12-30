import { useState } from "react";
import { type Church, call } from "../../api";
import { Icon } from "../../icons";
import type { Meal } from "../../meals";
import type { Ask } from "../../outside/EventForm";
import { Bar, Button, Field, Pill, Problem, Section, koreanDate, shortDate, useAttempt, useToast } from "../../ui";
import { NAMES, type Signup, type Step, datesOf } from "./event";
import { GuardianPreview } from "./GuardianPreview";

/** 적는 동안의 값. 숫자는 비어 있을 수 있어 글자로 둔다. */
interface Draft {
  ends_on: string;
  place: string;
  price: string;
  closes_on: string;
  note: string;
  capacity: string;
  asks: Ask[];
  meals: (Omit<Meal, "id"> & { id?: number })[];
  meals_lock_at: string;
  gathering: string;
  supplies: string;
}
const HOURS_IN_KOREA = { timeZone: "Asia/Seoul" };
/** 저장된 시각을 입력칸의 "2027-01-19T18:00"으로. */
const localOf = (at: string | null) => (at ? new Date(at).toLocaleString("sv-SE", HOURS_IN_KOREA).slice(0, 16).replace(" ", "T") : "");
const digits = (text: string, length: number) => text.replace(/\D/g, "").slice(0, length);

const draftOf = (signup: Signup): Draft => ({
  ends_on: signup.ends_on,
  place: signup.place,
  price: signup.price === null ? "" : `${signup.price}`,
  closes_on: signup.closes_on ?? "",
  note: signup.note ?? "",
  capacity: signup.capacity === null ? "" : `${signup.capacity}`,
  asks: signup.asks,
  meals: signup.meals,
  meals_lock_at: localOf(signup.meals_lock_at),
  gathering: signup.gathering ?? "",
  supplies: signup.supplies ?? "",
});

/** 신청 양식. 저장해도 바로 공개되지 않고, 개요에서 시작을 누를 때 공개된다. */
export function SignupForm({ church, signup, steps, refresh }: { church: Church; signup: Signup; steps: Step[]; refresh: () => Promise<void> }) {
  const [draft, setDraft] = useState(() => draftOf(signup));
  const [previewing, setPreviewing] = useState(false);
  const { busy, problem, submit } = useAttempt();
  const toast = useToast();
  const change = (part: Partial<Draft>) => setDraft({ ...draft, ...part });
  const { starts_on } = signup;
  /** 기간을 줄이면 밖으로 나간 날의 식사는 저장하지 않는다. */
  const days = datesOf(starts_on, draft.ends_on);
  const meals = draft.meals.filter((meal) => days.includes(meal.day));
  // 신청 화면은 저장한 순서대로 식사를 보여 준다.
  const sorted = days.flatMap((day) => namesOn(signup.meals, day).flatMap((name) => meals.find((meal) => meal.day === day && meal.name === name) ?? []));
  const price = draft.price === "" ? null : Number(draft.price);

  const save = submit(async () => {
    const saved = await call<Signup & { warning: string | null }>("PUT", `/events/${signup.id}/signup`, {
      ...draft,
      price: Number(draft.price),
      capacity: draft.capacity ? Number(draft.capacity) : null,
      meals: sorted,
      meals_lock_at: draft.meals_lock_at || null,
    });
    await refresh();
    location.hash = `#/events/${signup.id}`;
    toast({
      text:
        saved.warning ??
        (signup.notices_approved && !saved.notices_approved
          ? "저장했습니다. 일정이나 준비물이 바뀌어 공지 승인이 해제되었습니다. 공지를 다시 승인해 주세요."
          : "신청 양식을 저장했습니다."),
    });
  });

  return (
    <>
      <form className="flex flex-1 flex-col" onSubmit={save}>
        <div className="w-full max-w-184 pb-2">
          <Section title="언제, 어디서" icon="calendar-days">
            <div className="grid grid-cols-2 gap-4 phone:grid-cols-1">
              <div>
                <span className="font-semibold">시작하는 날</span>
                <p className="mt-1 flex min-h-11.5 items-center rounded-xl bg-paper px-3.5">{koreanDate(starts_on)}</p>
              </div>
              <Field label="끝나는 날" type="date" required min={starts_on} value={draft.ends_on} onChange={(event) => change({ ends_on: event.target.value })} />
              <Field label="장소" placeholder="예: 푸른숲 수련원" autoComplete="off" maxLength={200} value={draft.place} onChange={(event) => change({ place: event.target.value })} />
              <Field label="모이는 시간과 장소" placeholder="예: 오전 10시 교회 앞" autoComplete="off" maxLength={200} value={draft.gathering} onChange={(event) => change({ gathering: event.target.value })} />
            </div>
            <div className="mt-4">
              <Field label="준비물" placeholder="예: 세면도구, 겉옷, 성경책" autoComplete="off" maxLength={200} value={draft.supplies} onChange={(event) => change({ supplies: event.target.value })} />
              <p className="mt-1 text-base text-soft">모이는 시간과 준비물은 나중에 적어도 됩니다.{steps.includes("notices") && " 공지를 승인하려면 필요합니다."}</p>
            </div>
          </Section>

          <Section title="참가비와 정원" icon="wallet">
            <div className="grid grid-cols-3 gap-4 tight:grid-cols-2 phone:grid-cols-1">
              <Field
                label="참가비 (원)"
                hint={signup.state === null || signup.state === "draft" ? "무료이면 0을 적습니다." : "신청이 있으면 바꿀 수 없습니다."}
                inputMode="numeric"
                placeholder="예: 50,000"
                required
                autoComplete="off"
                value={price === null ? "" : price.toLocaleString("ko-KR")}
                onChange={(event) => change({ price: digits(event.target.value, 7) })}
              />
              <Field label="신청 마감일" type="date" required max={starts_on} value={draft.closes_on} onChange={(event) => change({ closes_on: event.target.value })} />
              <Field
                label="정원 (선택)"
                hint="넘으면 대기 순서로 받습니다."
                inputMode="numeric"
                placeholder="제한 없음"
                autoComplete="off"
                value={draft.capacity}
                onChange={(event) => change({ capacity: digits(event.target.value, 3) })}
              />
            </div>
          </Section>

          {steps.includes("meals") && (
            <Section title="함께하는 식사" icon="calendar-days">
              <p className="mb-2 text-soft">신청받을 식사를 누릅니다. 보호자에게는 여기에서 고른 식사만 보입니다.</p>
              <div className="divide-y divide-line border-y border-line">
                {days.map((day) => (
                  <div key={day} role="group" aria-label={`${shortDate(day)} 식사`} className="flex flex-wrap items-center gap-x-5 gap-y-2 py-3">
                    <span className="min-w-28 font-semibold">{shortDate(day)}</span>
                    <span className="flex flex-wrap gap-2">
                      {namesOn(signup.meals, day).map((name) => {
                        const on = meals.some((meal) => meal.day === day && meal.name === name);
                        return (
                          <Pill
                            key={name}
                            pressed={on}
                            onClick={() =>
                              change({
                                meals: on
                                  ? draft.meals.filter((meal) => !(meal.day === day && meal.name === name))
                                  : // 껐다가 다시 켠 식사는 저장된 번호를 이어서 쓴다. 이미 신청한 사람이 고른 번호이기 때문이다.
                                    [...draft.meals, signup.meals.find((meal) => meal.day === day && meal.name === name) ?? { day, name }],
                              })
                            }
                          >
                            <Icon name={on ? "check" : "plus"} className={`size-4.5 ${on ? "text-button" : "text-soft"}`} />
                            {name}
                          </Pill>
                        );
                      })}
                    </span>
                  </div>
                ))}
              </div>
              {sorted.length > 0 && (
                <div className="mt-4 max-w-80">
                  <Field
                    label="식사 인원 마감 (선택)"
                    hint="이 시각의 인원을 식당에 전합니다. 그 뒤에 인원이 바뀐 식사는 따로 표시합니다."
                    type="datetime-local"
                    max={`${draft.ends_on}T23:59`}
                    value={draft.meals_lock_at}
                    onChange={(event) => change({ meals_lock_at: event.target.value })}
                  />
                </div>
              )}
            </Section>
          )}

          <Section title="더 받을 항목" icon="list-checks">
            <p className="mb-3 text-soft">아이 이름, 학년, 보호자 휴대폰 번호는 언제나 받습니다. 꼭 필요한 항목만 더해 주세요.</p>
            <div role="group" aria-label="더 받을 항목" className="flex flex-wrap gap-2">
              {(Object.entries(signup.ask_choices) as [Ask, string][]).map(([ask, name]) => {
                const on = draft.asks.includes(ask);
                return (
                  <Pill key={ask} pressed={on} onClick={() => change({ asks: on ? draft.asks.filter((other) => other !== ask) : [...draft.asks, ask] })}>
                    <Icon name={on ? "check" : "plus"} className={`size-4.5 ${on ? "text-button" : "text-soft"}`} />
                    {name}
                  </Pill>
                );
              })}
            </div>
            <p className="mt-3 text-base text-soft">{steps.includes("rooms") && "성별을 받지 않으면 방을 나눌 때 남녀를 구분하지 못합니다. "}알레르기와 약은 보호자가 따로 동의한 경우에만 받습니다.</p>
          </Section>

          <Section title="보호자에게 보일 안내" icon="message-circle">
            <textarea
              aria-label="보호자에게 보일 안내 (선택)"
              rows={3}
              maxLength={300}
              placeholder="예: 친구를 데려오려면 친구의 보호자도 따로 신청해 주세요."
              className="field leading-relaxed"
              value={draft.note}
              onChange={(event) => change({ note: event.target.value })}
            />
          </Section>
        </div>
        <Bar
          title={signup.state === "open" ? "저장하면 보호자 화면에 바로 반영됩니다" : "저장해도 바로 공개되지 않습니다"}
          note={
            <>
              {signup.state !== "open" && "다음 화면에서 확인하고 신청을 시작합니다."}
              <Problem>{problem}</Problem>
            </>
          }
        >
          <Button tone="plain" icon="smartphone" onClick={() => setPreviewing(true)}>
            미리보기
          </Button>
          <Button type="submit" icon="check" disabled={busy}>
            저장
          </Button>
        </Bar>
      </form>
      {previewing && (
        <GuardianPreview
          church={church}
          grades={church.grades}
          signup={{ ...draft, name: signup.name, starts_on, price, meals: sorted.map((meal, at) => ({ ...meal, id: meal.id ?? -1 - at })) }}
          onClose={() => setPreviewing(false)}
        />
      )}
    </>
  );
}

/** 그날 고를 수 있는 식사. 전에 다른 이름으로 저장한 식사도 남긴다. */
const namesOn = (saved: Meal[], day: string) => [...new Set([...NAMES, ...saved.filter((meal) => meal.day === day).map(({ name }) => name)])];
