import { type ReactNode, useState } from "react";
import { post } from "../../api";
import { Icon } from "../../icons";
import { Bar, Button, LinkButton, Loaded, Section, useAction, useLoad, useToast } from "../../ui";
import { KindMark } from "./Calendar";
import { Checks, PlanDialog, useSave } from "./PlanDialog";
import { CALENDAR, type Item, KINDS, bodyOf, keyOf, monthOf, whenOf } from "./plan";

interface Result {
  id: number;
  year: number;
  title: string;
  undone_at: string | null;
  added: number;
  already: number;
  /** 등록하지 않은 줄과 이유. plan_id가 있으면 전에 삭제한 일정이라 다시 등록할 수 있다. */
  left_out: { text: string; why: string; plan_id: number | null }[];
  /** 날짜 없이 매달 반복되는 줄. */
  monthly: string[];
  warning: string | null;
  plans: Item[];
}

/** 일정표를 등록한 결과. 사람이 확인할 일정을 먼저 보여 준다. */
export function PlanResult({ id, signups, onEvents }: { id: string; signups: boolean; onEvents: () => Promise<void> }) {
  const [load, reload] = useLoad<Result>(`/calendar/imports/${id}`);
  const [open, setOpen] = useState<{ plan: Item; editing: boolean } | null>(null);
  const { busy, run } = useAction();
  const toast = useToast();
  const cancel = () =>
    run(async () => {
      const { undone, kept } = await post<{ undone: number; kept: string[] }>(`/calendar/imports/${id}/undo`);
      await reload();
      const undo = () =>
        void run(async () => {
          await post(`/calendar/imports/${id}/redo`);
          await reload();
        });
      toast({ text: `일정 ${undone}건의 등록을 취소했습니다.${kept.length > 0 ? ` 고친 일정 ${kept.length}건은 남겼습니다.` : ""}`, undo: undone > 0 ? undo : undefined });
    });
  const bringBack = (planId: number) =>
    run(async () => {
      await post(`/calendar/plans/${planId}/restore`);
      await reload();
      toast({ text: "일정을 다시 등록했습니다." });
    });

  return (
    <Loaded load={load} retry={reload}>
      {(result) => {
        const { plans, left_out, monthly, warning, undone_at } = result;
        const asked = plans.filter((plan) => plan.checks.length > 0);
        const open_ended = plans.filter((plan) => plan.checks.length === 0 && (plan.tentative || !plan.dated));
        const rest = plans.filter((plan) => !asked.includes(plan) && !open_ended.includes(plan));
        const month = plans[0] ? monthOf(plans[0].starts_on) : `${result.year}-01`;
        const row = (plan: Item, action?: ReactNode) => <Row key={keyOf(plan)} plan={plan} action={action} onOpen={() => setOpen({ plan, editing: false })} />;
        return (
          <>
            <div className="w-full max-w-208 pb-2">
              <div className="flex items-start gap-3 rounded-3xl bg-paper p-5 leading-snug">
                <Icon name={undone_at ? "undo-2" : "circle-check"} className="size-7 shrink-0 text-button" />
                <div>
                  <p className="text-lg font-bold">{told(result)}</p>
                  <p className="mt-1 text-soft">{result.title}</p>
                </div>
              </div>
              {!undone_at && warning && <Checks checks={[warning]} />}
              {!undone_at && asked.length > 0 && (
                <Section title={`확인이 필요한 일정 ${asked.length}건`} icon="triangle-alert">
                  <ul className="divide-y divide-line border-y border-line">
                    {asked.map((plan) =>
                      row(
                        plan,
                        <>
                          <Button tone="plain" icon="pencil" onClick={() => setOpen({ plan, editing: true })}>
                            수정
                          </Button>
                          <Right plan={plan} reload={reload} />
                        </>,
                      ),
                    )}
                  </ul>
                </Section>
              )}
              {!undone_at && left_out.length > 0 && (
                <Section title={`등록하지 않은 줄 ${left_out.length}개`} icon="x">
                  <ul className="divide-y divide-line border-y border-line">
                    {left_out.map(({ text, why, plan_id }, index) => (
                      <li key={index} className="flex min-h-14 flex-wrap items-center gap-x-4 gap-y-2 py-2.5 leading-snug">
                        <span className="min-w-52 flex-1">
                          <span className="block font-semibold">{text}</span>
                          <span className="block text-soft">{why}</span>
                        </span>
                        {plan_id !== null && (
                          <Button tone="plain" disabled={busy} onClick={() => bringBack(plan_id)}>
                            다시 등록
                          </Button>
                        )}
                      </li>
                    ))}
                  </ul>
                </Section>
              )}
              {open_ended.length > 0 && (
                <Section title={`아직 확정되지 않은 일정 ${open_ended.length}건`} icon="circle-dashed">
                  <ul className="divide-y divide-line border-y border-line">{open_ended.map((plan) => row(plan))}</ul>
                </Section>
              )}
              {!undone_at && monthly.length > 0 && (
                <Section title="매달 반복되는 줄" icon="calendar-sync">
                  <p className="leading-snug">
                    {monthly.join(", ")}
                    <span className="block text-soft">날짜가 적혀 있지 않아 등록하지 않았습니다. 날짜가 있는 달의 일정은 등록했습니다.</span>
                  </p>
                </Section>
              )}
              {rest.length > 0 && (
                <Section title={`${undone_at ? "남은" : asked.length + open_ended.length > 0 ? "나머지" : "등록한"} 일정 ${rest.length}건`} icon="calendar-days">
                  <ul className="divide-y divide-line border-y border-line">{rest.map((plan) => row(plan))}</ul>
                </Section>
              )}
            </div>
            <Bar
              title={undone_at ? "등록 취소함" : plans.length > 0 ? `일정 ${plans.length}건` : "새로 등록한 일정 없음"}
              note={undone_at ? "다시 등록하려면 일정표를 한 번 더 넣어 주세요." : plans.length > 0 && "표가 잘못되었으면 한 번에 취소할 수 있습니다."}
            >
              {!undone_at && plans.length > 0 && (
                <Button tone="plain" icon="undo-2" disabled={busy} onClick={cancel}>
                  전체 등록 취소
                </Button>
              )}
              <LinkButton tone="solid" icon="calendar-days" href={`${CALENDAR}/${month}`}>
                캘린더 열기
              </LinkButton>
            </Bar>
            {open && <PlanDialog item={open.plan} day={open.plan.starts_on} editing={open.editing} edits signups={signups} onChanged={reload} onEvents={onEvents} onClose={() => setOpen(null)} />}
          </>
        );
      }}
    </Loaded>
  );
}

function told({ year, added, already, undone_at, plans }: Result) {
  if (undone_at) return plans.length > 0 ? `등록을 취소했습니다. 그 뒤에 고친 일정 ${plans.length}건은 남아 있습니다.` : "등록을 취소했습니다.";
  if (added === 0) return `새로 등록한 일정이 없습니다. ${already}건이 이미 캘린더에 있습니다.`;
  return `${year}년 일정 ${added}건을 등록했습니다.${already > 0 ? ` 이미 있던 ${already}건은 그대로 두었습니다.` : ""}`;
}

const Row = ({ plan, action, onOpen }: { plan: Item; action?: ReactNode; onOpen: () => void }) => (
  <li className="py-1">
    <button type="button" className="press flex min-h-14 w-full items-center gap-3 rounded-xl px-1 py-2 text-left leading-snug hover:bg-paper" onClick={onOpen}>
      <KindMark kind={plan.kind} />
      <span className="min-w-0 flex-1">
        <span className="block font-semibold">
          {plan.title}
          {plan.tentative && <span className="font-normal text-soft"> 예정</span>}
        </span>
        <span className="block text-soft">
          {whenOf(plan)}, {KINDS[plan.kind].name}
        </span>
      </span>
      <Icon name="chevron-right" className="size-5.5 text-edge" />
    </button>
    {action && (
      <div className="pb-3">
        <Checks checks={plan.checks} />
        <div className="mt-2 flex justify-end gap-2 phone:*:flex-1">{action}</div>
      </div>
    )}
  </li>
);

/** 원본과 비교해 보니 맞을 때 누른다. 고칠 때는 일정을 눌러 수정한다. */
function Right({ plan, reload }: { plan: Item; reload: () => Promise<void> }) {
  const { save, busy } = useSave({ item: plan, onChanged: reload, onClose: () => undefined });
  return (
    <Button tone="plain" icon="check" disabled={busy} onClick={() => save(bodyOf(plan), `${plan.title} 일정을 확인했습니다.`)}>
      이대로 맞음
    </Button>
  );
}
