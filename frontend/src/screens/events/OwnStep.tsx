import { useState } from "react";
import { type Person, call, post } from "../../api";
import { Actions, Button, Dialog, Field, Picker, Problem, shortDate, useAction, useAttempt, useToast } from "../../ui";
import type { After, OwnStep, PlannedEvent } from "./event";

/** 순서를 고를 때 보여 주는 앞 단계. */
export interface Place {
  after: After;
  name: string;
}

export const detailOf = ({ owner, due_on }: OwnStep) => [owner && `담당 ${owner}`, due_on && `${shortDate(due_on)}까지`].filter(Boolean).join(", ");

const bodyOf = ({ name, owner_id, due_on, note, done }: OwnStep) => ({ name, owner_id, due_on, note, done });

/** 직접 추가한 단계의 완료 표시와 삭제. 둘 다 바로 저장하고 실행 취소할 수 있다. */
export function useOwnSteps(event: PlannedEvent, reload: () => Promise<void>) {
  const { busy, run } = useAction();
  const toast = useToast();
  const path = `/events/${event.id}/steps/own`;
  const mark = (step: OwnStep, done: boolean, undo = true) =>
    run(async () => {
      await call("PUT", `${path}/${step.id}`, { ...bodyOf(step), done });
      await reload();
      if (done && undo) toast({ text: `${step.name} 단계를 완료했습니다.`, undo: () => void mark(step, false, false) });
    });
  const remove = (step: OwnStep, after: After) =>
    run(async () => {
      await call("DELETE", `${path}/${step.id}`);
      await reload();
      const undo = () =>
        void run(async () => {
          await post(path, { ...bodyOf(step), after });
          await reload();
        });
      toast({ text: `${step.name} 단계를 삭제했습니다.`, undo });
    });
  return { busy, mark, remove };
}

/** 단계를 추가하거나 수정하는 창. places는 이 단계를 뺀 순서이고, after는 지금 바로 앞에 있는 단계이다. */
export function OwnStepDialog({
  event,
  step,
  after,
  places,
  teachers,
  onSaved,
  onRemove,
  onClose,
}: {
  event: PlannedEvent;
  /** null이면 새 단계. */
  step: OwnStep | null;
  after: After;
  places: Place[];
  teachers: Person[];
  onSaved: (warning: string | null) => Promise<void>;
  onRemove: () => void;
  onClose: () => void;
}) {
  const [draft, setDraft] = useState(() => (step ? bodyOf(step) : { name: "", owner_id: null, due_on: null, note: "", done: false }));
  const [at, setAt] = useState(`${after}`);
  const { busy, problem, submit } = useAttempt();
  const change = (part: Partial<typeof draft>) => setDraft({ ...draft, ...part });
  /** 사용을 중지한 선생님이 담당이면 목록에 없으므로 더한다. */
  const people = step?.owner_id && !teachers.some(({ id }) => id === step.owner_id) ? [...teachers, { id: step.owner_id, name: step.owner! }] : teachers;
  const path = `/events/${event.id}/steps/own`;
  return (
    <Dialog title={step ? "단계 수정" : "단계 추가"} onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={submit(async () => {
          const place = [null, ...places.map((each) => each.after)].find((each) => `${each}` === at) ?? null;
          // 순서를 바꾸지 않았으면 보내지 않는다. 숨긴 단계의 앞뒤에 있던 자리가 그대로 남는다.
          const body = { ...draft, ...(step && at === `${after}` ? {} : { after: place }) };
          const { warning } = step ? await call<{ warning: string | null }>("PUT", `${path}/${step.id}`, body) : await post<{ warning: string | null }>(path, body);
          await onSaved(warning);
        })}
      >
        <Field label="단계 이름" placeholder="예: 장소 답사" required maxLength={40} autoComplete="off" value={draft.name} onChange={(event) => change({ name: event.target.value })} />
        <div className="grid grid-cols-2 gap-4 phone:grid-cols-1">
          <Picker
            label="담당자 (선택)"
            options={[{ value: "", label: "담당자 없음" }, ...people.map(({ id, name }) => ({ value: `${id}`, label: name }))]}
            value={`${draft.owner_id ?? ""}`}
            onChange={(id) => change({ owner_id: id ? Number(id) : null })}
          />
          <Field label="날짜 (선택)" type="date" value={draft.due_on ?? ""} onChange={(event) => change({ due_on: event.target.value || null })} />
        </div>
        <Picker
          label="순서"
          options={[{ value: "null", label: "맨 앞" }, ...places.map((place) => ({ value: `${place.after}`, label: `'${place.name}' 다음` }))]}
          value={at}
          onChange={setAt}
        />
        <label className="block">
          <span className="font-semibold">메모 (선택)</span>
          <textarea rows={3} maxLength={200} className="field mt-1 leading-relaxed" value={draft.note} onChange={(event) => change({ note: event.target.value })} />
        </label>
        <Problem>{problem}</Problem>
        <Actions>
          {step && (
            <Button tone="text" icon="trash-2" className="mr-auto -ml-3 text-danger" disabled={busy} onClick={onRemove}>
              삭제
            </Button>
          )}
          <Button tone="plain" onClick={onClose}>
            취소
          </Button>
          <Button type="submit" disabled={busy || !draft.name.trim()}>
            {step ? "저장" : "추가"}
          </Button>
        </Actions>
      </form>
    </Dialog>
  );
}
