import { useState } from "react";
import { createPortal } from "react-dom";
import { type Me, type Person, call } from "../../api";
import { Icon } from "../../icons";
import { type Meal, MealPicker, mealsText } from "../../meals";
import { Actions, Bar, Button, Dialog, LinkButton, Loaded, Picker, Section, momentOf, shortDate, useAction, useLoad, useToast } from "../../ui";
import { type Signup, byDay } from "./event";

interface Counts {
  children: number;
  teachers: number;
  /** 알레르기가 있어 따로 챙길 아이. */
  special: number;
  allergies: Record<string, number>;
}
interface MealCount extends Meal {
  locked: boolean;
  /** 마감했으면 마감 때의 인원. */
  counts: Counts;
  /** 마감 뒤에 달라졌을 때만 있는 지금의 인원. */
  changed_to: Counts | null;
}
interface Joined {
  id: number;
  name: string;
  meals: number[];
}
interface Kitchen {
  locks_at: string | null;
  meals: MealCount[];
  teachers: Joined[];
  /** 건강 정보에 동의하지 않아 알레르기를 알 수 없는 아이의 수. */
  unanswered: number;
}

const totalOf = ({ children, teachers }: Counts) => children + teachers;
const foodsOf = ({ allergies }: Counts) => Object.entries(allergies).map(([name, count]) => `${name} ${count}`).join(", ");

/** 식사 인원. 식사마다 큰 숫자 하나, 마감 뒤에 바뀐 식사만 노란색. */
export function Meals({ me, signup, teachers }: { me: Me; signup: Signup; teachers: Person[] }) {
  const path = `/events/${signup.id}/meals`;
  const [load, reload] = useLoad<Kitchen>(path);
  return (
    <Loaded load={load} retry={reload}>
      {(kitchen) => {
        const { locks_at, meals } = kitchen;
        const locked = meals.some((meal) => meal.locked);
        const changed = meals.filter((meal) => meal.changed_to);
        return (
          <>
            <div className="w-full max-w-240 flex-1 pb-2">
              <p className="mb-5 text-soft">
                {locked
                  ? `${locks_at ? momentOf(locks_at) : ""}에 마감한 인원입니다. ${changed.length > 0 ? "그 뒤에 인원이 바뀐 식사는 노란색입니다. 식당에 다시 알려 주세요." : "그 뒤에 인원이 바뀐 식사는 없습니다."}`
                  : locks_at
                    ? `${momentOf(locks_at)}에 마감합니다. 그 전까지는 신청에 따라 숫자가 바뀝니다.`
                    : "마감 시각을 정하지 않아 신청에 따라 숫자가 계속 바뀝니다. 신청 양식에서 정할 수 있습니다."}
              </p>
              {kitchen.unanswered > 0 && (
                <p className="mb-5 flex gap-3 rounded-2xl bg-sun p-4 leading-snug text-sun-ink">
                  <Icon name="triangle-alert" className="mt-0.5 size-5.5" />
                  <span className="flex-1">알레르기를 알 수 없는 아이가 {kitchen.unanswered}명 있습니다. 보호자가 건강 정보에 동의하지 않았으니 식사 전에 직접 확인해 주세요.</span>
                </p>
              )}
              {byDay(meals).map(({ day, meals: served }) => (
                <Section key={day} title={shortDate(day)}>
                  <ul className="grid grid-cols-3 gap-3 tight:grid-cols-2 phone:grid-cols-1">
                    {served.map((meal) => (
                      <Tile key={meal.id} meal={meal} />
                    ))}
                  </ul>
                </Section>
              ))}
              <Teachers joined={kitchen.teachers} meals={meals} teachers={teachers} me={me} can={signup.can_edit} eventId={signup.id} reload={reload} />
            </div>
            <Bar title="식당 전달표" note="식사마다 인원과 알레르기 개수만 있습니다. 이름은 없습니다.">
              <Button tone="plain" icon="file-text" onClick={() => print()}>
                인쇄
              </Button>
              <LinkButton tone="solid" icon="file-spreadsheet" href={`/api${path}.xlsx`}>
                엑셀 저장
              </LinkButton>
            </Bar>
            <Paper signup={signup} meals={meals} />
          </>
        );
      }}
    </Loaded>
  );
}

/** 바뀐 식사는 지금의 인원을 크게 적고, 마감 때의 인원을 함께 적는다. */
function Tile({ meal: { name, counts, changed_to } }: { meal: MealCount }) {
  const now = changed_to ?? counts;
  return (
    <li className={`rounded-3xl p-5 ${changed_to ? "bg-sun text-sun-ink" : "bg-paper"}`}>
      <p className="flex flex-wrap items-center justify-between gap-x-2 text-lg font-semibold">
        {name}
        {changed_to && (
          <span className="inline-flex items-center gap-1.5 text-base">
            <Icon name="triangle-alert" className="size-4.5" />
            마감 때 {totalOf(counts)}명
          </span>
        )}
      </p>
      <p className="mt-1 text-[3.25rem] leading-none font-bold tracking-tighter tabular-nums">
        {totalOf(now)}
        <span className="ml-1 text-xl font-semibold tracking-normal">명</span>
      </p>
      <p className="mt-3 leading-snug">
        아이 {now.children}, 선생님 {now.teachers}
        {now.special > 0 && (
          <span className="mt-1 block">
            <b className="font-semibold">따로 챙길 아이 {now.special}명</b>
            <span className="block">{foodsOf(now)}</span>
          </span>
        )}
      </p>
    </li>
  );
}

/** 함께하는 선생님의 식사. 본인은 개요에서, 담당자는 이곳에서 고친다. */
function Teachers({ joined, meals, teachers, me, can, eventId, reload }: { joined: Joined[]; meals: Meal[]; teachers: Person[]; me: Me; can: boolean; eventId: number; reload: () => Promise<void> }) {
  /** 0은 새로 더하는 선생님. */
  const [open, setOpen] = useState<number | null>(null);
  const toast = useToast();
  const { busy, run } = useAction();
  const path = (id: number) => `/events/${eventId}/teachers/${id}`;
  const put = ({ id, meals: chosen }: Pick<Joined, "id" | "meals">) => call("PUT", path(id), { meals: chosen });
  const drop = (id: number) => call("DELETE", path(id));
  const act = (work: () => Promise<unknown>, text: string, undo?: () => Promise<unknown>) =>
    run(async () => {
      await work();
      await reload();
      setOpen(null);
      toast({ text, undo: undo && (() => void act(undo, "이전으로 되돌렸습니다.")) });
    });
  const others = teachers.filter(({ id }) => !joined.some((each) => each.id === id));
  const opened = joined.find(({ id }) => id === open);
  return (
    <Section
      title={`함께하는 선생님 ${joined.length}명`}
      action={
        can &&
        others.length > 0 && (
          <Button tone="text" icon="user-round-plus" onClick={() => setOpen(0)}>
            선생님 추가
          </Button>
        )
      }
    >
      {joined.length === 0 && <p className="border-y border-line py-5 text-soft">아직 참석을 누른 선생님이 없습니다. 선생님마다 행사 개요에서 '참석'을 누르면 이곳에 나옵니다.</p>}
      <ul className="divide-y divide-line border-y border-line empty:hidden">
        {joined.map((teacher) => {
          const line = (
            <>
              <span className="min-w-36">
                <b className="font-semibold">{teacher.name}</b> 선생님{teacher.id === me.id && <span className="text-soft"> (나)</span>}
              </span>
              <span className="min-w-40 flex-1 text-soft">{mealsText(meals, teacher.meals)}</span>
            </>
          );
          const row = "flex min-h-14 w-full flex-wrap items-center gap-x-4 px-2 py-2 text-left leading-snug";
          return (
            <li key={teacher.id}>
              {can ? (
                <button type="button" className={`${row} rounded-xl hover:bg-paper`} onClick={() => setOpen(teacher.id)}>
                  {line}
                  <Icon name="pencil" className="size-4.5 text-edge" />
                </button>
              ) : (
                <span className={row}>{line}</span>
              )}
            </li>
          );
        })}
      </ul>
      {open !== null && (
        <Dialog title={opened ? `${opened.name} 선생님의 식사` : "선생님 추가"} onClose={() => setOpen(null)}>
          <TeacherMeals
            before={opened}
            others={others}
            meals={meals}
            busy={busy}
            onClose={() => setOpen(null)}
            onSave={(next) => act(() => put(next), "선생님의 식사를 저장했습니다.", opened ? () => put(opened) : () => drop(next.id))}
            onRemove={opened && (() => act(() => drop(opened.id), "함께하는 선생님에서 뺐습니다.", () => put(opened)))}
          />
        </Dialog>
      )}
    </Section>
  );
}

function TeacherMeals({
  before,
  others,
  meals,
  busy,
  onSave,
  onRemove,
  onClose,
}: {
  before?: Joined;
  others: Person[];
  meals: Meal[];
  busy: boolean;
  onSave: (next: Pick<Joined, "id" | "meals">) => void;
  onRemove?: () => void;
  onClose: () => void;
}) {
  const [id, setId] = useState(before?.id ?? others[0]?.id ?? 0);
  const [chosen, setChosen] = useState(before?.meals ?? meals.map((meal) => meal.id));
  return (
    <>
      {!before && (
        <div className="mb-5">
          <Picker label="선생님" options={others.map((teacher) => ({ value: teacher.id, label: teacher.name }))} value={id} onChange={setId} />
        </div>
      )}
      <MealPicker meals={meals} chosen={chosen} onChange={setChosen} />
      <Actions>
        {onRemove && (
          <Button tone="text" className="mr-auto" disabled={busy} onClick={onRemove}>
            명단에서 제외
          </Button>
        )}
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button disabled={busy} onClick={() => onSave({ id, meals: chosen })}>
          저장
        </Button>
      </Actions>
    </>
  );
}

/** 인쇄할 때만 보이는 전달표. 엑셀과 내용이 같다. */
const Paper = ({ signup, meals }: { signup: Signup; meals: MealCount[] }) => {
  const changed = meals.filter((meal) => meal.changed_to);
  return createPortal(
    <article className="paper text-[12pt] leading-normal">
      <h1 className="text-[20pt] font-bold">{signup.name} 식당 전달표</h1>
      {signup.place && <p className="text-soft">{signup.place}</p>}
      <Rows rows={meals.map((meal) => [meal, meal.counts])} />
      {changed.length > 0 && (
        <>
          <h2 className="mt-8 text-[14pt] font-bold">마감 뒤 인원이 바뀐 식사</h2>
          <Rows rows={changed.map((meal) => [meal, meal.changed_to!])} />
        </>
      )}
    </article>,
    document.body,
  );
};

const Rows = ({ rows }: { rows: [Meal, Counts][] }) => (
  <table className="mt-4 w-full border-collapse [&_td]:border-b [&_td]:border-line [&_td]:py-2 [&_td]:pr-3 [&_th]:border-b [&_th]:border-ink [&_th]:py-1 [&_th]:pr-3 [&_th]:text-left">
    <thead>
      <tr>
        {["날짜", "식사", "합계", "아이", "선생님", "따로 챙길 음식"].map((name) => (
          <th key={name}>{name}</th>
        ))}
      </tr>
    </thead>
    <tbody>
      {rows.map(([meal, counts]) => (
        <tr key={meal.id} className="break-inside-avoid">
          <td>{shortDate(meal.day)}</td>
          <td>{meal.name}</td>
          <td className="text-[16pt] font-bold">{totalOf(counts)}</td>
          <td>{counts.children}</td>
          <td>{counts.teachers}</td>
          <td>{counts.special > 0 ? `${counts.special}명 (${foodsOf(counts)})` : ""}</td>
        </tr>
      ))}
    </tbody>
  </table>
);
