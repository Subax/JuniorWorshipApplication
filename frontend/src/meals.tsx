import { Icon } from "./icons";
import { Pill, shortDate } from "./ui";

/** 행사의 끼니 하나. 보호자의 신청 화면과 선생님 화면이 함께 쓴다. */
export interface Meal {
  id: number;
  day: string;
  name: string;
}

/** 하루 행사는 날짜 하나, 여러 날이면 첫날부터 마지막 날까지. */
export const periodOf = ({ starts_on, ends_on }: { starts_on: string; ends_on: string }) =>
  starts_on === ends_on ? shortDate(starts_on) : `${shortDate(starts_on)}부터 ${shortDate(ends_on)}까지`;

export const daysOf = (meals: { day: string }[]) => [...new Set(meals.map(({ day }) => day))];

/** 날짜마다 한 줄씩, 먹을 끼니를 눌러서 고른다. */
export const MealPicker = ({ meals, chosen, disabled, onChange }: { meals: Meal[]; chosen: number[]; disabled?: boolean; onChange: (chosen: number[]) => void }) => (
  <div className="divide-y divide-line">
    {daysOf(meals).map((day) => (
      <div key={day} role="group" aria-label={`${shortDate(day)} 끼니`} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3 first:pt-0 last:pb-0">
        <span className="min-w-26 font-semibold">{shortDate(day)}</span>
        <span className="flex flex-wrap gap-2">
          {meals
            .filter((meal) => meal.day === day)
            .map(({ id, name }) => {
              const on = chosen.includes(id);
              return (
                <Pill key={id} pressed={on} disabled={disabled} onClick={() => onChange(on ? chosen.filter((other) => other !== id) : [...chosen, id])}>
                  <Icon name={on ? "check" : "minus"} className={`size-4.5 ${on ? "text-button" : "text-soft"}`} />
                  {name}
                </Pill>
              );
            })}
        </span>
      </div>
    ))}
  </div>
);

/** 고른 끼니를 한 줄로 적는다. */
export function mealsText(meals: Meal[], chosen: number[]): string {
  const taken = meals.filter(({ id }) => chosen.includes(id));
  if (taken.length === 0) return "먹는 끼니 없음";
  if (taken.length === meals.length) return `모든 끼니 (${meals.length}끼)`;
  return daysOf(taken)
    .map((day) => `${shortDate(day)} ${taken.filter((meal) => meal.day === day).map(({ name }) => name).join(", ")}`)
    .join(" / ");
}
