import { useState } from "react";
import { call, post } from "../../api";
import { Icon } from "../../icons";
import { Actions, Button, Choices, Dialog, Field, LinkButton, Picker, Problem, koreanDate, useAction, useAttempt, useToast } from "../../ui";
import { shiftDay, shiftMonth } from "../DayPicker";
import { Chip } from "../orders/order";
import { StepPicker } from "./StepPicker";
import { STEPS, type Step } from "./event";
import { type Item, KINDS, KIND_LIST, bodyOf, daysBetween, monthName, monthOf, whenOf } from "./plan";

interface Props {
  /** null이면 새 일정. */
  item: Item | null;
  /** 새 일정의 첫 날짜. */
  day: string;
  /** 처음부터 수정하는 칸을 연다. */
  editing?: boolean;
  edits: boolean;
  /** 행사 한 건의 화면이 있는지. '행사 신청' 기능을 끈 교회에서는 목록만 있다. */
  signups: boolean;
  onChanged: () => Promise<void>;
  /** 저장한 일정이 있는 달을 보여 준다. */
  onSaved?: (month: string) => void;
  onEvents: () => Promise<void>;
  onClose: () => void;
}

/** 달력에서 누른 일정 한 건, 또는 새 일정. */
export function PlanDialog(props: Props) {
  const { item, edits, signups, onChanged, onEvents, onClose } = props;
  const [editing, setEditing] = useState(item === null || props.editing === true);
  const [steps, setSteps] = useState<Step[]>([...STEPS]);
  const { save, busy, problem, attempt, run, toast } = useSave(props);
  if (item === null || editing)
    return (
      <Dialog title={item ? "일정 수정" : "일정 추가"} onClose={onClose}>
        <PlanForm item={item} day={props.day} busy={busy} problem={problem} onSave={save} onClose={onClose} />
      </Dialog>
    );

  const remove = () =>
    attempt(async () => {
      await call("DELETE", `/calendar/plans/${item.id}`);
      await onChanged();
      onClose();
      const undo = () =>
        void run(async () => {
          await post(`/calendar/plans/${item.id}/restore`);
          await onChanged();
        });
      toast({ text: `${item.title} 일정을 삭제했습니다.`, undo });
    });
  const start = () =>
    attempt(async () => {
      const { event_id } = await post<{ event_id: number }>(`/calendar/plans/${item.id}/event`, { steps });
      await Promise.all([onChanged(), onEvents()]);
      onClose();
      toast({ text: `${item.title} 행사와 할 일을 만들었습니다.` });
      location.hash = signups ? `#/events/${event_id}` : "#/events/list";
    });
  const { name, icon, tint } = KINDS[item.kind];
  const linked = item.event_id !== null;
  const own = edits && !linked;
  return (
    <Dialog title={item.title} onClose={onClose}>
      <p className="text-lg font-semibold">{item.dated && item.starts_on === item.ends_on ? koreanDate(item.starts_on) : whenOf(item)}</p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <span className={`inline-flex min-h-8 items-center gap-1.5 rounded-full px-3 font-semibold ${tint}`}>
          <Icon name={icon} className="size-4.5" />
          {name}
        </span>
        {item.tentative && <Chip tone="plain">예정, 아직 확정되지 않음</Chip>}
      </div>
      {item.note && <p className="mt-3 whitespace-pre-line">{item.note}</p>}
      {edits && <Checks checks={item.checks} />}
      {linked && <p className="mt-4 text-soft">행사로 준비하는 일정입니다.{edits && " 이름과 날짜는 행사에서 변경합니다."}</p>}
      {own && (
        <div className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-3 rounded-2xl bg-paper p-4 leading-snug">
          <p className="min-w-48 flex-1 text-soft">{item.dated ? "행사 목록에 추가하고 할 일과 신청을 준비합니다." : "날짜를 정하면 행사 준비를 시작할 수 있습니다."}</p>
          {signups && item.dated && (
            <div className="w-full">
              <StepPicker value={steps} onChange={setSteps} />
            </div>
          )}
          <Button tone="plain" icon="tent" disabled={busy || !item.dated} onClick={start}>
            행사 준비 시작
          </Button>
        </div>
      )}
      <Problem>{problem}</Problem>
      <Actions>
        {own && (
          <>
            <Button tone="text" icon="trash-2" className="mr-auto -ml-3 text-danger" disabled={busy} onClick={remove}>
              삭제
            </Button>
            <Button tone="plain" icon="pencil" disabled={busy} onClick={() => setEditing(true)}>
              수정
            </Button>
          </>
        )}
        {linked && <LinkButton href={signups ? `#/events/${item.event_id}` : "#/events/list"}>행사 열기</LinkButton>}
        <Button autoFocus onClick={onClose}>
          닫기
        </Button>
      </Actions>
    </Dialog>
  );
}

/** 저장하고 창을 닫는다. 실행 취소를 누르면 이전 모습으로 다시 저장하거나, 추가한 일정을 지운다. 창이 닫힌 뒤의 알림이라 창 밖에서 부른다. */
export function useSave({ item, onChanged, onSaved, onClose }: Pick<Props, "item" | "onChanged" | "onSaved" | "onClose">) {
  const toast = useToast();
  const { run } = useAction();
  const { busy, problem, attempt } = useAttempt();
  const save = (body: ReturnType<typeof bodyOf>, told?: string) =>
    attempt(async () => {
      const id = item ? item.id : (await post<{ id: number }>("/calendar/plans", body)).id;
      if (item) await call("PUT", `/calendar/plans/${id}`, body);
      const undo = () =>
        void run(async () => {
          if (item) await call("PUT", `/calendar/plans/${id}`, { ...bodyOf(item), checks: item.checks });
          else await call("DELETE", `/calendar/plans/${id}`);
          await onChanged();
        });
      await onChanged();
      onClose();
      onSaved?.(monthOf(body.starts_on));
      toast({ text: told ?? (item ? `${body.title} 일정을 저장했습니다.` : `${body.title} 일정을 추가했습니다.`), undo });
    });
  return { save, busy, problem, attempt, run, toast };
}

/** 일정표를 읽을 때 남긴 확인할 점. */
export const Checks = ({ checks }: { checks: string[] }) =>
  checks.length > 0 && (
    <ul className="mt-2 space-y-1 rounded-2xl bg-sun px-4 py-3 leading-snug text-sun-ink">
      {checks.map((check) => (
        <li key={check} className="flex items-start gap-2">
          <Icon name="triangle-alert" className="mt-0.5 size-5 shrink-0" />
          {check}
        </li>
      ))}
    </ul>
  );

function PlanForm({
  item,
  day,
  busy,
  problem,
  onSave,
  onClose,
}: {
  item: Item | null;
  day: string;
  busy: boolean;
  problem: string | null;
  onSave: (body: ReturnType<typeof bodyOf>) => unknown;
  onClose: () => void;
}) {
  const [plan, setPlan] = useState(item ? bodyOf(item) : { title: "", kind: "program" as const, starts_on: day, ends_on: day, dated: true, tentative: false, note: "" });
  const change = (part: Partial<typeof plan>) => setPlan({ ...plan, ...part });
  const months = Array.from({ length: 24 }, (_, n) => shiftMonth(`${plan.starts_on.slice(0, 4)}-01`, n));
  return (
    <form
      className="space-y-4"
      onSubmit={(submitted) => {
        submitted.preventDefault();
        onSave(plan);
      }}
    >
      <Field label="제목" required maxLength={60} placeholder="예: 교사 회의" value={plan.title} onChange={(event) => change({ title: event.target.value })} />
      <Choices label="종류" options={KIND_LIST.map((value) => ({ value, label: KINDS[value].name }))} value={plan.kind} onChange={(kind) => change({ kind })} />
      {plan.dated ? (
        <div className="grid grid-cols-2 gap-3 phone:grid-cols-1">
          <Field
            label="시작하는 날짜"
            type="date"
            required
            value={plan.starts_on}
            onChange={({ target: { value } }) => value && change({ starts_on: value, ends_on: shiftDay(value, daysBetween(plan.starts_on, plan.ends_on)) })}
          />
          <Field label="끝나는 날짜" type="date" required min={plan.starts_on} value={plan.ends_on} onChange={({ target: { value } }) => value && change({ ends_on: value })} />
        </div>
      ) : (
        <Picker
          label="달"
          options={months.map((value) => ({ value, label: monthName(value) }))}
          value={monthOf(plan.starts_on)}
          onChange={(month) => change({ starts_on: `${month}-01`, ends_on: `${month}-01` })}
        />
      )}
      <div>
        <Check checked={!plan.dated} onChange={(checked) => change({ dated: !checked, ends_on: plan.starts_on })}>
          날짜 미정, 달만 정함
        </Check>
        <Check checked={plan.tentative} onChange={(tentative) => change({ tentative })}>
          예정, 아직 확정되지 않음
        </Check>
      </div>
      <Field label="메모 (선택)" maxLength={200} value={plan.note} onChange={(event) => change({ note: event.target.value })} />
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" disabled={busy || !plan.title.trim()}>
          저장
        </Button>
      </Actions>
    </form>
  );
}

const Check = ({ checked, onChange, children }: { checked: boolean; onChange: (checked: boolean) => void; children: React.ReactNode }) => (
  <label className="flex min-h-11 w-fit items-center gap-3">
    <input type="checkbox" className="size-6 shrink-0 accent-button" checked={checked} onChange={(event) => onChange(event.target.checked)} />
    {children}
  </label>
);
