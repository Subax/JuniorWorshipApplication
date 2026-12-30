import { useState } from "react";
import { call } from "../../api";
import { Icon } from "../../icons";
import { Actions, Button, Dialog, Loaded, Pill, Problem, useAttempt, useLoad } from "../../ui";
import { STEPS, type Step } from "./event";

const ABOUT: Record<Step, { name: string; note: string }> = {
  signup: { name: "신청", note: "보호자에게 신청 링크를 보내고 명단을 모읍니다. 끄면 공지, 식사 인원, 방과 조, 인원 확인도 꺼집니다." },
  notices: { name: "공지", note: "신청 확인과 준비 안내를 보호자의 카톡으로 보냅니다." },
  meals: { name: "식사 인원", note: "식사마다 먹을 사람의 수를 셉니다." },
  rooms: { name: "방과 조", note: "신청한 아이를 방과 조로 나눕니다." },
  check: { name: "인원 확인", note: "행사 날 버스와 식사에서 아이가 왔는지 확인합니다." },
  costs: { name: "결산", note: "영수증을 모아 남은 돈을 계산합니다." },
  review: { name: "후기", note: "행사가 끝나면 선생님들의 의견을 모읍니다." },
};
/** 신청한 아이가 있어야 하는 단계. */
const NEEDS_SIGNUP: Step[] = ["notices", "meals", "rooms", "check"];
const PRESETS: { name: string; on: Step[] }[] = [
  { name: "캠프", on: [...STEPS] },
  { name: "하루 행사", on: STEPS.filter((step) => step !== "rooms") },
  { name: "간단한 모임", on: ["costs"] },
];
type Locked = Partial<Record<Step, string>>;

/** 행사에서 쓸 단계. 자주 쓰는 조합을 한 번에 고르고, 필요하면 하나씩 바꾼다. */
export function StepPicker({ value, locked = {}, open: openFirst = false, onChange }: { value: Step[]; locked?: Locked; open?: boolean; onChange: (value: Step[]) => void }) {
  const [open, setOpen] = useState(openFirst);
  /** 지금 끌 수 없는 단계는 켜진 채로 둔다. */
  const choose = (wanted: Step[]) => onChange(STEPS.filter((step) => wanted.includes(step) || locked[step] !== undefined));
  const turn = (step: Step) => {
    if (value.includes(step)) choose(value.filter((other) => other !== step && !(step === "signup" && NEEDS_SIGNUP.includes(other))));
    else choose([...value, step, ...(NEEDS_SIGNUP.includes(step) ? (["signup"] as const) : [])]);
  };
  return (
    <fieldset>
      <legend className="font-semibold">준비 단계</legend>
      <div className="mt-1 flex flex-wrap gap-2">
        {PRESETS.map(({ name, on }) => {
          const pressed = on.join() === value.join();
          return (
            <Pill key={name} pressed={pressed} onClick={() => choose(on)}>
              {pressed && <Icon name="check" className="size-4.5 text-button" />}
              {name}
            </Pill>
          );
        })}
      </div>
      {open ? (
        <ul className="mt-4 divide-y divide-line border-y border-line">
          {STEPS.map((step) => {
            const why = value.includes(step) ? locked[step] : undefined;
            return (
              <li key={step}>
                <label className="flex min-h-14 items-center gap-3.5 px-1 py-2 leading-snug">
                  <input type="checkbox" className="size-6 shrink-0 accent-button" checked={value.includes(step)} disabled={why !== undefined} onChange={() => turn(step)} />
                  <span className="min-w-0 flex-1">
                    <b className="font-semibold">{ABOUT[step].name}</b>
                    <span className="block text-soft">{ABOUT[step].note}</span>
                    {why && (
                      <span className="mt-1.5 flex w-fit gap-2 rounded-xl bg-sun px-3 py-1.5 text-sun-ink">
                        <Icon name="lock" className="mt-0.5 size-4.5" />
                        {why}
                      </span>
                    )}
                  </span>
                </label>
              </li>
            );
          })}
        </ul>
      ) : (
        <div className="mt-2 leading-snug">
          <p className="text-soft">{value.length > 0 ? value.map((step) => ABOUT[step].name).join(", ") : "기본 단계 없이 할 일만 관리합니다."}</p>
          <Button tone="text" className="-ml-3" onClick={() => setOpen(true)}>
            직접 선택
          </Button>
        </div>
      )}
    </fieldset>
  );
}

/** 이미 만든 행사의 단계를 바꾸는 창. onSaved는 바꾸기 전의 단계를 받는다. */
export function StepsDialog({ eventId, onSaved, onClose }: { eventId: number; onSaved: (before: Step[]) => Promise<void>; onClose: () => void }) {
  const [load, reload] = useLoad<{ on: Step[]; locked: Locked }>(`/events/${eventId}/steps`);
  return (
    <Dialog title="준비 단계 선택" onClose={onClose}>
      <Loaded load={load} retry={reload}>
        {({ on, locked }) => <Body eventId={eventId} before={on} locked={locked} onSaved={onSaved} onClose={onClose} />}
      </Loaded>
    </Dialog>
  );
}

function Body({ eventId, before, locked, onSaved, onClose }: { eventId: number; before: Step[]; locked: Locked; onSaved: (before: Step[]) => Promise<void>; onClose: () => void }) {
  const [value, setValue] = useState(before);
  const { busy, problem, submit } = useAttempt();
  return (
    <form
      onSubmit={submit(async () => {
        await saveSteps(eventId, value);
        await onSaved(before);
      })}
    >
      <p className="-mt-1 mb-4 leading-snug text-soft">끈 단계는 행사 화면과 할 일에서 보이지 않습니다. 적어 둔 내용은 지워지지 않으며, 다시 켜면 그대로 나옵니다.</p>
      <StepPicker value={value} locked={locked} open onChange={setValue} />
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" disabled={busy || value.join() === before.join()}>
          저장
        </Button>
      </Actions>
    </form>
  );
}

export const saveSteps = (eventId: number, on: Step[]) => call("PUT", `/events/${eventId}/steps`, { on });
