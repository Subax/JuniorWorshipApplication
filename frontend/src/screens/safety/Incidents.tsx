import { type ReactNode, useState } from "react";
import { post } from "../../api";
import { Icon } from "../../icons";
import { HideToggle, Private, useHidden } from "../../privacy";
import { Actions, Button, Choices, Dialog, Field, Loaded, Problem, Section, momentOf, useAttempt, useLoad, useToast } from "../../ui";
import type { Incident } from "./card";

/** 사고 기록은 지우지 않는다. 틀린 내용은 까닭과 함께 정정하고, 전의 내용은 아래에 남는다. */
export function Incidents({ studentId }: { studentId: number }) {
  const path = `/safety/cards/${studentId}/incidents`;
  const [load, reload] = useLoad<Incident[]>(path);
  const [open, setOpen] = useState<Incident | "new" | null>(null);
  const toast = useToast();
  return (
    <Section
      title="사고 기록"
      icon="notebook-pen"
      action={
        <Button tone="plain" icon="plus" onClick={() => setOpen("new")}>
          사고 기록 추가
        </Button>
      }
    >
      <Loaded load={load} retry={reload}>
        {(incidents) =>
          incidents.length === 0 ? (
            <p className="border-t border-line py-4 text-soft">사고 기록이 없습니다.</p>
          ) : (
            <ol className="divide-y divide-line border-t border-line">
              {incidents.map((incident) => (
                <li key={incident.id} className="py-3.5 leading-snug">
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                    <b className="mr-auto font-semibold">
                      {momentOf(incident.happened_at)}, <Private>{incident.place}</Private>
                    </b>
                    {!incident.guardian_told && (
                      <span className="inline-flex items-center gap-1.5 rounded-full bg-sun px-3 text-base leading-8 font-semibold text-sun-ink">
                        <Icon name="triangle-alert" className="size-4.5" />
                        보호자 연락 전
                      </span>
                    )}
                    {incident.can_correct && (
                      <Button tone="text" icon="pencil" onClick={() => setOpen(incident)}>
                        정정
                      </Button>
                    )}
                  </div>
                  <Told name="내용">{incident.what}</Told>
                  <Told name="조치">{incident.action}</Told>
                  {incident.guardian_told && <p>보호자에게 연락함</p>}
                  <p className="text-base text-soft">
                    {incident.teacher} 선생님, {momentOf(incident.recorded_at)} 기록
                  </p>
                  {incident.earlier.length > 0 && <Earlier incident={incident} />}
                </li>
              ))}
            </ol>
          )
        }
      </Loaded>
      {load.state === "ready" && load.data.some((incident) => !incident.can_correct) && (
        <p className="border-t border-line pt-3 text-soft">정정은 기록을 남긴 선생님과 이 아이의 담임, 교역자, 관리자가 할 수 있습니다.</p>
      )}
      {open && (
        <Dialog title={open === "new" ? "사고 기록 추가" : "사고 기록 정정"} onClose={() => setOpen(null)}>
          <IncidentForm
            before={open === "new" ? null : open}
            onClose={() => setOpen(null)}
            onSave={async (body) => {
              await post(open === "new" ? path : `/safety/incidents/${open.id}/corrections`, body);
              await reload();
              setOpen(null);
              toast({ text: open === "new" ? "사고 기록을 추가했습니다." : "정정한 내용을 저장했습니다." });
            }}
          />
        </Dialog>
      )}
    </Section>
  );
}

const Told = ({ name, children }: { name: string; children: ReactNode }) => (
  <p className="mt-1 whitespace-pre-line">
    <span className="text-soft">{name}: </span>
    <Private>{children}</Private>
  </p>
);

function Earlier({ incident }: { incident: Incident }) {
  const [open, setOpen] = useState(false);
  // 까닭은 새 기록에 적혀 있으므로 한 칸씩 어긋나게 짝을 맞춘다.
  const steps = incident.earlier.map((before, index) => ({ before, after: index === 0 ? incident : incident.earlier[index - 1]! }));
  return (
    <>
      <Button tone="text" className="-ml-3" aria-expanded={open} onClick={() => setOpen(!open)}>
        정정하기 전의 내용 {incident.earlier.length}건
      </Button>
      {open && (
        <ol className="space-y-2">
          {steps.map(({ before, after }) => (
            <li key={before.id} className="rounded-2xl bg-paper px-4 py-3">
              <p className="font-medium">
                정정한 까닭: <Private>{after.reason}</Private>
              </p>
              <p className="mt-1 text-soft">
                {momentOf(before.happened_at)}, <Private>{before.place}</Private>
              </p>
              <Told name="내용">{before.what}</Told>
              <Told name="조치">{before.action}</Told>
              <p>{before.guardian_told ? "보호자에게 연락함" : "보호자 연락 전"}</p>
              <p className="text-base text-soft">
                {before.teacher} 선생님, {momentOf(before.recorded_at)} 기록
              </p>
            </li>
          ))}
        </ol>
      )}
    </>
  );
}

/** 저장된 시각을 입력칸의 형식으로 바꾼다. 교회의 시간대는 언제나 한국이다. */
const inputTime = (at: Date) => at.toLocaleString("sv-SE", { timeZone: "Asia/Seoul" }).replace(" ", "T").slice(0, 16);

interface Body {
  happened_at: string;
  place: string;
  what: string;
  action: string;
  guardian_told: boolean;
  reason?: string;
}

function IncidentForm({ before, onSave, onClose }: { before: Incident | null; onSave: (body: Body) => Promise<void>; onClose: () => void }) {
  const [at, setAt] = useState(() => inputTime(before ? new Date(before.happened_at) : new Date()));
  const [place, setPlace] = useState(before?.place ?? "");
  const [what, setWhat] = useState(before?.what ?? "");
  const [action, setAction] = useState(before?.action ?? "");
  const [told, setTold] = useState<"yes" | "no">(before?.guardian_told ? "yes" : "no");
  const [reason, setReason] = useState("");
  const { busy, problem, submit } = useAttempt();
  const hidden = useHidden();
  if (hidden)
    return (
      <p className="flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-paper py-2 pr-2 pl-4">
        가렸습니다. 적던 글은 그대로 있습니다.
        <HideToggle />
      </p>
    );
  return (
    <form
      className="space-y-4"
      onSubmit={submit(() =>
        onSave({ happened_at: `${at}:00+09:00`, place, what, action, guardian_told: told === "yes", ...(before && { reason }) }),
      )}
    >
      {before && (
        <Field label="정정하는 까닭" required maxLength={200} placeholder="예: 보호자에게 전화로 알림" value={reason} onChange={(event) => setReason(event.target.value)} />
      )}
      <Field label="언제" type="datetime-local" required max={inputTime(new Date())} value={at} onChange={(event) => setAt(event.target.value)} />
      <Field label="어디에서" required maxLength={200} placeholder="예: 2층 복도" value={place} onChange={(event) => setPlace(event.target.value)} />
      <Long label="무슨 일" placeholder="예: 뛰다가 넘어져 무릎이 까짐" value={what} onChange={setWhat} />
      <Long label="한 조치" placeholder="예: 소독하고 밴드를 붙임" value={action} onChange={setAction} />
      <Choices
        label="보호자 연락"
        options={[
          { value: "yes", label: "연락함" },
          { value: "no", label: "아직 연락 전" },
        ]}
        value={told}
        onChange={setTold}
      />
      <p className="text-soft">저장한 기록은 지울 수 없습니다. 틀린 곳은 '정정'으로 고칩니다.</p>
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" icon="check" disabled={busy}>
          기록 저장
        </Button>
      </Actions>
    </form>
  );
}

const Long = ({ label, placeholder, value, onChange }: { label: string; placeholder: string; value: string; onChange: (value: string) => void }) => (
  <label className="block">
    <span className="font-semibold">{label}</span>
    <textarea required rows={2} maxLength={4000} placeholder={placeholder} className="field mt-1 min-h-19 resize-y" value={value} onChange={(event) => onChange(event.target.value)} />
  </label>
);
