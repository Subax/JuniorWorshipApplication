import { useId, useState } from "react";
import { call as send, post } from "../../api";
import { useCopy } from "../../copy";
import { Icon } from "../../icons";
import { HideToggle, Private, useHidden } from "../../privacy";
import { Avatar } from "../../Stage";
import { Actions, Button, Dialog, LinkButton, Loaded, Pill, Problem, Section, monthDay, shortDate, useAction, useAttempt, useLoad, useToast } from "../../ui";
import { classOf, letterOf } from "../child/student";

interface Child {
  id: number;
  name: string;
  grade: number;
  class_id: number | null;
  class_name: string | null;
}
interface Contact extends Child {
  /** 아직 연락할 일이 남았는지. */
  waiting: boolean;
  contacted_on: string | null;
  guardian: string | null;
  phone: string | null;
  messages: string[];
  /** 오늘 내가 남긴 연락. 이날까지만 취소할 수 있다. */
  undo_id: number | null;
  can_edit: boolean;
}
interface Care {
  /** 관리자가 정한 연속 결석의 기준. */
  weeks: number;
  absences: (Contact & { weeks: number; since: string })[];
  unclear: (Child & { missing: string[] })[];
  birthdays: (Contact & { birthday: string })[];
  /** 내가 담임이거나 오늘 대타로 맡은 반이 있다. 그 반의 아이만 먼저 온다. */
  has_class: boolean;
}
interface Call extends Contact {
  key: string;
  kind: "absence" | "birthday";
  why: string;
  since?: string;
}

const NAMES_SHOWN = 5;

/** 누구에게 무슨 말을 전할지 한 번에 한 명씩 보여 준다. 앱은 아무것도 보내지 않는다. */
export function CareScreen() {
  const [everyone, setEveryone] = useState(false);
  const [load, reload] = useLoad<Care>(everyone ? "/care?everyone=true" : "/care");
  /** 직접 고르기 전에는 첫 번째 아이가 펼쳐져 있다. null은 모두 접은 상태다. */
  const [open, setOpen] = useState<string | null | undefined>(undefined);
  const toast = useToast();
  const { busy, run } = useAction();
  const takeBack = (id: number) =>
    run(async () => {
      await send("DELETE", `/care/contacts/${id}`);
      await reload();
      setOpen(undefined);
      toast({ text: "연락 기록을 취소했습니다. 연락할 아이 목록에 다시 나옵니다." });
    });
  return (
    <div className="mx-auto w-full max-w-180">
      <Loaded load={load} retry={reload}>
        {(care) => {
          const calls: Call[] = [
            ...care.absences.map((child) => ({ ...child, key: `absence-${child.id}`, kind: "absence" as const, why: `${child.weeks}주 연속 결석` })),
            ...care.birthdays.map((child) => ({ ...child, key: `birthday-${child.id}`, kind: "birthday" as const, why: `${monthDay(child.birthday)} 생일` })),
          ];
          const waiting = calls.filter((call) => call.waiting);
          const done = calls.filter((call) => !call.waiting);
          const shown = open === undefined ? waiting[0]?.key : open;
          return (
            <>
              {care.has_class && (
                <div role="group" aria-label="보이는 아이" className="mb-5 flex gap-2">
                  <Pill pressed={!everyone} onClick={() => setEveryone(false)}>
                    내 반
                  </Pill>
                  <Pill pressed={everyone} onClick={() => setEveryone(true)}>
                    전체
                  </Pill>
                </div>
              )}
              <h2 className="text-[1.75rem] leading-tight font-bold tracking-tight">
                {waiting.length > 0 ? `연락할 아이 ${waiting.length}명` : "지금 연락할 아이가 없습니다"}
              </h2>
              <p className="mt-1 text-soft">
                {care.weeks}주 이상 연속으로 결석했거나 이번 주에 생일인 아이입니다. 앱은 문구를 보내지 않습니다. 선생님이 직접 보내 주세요.
              </p>
              {waiting.length > 0 && (
                <ul className="mt-4 space-y-2.5">
                  {waiting.map((call) => (
                    <li key={call.key} className="card overflow-hidden">
                      <CallCard
                        call={call}
                        open={call.key === shown}
                        onOpen={(next) => setOpen(next ? call.key : null)}
                        onDone={async () => {
                          await reload();
                          setOpen(undefined);
                        }}
                        onUndo={takeBack}
                      />
                    </li>
                  ))}
                </ul>
              )}
              {care.unclear.length > 0 && <Unclear list={care.unclear} />}
              {done.length > 0 && (
                <Section title="연락을 마친 아이" icon="circle-check">
                  <ul className="divide-y divide-line border-y border-line">
                    {done.map((call) => (
                      <li key={call.key} className="flex min-h-15 flex-wrap items-center gap-x-4 py-2 leading-snug">
                        <span className="min-w-40 flex-1">
                          <b className="font-semibold">
                            <Private>{call.name}</Private>
                          </b>
                          <span className="block text-soft">{call.why}</span>
                        </span>
                        {call.contacted_on && <span className="text-soft">{monthDay(call.contacted_on)} 연락</span>}
                        {call.undo_id !== null && (
                          <Button tone="plain" icon="undo-2" disabled={busy} onClick={() => void takeBack(call.undo_id!)}>
                            기록 취소
                          </Button>
                        )}
                      </li>
                    ))}
                  </ul>
                </Section>
              )}
            </>
          );
        }}
      </Loaded>
    </div>
  );
}

interface BodyProps {
  call: Call;
  onDone: () => Promise<void>;
  onUndo: (id: number) => void;
}

function CallCard({ open, onOpen, ...props }: BodyProps & { open: boolean; onOpen: (open: boolean) => void }) {
  const { call } = props;
  const hidden = useHidden();
  const body = useId();
  return (
    <>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={body}
        className="flex min-h-18 w-full items-center gap-3 px-5 py-3 text-left leading-snug hover:bg-paper phone:px-4"
        onClick={() => onOpen(!open)}
      >
        <Avatar id={call.id} letter={hidden ? "" : letterOf(call.name)} />
        <span className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-0.5">
          <span className="min-w-28 flex-1">
            <b className="block text-lg font-semibold">
              <Private>{call.name}</Private>
            </b>
            <span className="block text-base text-soft">{classOf(call)}</span>
          </span>
          <span className="flex items-center gap-1.5 font-medium">
            <Icon name={call.kind === "birthday" ? "cake" : "calendar-x-2"} className="size-5 text-button" />
            {call.why}
          </span>
        </span>
        <Icon name="chevron-right" className={`size-5.5 text-edge transition-transform ${open ? "rotate-90" : ""}`} />
      </button>
      {open && (
        <div id={body} className="px-5 pb-5 phone:px-4">
          <CallBody {...props} />
        </div>
      )}
    </>
  );
}

const digitsOf = (phone: string) => phone.replace(/\D/g, "");

function CallBody({ call, onDone, onUndo }: BodyProps) {
  const [picked, setPicked] = useState(0);
  const [recording, setRecording] = useState(false);
  const group = useId();
  const copy = useCopy();
  const toast = useToast();
  const message = call.messages[picked]!;
  return (
    <>
      {call.since && (
        <p className="text-soft">
          {monthDay(call.since)}부터 결석, {call.contacted_on ? `마지막 연락 ${monthDay(call.contacted_on)}` : "아직 연락하지 않음"}
        </p>
      )}
      <fieldset className="mt-3">
        <legend className="mb-1.5 font-semibold">보낼 문구</legend>
        <div className="space-y-1.5">
          {call.messages.map((text, index) => (
            <label
              key={text}
              className="press flex min-h-12 items-start gap-3 rounded-2xl px-4 py-3 leading-normal inset-ring inset-ring-line has-checked:bg-leaf has-checked:inset-ring-button has-focus-visible:outline-3"
            >
              <input type="radio" name={group} className="mt-1 size-5 shrink-0 accent-button" checked={index === picked} onChange={() => setPicked(index)} />
              <Private wide>{text}</Private>
            </label>
          ))}
        </div>
      </fieldset>
      <p className="mt-4 mb-1.5 flex flex-wrap items-center gap-x-2 font-semibold">
        {call.guardian ?? "보호자"}
        {call.phone ? (
          <span className="font-normal tabular-nums">
            <Private>{call.phone}</Private>
          </span>
        ) : (
          <span className="rounded-full bg-sun px-3 text-base leading-7 font-medium text-sun-ink">연락처 미입력</span>
        )}
      </p>
      {!call.phone && !call.can_edit && <p className="mb-2 text-soft">연락처는 이 아이의 담임, 교역자, 관리자 선생님이 입력할 수 있습니다.</p>}
      <div className="flex flex-wrap gap-2 phone:*:flex-1">
        <Button tone="plain" icon="copy" onClick={() => copy(message, "문구를")}>
          문구 복사
        </Button>
        {call.phone ? (
          <>
            {/* 문자 앱이 문구를 받지 못하는 휴대폰이 있어 복사도 함께 한다. */}
            <a
              href={`sms:${digitsOf(call.phone)}?&body=${encodeURIComponent(message)}`}
              className="press inline-flex min-h-11.5 items-center justify-center gap-2 rounded-xl bg-white px-4.5 font-semibold whitespace-nowrap inset-ring inset-ring-rim hover:bg-paper"
              onClick={() => void copy(message, "문구도")}
            >
              <Icon name="message-circle" className="size-4.5" />
              문자
            </a>
            <LinkButton href={`tel:${digitsOf(call.phone)}`} icon="phone">
              전화
            </LinkButton>
          </>
        ) : (
          call.can_edit && (
            <LinkButton href={`#/children/${call.id}`} icon="pencil">
              연락처 입력
            </LinkButton>
          )
        )}
        <Button icon="check" className="ml-auto phone:ml-0 phone:min-w-full" onClick={() => setRecording(true)}>
          연락 기록
        </Button>
      </div>
      {recording && (
        <Dialog title="연락 기록" onClose={() => setRecording(false)}>
          <ContactForm
            call={call}
            onDone={async (id) => {
              await onDone();
              toast({ text: "연락을 기록했습니다.", undo: () => onUndo(id) });
            }}
            onClose={() => setRecording(false)}
          />
        </Dialog>
      )}
    </>
  );
}

function ContactForm({ call, onDone, onClose }: { call: Call; onDone: (id: number) => Promise<void>; onClose: () => void }) {
  const [note, setNote] = useState("");
  const { busy, problem, submit } = useAttempt();
  const hidden = useHidden();
  return (
    <form
      onSubmit={submit(async () => {
        const { id } = await post<{ id: number }>(`/care/${call.id}/contacts`, { kind: call.kind, note });
        await onDone(id);
      })}
    >
      <p>
        <Private>{call.name}</Private>에게 연락한 것을 오늘 날짜로 남깁니다. 연락할 아이 목록에서 빠지고, 아이 문서의 '일상' 기록에 남습니다.
      </p>
      <label className="mt-4 block">
        <span className="font-semibold">
          나눈 이야기 <span className="font-normal text-soft">(선택)</span>
        </span>
        {hidden ? (
          <span className="field mt-1 flex min-h-24 items-start justify-between">
            <Private wide>{null}</Private>
            <HideToggle />
          </span>
        ) : (
          <textarea
            rows={3}
            maxLength={1000}
            placeholder="예: 감기로 쉬었고 다음 주에 오기로 함"
            className="field mt-1 min-h-24 resize-y"
            value={note}
            onChange={(event) => setNote(event.target.value)}
          />
        )}
      </label>
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" icon="check" disabled={busy || hidden}>
          기록 저장
        </Button>
      </Actions>
    </form>
  );
}

/** 출석이 비어 있어 결석인지 알 수 없는 아이. 채우는 곳이 날짜마다의 출석부라 날짜로 묶는다. */
function Unclear({ list }: { list: Care["unclear"] }) {
  const days = [...new Set(list.flatMap((child) => child.missing))].sort().reverse();
  return (
    <Section title={`결석인지 알 수 없는 아이 ${list.length}명`} icon="circle-dashed">
      <p className="mb-2 text-soft">출석이 비어 있는 날이 있습니다. 출석부를 채우면 연락이 필요한지 알 수 있습니다.</p>
      <ul className="space-y-2">
        {days.map((day) => {
          const children = list.filter((child) => child.missing.includes(day));
          return (
            <li key={day} className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl bg-sun py-3 pr-3 pl-4 leading-snug text-sun-ink">
              <span className="min-w-52 flex-1">
                <b className="block font-semibold">{shortDate(day)}</b>
                {children.slice(0, NAMES_SHOWN).map((child, index) => (
                  <span key={child.id}>
                    {index > 0 && ", "}
                    <Private>{child.name}</Private>
                  </span>
                ))}
                {children.length > NAMES_SHOWN && ` 외 ${children.length - NAMES_SHOWN}명`}
              </span>
              <LinkButton href={`#/attendance/${day}`} icon="clipboard-check">
                출석 입력
              </LinkButton>
            </li>
          );
        })}
      </ul>
    </Section>
  );
}
