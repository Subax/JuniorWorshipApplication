import { useState } from "react";
import type { Person } from "../../api";
import { Icon } from "../../icons";
import { Button, Section, momentOf, monthDay, shortDate, todayInKorea, useAction, useToast } from "../../ui";
import { OwnStepDialog, type Place, detailOf, useOwnSteps } from "./OwnStep";
import { StepsDialog, saveSteps } from "./StepPicker";
import { type After, LINES, type Line, type OwnStep, type PlannedEvent, type Signup, type Step, isOn, isOver } from "./event";

interface Basic {
  name: string;
  note: string;
  done: boolean;
  /** 열 수 있을 때만 있는 화면. */
  route: string | false;
}
type Row = Place & ({ basic: Basic; own?: undefined } | { basic?: undefined; own: OwnStep });

/** 줄마다 켜고 끄는 단계. '신청' 하나가 신청 양식과 신청 받기의 두 줄로 나온다. */
const stepOf = (line: Line): Step => (line === "form" ? "signup" : line);

function basicsOf(signup: Signup, steps: Step[]): Record<Line, Basic> {
  const { state, can_edit: edits, can_see_list: sees, notices_approved, meals, meals_lock_at, starts_on, ends_on } = signup;
  const today = todayInKorea();
  const saved = state !== null;
  const started = saved && state !== "draft";
  return {
    form: { name: "신청 양식", note: !saved ? "아직 만들지 않았습니다" : steps.includes("meals") ? "날짜, 참가비, 식사, 받을 항목" : "날짜, 참가비, 받을 항목", done: saved, route: edits && "form" },
    signup: {
      name: "신청 받기",
      note: signup.closes_on ? `${monthDay(signup.closes_on)} 마감` : "양식을 저장한 뒤에 시작합니다",
      done: state === "closed" || today > (signup.closes_on ?? today),
      route: sees && started && "applications",
    },
    notices: {
      name: "공지 승인",
      note: notices_approved ? "정해진 날에 보낼 편지함으로 들어갑니다" : "승인하면 카톡 안내가 준비됩니다",
      done: notices_approved,
      route: sees && saved && "notices",
    },
    meals: {
      name: "식사 인원 마감",
      note: meals.length === 0 ? "정한 식사가 없습니다" : meals_lock_at ? momentOf(meals_lock_at) : "마감 시각을 정하지 않았습니다",
      done: meals_lock_at !== null && new Date(meals_lock_at) <= new Date(),
      route: sees && meals.length > 0 && "meals",
    },
    rooms: { name: "방과 조 배정", note: "초안을 만들고 직접 옮깁니다", done: false, route: sees && started && "rooms" },
    check: {
      name: "당일 인원 확인",
      note: starts_on === ends_on ? shortDate(starts_on) : `${shortDate(starts_on)}부터`,
      done: false,
      route: started && (sees || isOn(signup)) && "check",
    },
    costs: { name: sees ? "결산" : "영수증", note: "영수증은 언제든지 등록할 수 있습니다", done: false, route: "costs" },
    review: { name: "후기", note: `${monthDay(ends_on)} 다음 날부터`, done: false, route: isOver(signup) && "review" },
  };
}

/** 화면에 나오는 순서. 행사가 끝나면 남은 일(결산, 후기)과 직접 추가한 단계만 둔다. */
function rowsOf(event: PlannedEvent, signup: Signup): Row[] {
  const basics = basicsOf(signup, event.steps);
  const left = isOver(signup) ? ["costs", "review"] : LINES;
  return [null, ...LINES].flatMap((line): Row[] => [
    ...(line && left.includes(line) && event.steps.includes(stepOf(line)) ? [{ after: line, name: basics[line].name, basic: basics[line] }] : []),
    ...event.own_steps.filter(({ after }) => after === line).map((own) => ({ after: own.id, name: own.name, own })),
  ]);
}

/** 준비 순서. 기본 단계와 직접 추가한 단계를 한 줄로 보고 바로 연다. 고치는 일은 행사 담당만 한다. */
export function Steps({
  event,
  signup,
  teachers,
  reload,
  refresh,
}: {
  event: PlannedEvent;
  signup: Signup;
  teachers: Person[];
  /** 직접 추가한 단계를 다시 읽는다. */
  reload: () => Promise<void>;
  /** 단계를 켜고 끈 뒤에는 신청 정보까지 다시 읽는다. */
  refresh: () => Promise<void>;
}) {
  /** "new"는 새 단계, "choose"는 기본 단계 선택. */
  const [open, setOpen] = useState<OwnStep | "new" | "choose" | null>(null);
  const { busy, mark, remove } = useOwnSteps(event, reload);
  const { run } = useAction();
  const toast = useToast();
  const { can_edit } = signup;
  const rows = rowsOf(event, signup);
  if (rows.length === 0 && !can_edit) return null;

  const close = () => setOpen(null);
  /** 수정하는 단계. */
  const picked = open === "new" || open === "choose" ? null : open;
  /** 바로 앞의 단계. 새 단계는 행사 날보다 앞에 놓는다. */
  const before = (): After => {
    const found = rows.findIndex(({ after }) => (picked ? after === picked.id : after === "check" || after === "costs" || after === "review"));
    const at = found === -1 ? rows.length : found;
    return at === 0 ? null : rows[at - 1]!.after;
  };
  return (
    <Section
      title="준비 순서"
      action={
        can_edit && (
          <Button tone="text" icon="sliders-horizontal" onClick={() => setOpen("choose")}>
            단계 선택
          </Button>
        )
      }
    >
      {rows.length === 0 ? (
        <p className="border-y border-line py-5 text-soft">{isOver(signup) ? "행사가 끝났고 남은 단계가 없습니다." : "사용하는 단계가 없습니다. 필요한 단계를 선택하거나 직접 추가해 주세요."}</p>
      ) : (
        <ol className="divide-y divide-line border-y border-line">
          {rows.map(({ after, basic, own }) => (
            <li key={after}>
              {basic ? (
                <BasicLine basic={basic} base={`#/events/${event.id}`} />
              ) : can_edit ? (
                <div className="flex items-stretch">
                  <label className="flex min-h-16 w-12 shrink-0 items-center pl-2">
                    <input type="checkbox" aria-label={`${own.name} 완료`} className="size-6.5 accent-button" checked={own.done} disabled={busy} onChange={({ target }) => void mark(own, target.checked)} />
                  </label>
                  <button type="button" className="-ml-2 flex min-h-16 min-w-0 flex-1 items-center gap-3.5 rounded-xl p-2 text-left hover:bg-paper" onClick={() => setOpen(own)}>
                    <OwnText step={own} />
                    <span className="sr-only">수정</span>
                    <Icon name="chevron-right" className="size-5.5 text-edge" />
                  </button>
                </div>
              ) : (
                <span className={LINE}>
                  <State done={own.done} />
                  <OwnText step={own} />
                </span>
              )}
            </li>
          ))}
        </ol>
      )}
      {can_edit && (
        <Button tone="plain" icon="plus" className="mt-4" onClick={() => setOpen("new")}>
          단계 추가
        </Button>
      )}
      {open === "choose" && (
        <StepsDialog
          eventId={event.id}
          onClose={close}
          onSaved={async (before) => {
            await refresh();
            close();
            const undo = () =>
              void run(async () => {
                await saveSteps(event.id, before);
                await refresh();
              });
            toast({ text: "준비 단계를 변경했습니다.", undo });
          }}
        />
      )}
      {open !== null && open !== "choose" && (
        <OwnStepDialog
          event={event}
          step={picked}
          after={before()}
          places={rows.filter(({ after }) => after !== picked?.id)}
          teachers={teachers}
          onClose={close}
          onRemove={() => {
            close();
            void remove(picked!, before());
          }}
          onSaved={async (warning) => {
            await reload();
            close();
            toast({ text: warning ?? (picked ? "단계를 수정했습니다." : "단계를 추가했습니다.") });
          }}
        />
      )}
    </Section>
  );
}

const LINE = "flex min-h-16 items-center gap-3.5 px-2 py-2";
const State = ({ done }: { done: boolean }) => <Icon name={done ? "circle-check" : "circle-dashed"} className={`size-6.5 ${done ? "text-button" : "text-edge"}`} />;

function BasicLine({ basic: { name, note, done, route }, base }: { basic: Basic; base: string }) {
  const line = (
    <>
      <State done={done} />
      <span className="min-w-0 flex-1 leading-snug">
        <b className="font-semibold">{name}</b>
        <span className="block text-soft">
          {done && <span className="sr-only">완료. </span>}
          {note}
        </span>
      </span>
      {route && <Icon name="chevron-right" className="size-5.5 text-edge" />}
    </>
  );
  return route ? (
    <a href={`${base}/${route}`} className={`${LINE} rounded-xl hover:bg-paper`}>
      {line}
    </a>
  ) : (
    <span className={LINE}>{line}</span>
  );
}

const OwnText = ({ step }: { step: OwnStep }) => (
  <span className="min-w-0 flex-1 leading-snug">
    <b className="font-semibold">{step.name}</b>
    {step.done && <span className="sr-only">완료</span>}
    <span className="block text-soft empty:hidden">{detailOf(step)}</span>
    <span className="block whitespace-pre-line text-soft empty:hidden">{step.note}</span>
  </span>
);
