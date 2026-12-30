import { type ReactNode, useRef, useState } from "react";
import { type Duties, call, post } from "../../api";
import {
  Actions,
  Button,
  Choices,
  Dialog,
  Field,
  Loaded,
  Picker,
  Pill,
  Problem,
  Section,
  momentOf,
  plainDate,
  todayInKorea,
  useAction,
  useAttempt,
  useLoad,
  usePolling,
  useToast,
} from "../../ui";

type Role = "admin" | Duties;
/** 관리자가 적는 값. */
interface Form {
  name: string;
  body: string;
  audience: "everyone" | "roles" | "people";
  roles: Role[];
  teacher_ids: number[];
  repeats: "now" | "once" | "weekly" | "monthly";
  send_on: string | null;
  /** 월요일이 1, 일요일이 7. */
  weekday: number | null;
  month_day: number | null;
  /** "10:00" */
  send_at: string | null;
}
interface Kind extends Form {
  id: number;
  active: boolean;
  next_at: string | null;
  template_id: string | null;
  state: "미등록" | "승인 대기" | "승인";
  last_at: string | null;
  last_count: number | null;
}
interface Person {
  id: number;
  name: string;
  roles: Role[];
}
interface Sheet {
  kinds: Kind[];
  teachers: Person[];
  variables: string[];
}

const ROLES: { role: Role; name: string }[] = [
  { role: "admin", name: "관리자" },
  { role: "pastor", name: "교역자" },
  { role: "homeroom", name: "담임" },
  { role: "events", name: "행사 담당" },
  { role: "broadcast", name: "방송반" },
];
const DAYS = ["월", "화", "수", "목", "금", "토", "일"];
const CHECK_MS = 15_000;
const BLANK: Form = {
  name: "",
  body: "",
  audience: "everyone",
  roles: [],
  teacher_ids: [],
  repeats: "now",
  send_on: null,
  weekday: null,
  month_day: null,
  send_at: null,
};

const clock = (at: string) => new Date(`2000-01-01T${at}`).toLocaleTimeString("ko-KR", { hour: "numeric", minute: "2-digit" });

function whenOf({ repeats, send_on, weekday, month_day, send_at }: Form): string {
  if (repeats === "now" || !send_at) return "바로 보내는 알림";
  if (repeats === "once") return `${plainDate(send_on!)} ${clock(send_at)}에 한 번`;
  return `${repeats === "weekly" ? `매주 ${DAYS[weekday! - 1]}요일` : `매월 ${month_day}일`} ${clock(send_at)}`;
}

/** 지금 보내면 받을 선생님. 고른 뒤에 사용이 중지된 선생님은 빠진다. */
const receivers = ({ audience, roles, teacher_ids }: Form, teachers: Person[]) =>
  teachers.filter((each) => audience === "everyone" || (audience === "roles" ? each.roles.some((role) => roles.includes(role)) : teacher_ids.includes(each.id)));

function whoOf(form: Form, teachers: Person[]): string {
  if (form.audience === "everyone") return "모든 선생님";
  if (form.audience === "roles") return ROLES.filter(({ role }) => form.roles.includes(role)).map(({ name }) => name).join(", ");
  const names = receivers(form, teachers).map(({ name }) => name);
  return names.length > 3 ? `${names.slice(0, 3).join(", ")} 외 ${names.length - 3}명` : names.join(", ") || "받을 선생님 없음";
}

const soon = ({ next_at }: Kind) => next_at !== null && Date.parse(next_at) <= Date.now();

type Open = { on: "add" } | { on: "edit" | "more" | "send" | "approve"; kind: Kind };

/** 관리자가 직접 만들어 선생님에게 보내는 알림. 앱의 알림 창으로 언제나 전달한다. */
export function AlertKinds() {
  const [load, reload] = useLoad<Sheet>("/alert-kinds");
  const [open, setOpen] = useState<Open | null>(null);
  const toast = useToast();
  const { busy, run } = useAction();
  // 보내는 중인 알림이 있으면 보낸 결과가 나올 때까지 확인한다.
  usePolling(() => load.state === "ready" && load.data.kinds.some(soon) && reload(), CHECK_MS);
  const close = () => setOpen(null);
  const done = async (text: string, undo?: () => Promise<void>) => {
    await reload();
    close();
    toast({ text, undo: undo && (() => void run(undo)) });
  };
  const turn = async (kind: Kind, on: boolean) => {
    await call("PUT", `/alert-kinds/${kind.id}/active`, { on });
    await done(on ? `'${kind.name}' 알림을 다시 보냅니다.` : `'${kind.name}' 알림을 중지했습니다.`, () => turn(kind, !on));
  };
  const remove = async (kind: Kind) => {
    await call("DELETE", `/alert-kinds/${kind.id}`);
    await done(`'${kind.name}' 알림을 삭제했습니다.`, async () => {
      await post(`/alert-kinds/${kind.id}/restore`);
      await reload();
    });
  };
  return (
    <Section
      title="직접 만든 알림"
      icon="megaphone"
      action={
        <Button tone="plain" icon="plus" disabled={load.state !== "ready"} onClick={() => setOpen({ on: "add" })}>
          알림 추가
        </Button>
      }
    >
      <p className="mb-3 text-soft">선생님의 알림 창으로 보냅니다. 카톡은 승인 번호를 등록한 알림만 함께 보냅니다.</p>
      <Loaded load={load} retry={reload}>
        {(sheet) => (
          <>
            {sheet.kinds.length === 0 ? (
              <p className="rounded-2xl bg-paper p-5 leading-relaxed">
                아직 만든 알림이 없습니다. 교사 기도회, 회의 안내처럼 선생님에게 알릴 것을 추가해 보세요.
              </p>
            ) : (
              <ul className="divide-y divide-line border-y border-line">
                {sheet.kinds.map((kind) => (
                  <li key={kind.id} className="flex flex-wrap items-center gap-x-3 gap-y-1.5 py-3">
                    <span className="min-w-52 flex-1 leading-snug">
                      <b className="font-semibold">{kind.name}</b>
                      {!kind.active && <span className="ml-2 inline-block rounded-full bg-paper px-2.5 text-base leading-7 font-medium">사용 중지</span>}
                      <span className="block">
                        {whenOf(kind)}, {whoOf(kind, sheet.teachers)}
                      </span>
                      <span className="block text-soft">
                        {soon(kind)
                          ? "1분 안에 보냅니다."
                          : kind.last_at
                            ? `${momentOf(kind.last_at)}에 ${kind.last_count}명에게 보냈습니다.`
                            : "아직 보내지 않았습니다."}
                      </span>
                    </span>
                    <span className="flex gap-1.5">
                      <Button tone="plain" aria-label={`${kind.name} 수정`} onClick={() => setOpen({ on: "edit", kind })}>
                        수정
                      </Button>
                      <Button tone="text" aria-label={`${kind.name} 더 보기`} onClick={() => setOpen({ on: "more", kind })}>
                        더 보기
                      </Button>
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {(open?.on === "add" || open?.on === "edit") && (
              <Dialog key={open.on} title={open.on === "add" ? "알림 추가" : "알림 수정"} onClose={close}>
                <Edit sheet={sheet} kind={open.on === "edit" ? open.kind : null} onSaved={done} onClose={close} />
              </Dialog>
            )}
            {open?.on === "more" && (
              <Dialog key="more" title={open.kind.name} onClose={close}>
                <More
                  kind={open.kind}
                  busy={busy}
                  onSend={() => setOpen({ on: "send", kind: open.kind })}
                  onApprove={() => setOpen({ on: "approve", kind: open.kind })}
                  onTurn={() => void run(() => turn(open.kind, !open.kind.active))}
                  onRemove={() => void run(() => remove(open.kind))}
                  onClose={close}
                />
              </Dialog>
            )}
            {open?.on === "send" && (
              <Dialog key="send" title="지금 보내기" onClose={close}>
                <SendNow kind={open.kind} who={receivers(open.kind, sheet.teachers).length} onSaved={done} onClose={close} />
              </Dialog>
            )}
            {open?.on === "approve" && (
              <Dialog key="approve" title="카톡 승인 번호" onClose={close}>
                <Approve kind={open.kind} onSaved={done} onClose={close} />
              </Dialog>
            )}
          </>
        )}
      </Loaded>
    </Section>
  );
}

const Act = ({ title, note, children }: { title: string; note: string; children: ReactNode }) => (
  <li className="flex flex-wrap items-center gap-x-3 gap-y-1.5 py-3">
    <span className="min-w-52 flex-1 leading-snug">
      <b className="font-semibold">{title}</b>
      <span className="block text-soft">{note}</span>
    </span>
    {children}
  </li>
);

const STATES: Record<Kind["state"], string> = {
  미등록: "지금은 앱의 알림 창으로만 보냅니다.",
  "승인 대기": "문구가 바뀌어 카톡 발송을 멈췄습니다. 새 승인 번호를 등록하면 다시 보냅니다.",
  승인: "카톡 알림에 동의한 선생님에게 카톡도 보냅니다.",
};

/** 가끔 하는 일을 모은다. 자주 하는 수정은 목록에 있다. */
function More({
  kind,
  busy,
  onSend,
  onApprove,
  onTurn,
  onRemove,
  onClose,
}: {
  kind: Kind;
  busy: boolean;
  onSend: () => void;
  onApprove: () => void;
  onTurn: () => void;
  onRemove: () => void;
  onClose: () => void;
}) {
  return (
    <>
      <ul className="divide-y divide-line border-y border-line">
        {kind.active && (
          <Act title="지금 보낼 때" note={kind.repeats === "now" ? "같은 내용을 한 번 더 보냅니다." : "정한 때와 별도로 한 번 더 보냅니다."}>
            <Button tone="plain" onClick={onSend}>
              지금 보내기
            </Button>
          </Act>
        )}
        <Act title="카톡으로도 보낼 때" note={STATES[kind.state]}>
          <Button tone="plain" onClick={onApprove}>
            카톡 승인 번호
          </Button>
        </Act>
        <Act title={kind.active ? "당분간 보내지 않을 때" : "다시 보낼 때"} note={kind.active ? "만든 내용은 남아 있습니다." : "중지한 동안 지난 알림은 보내지 않습니다."}>
          <Button tone="plain" disabled={busy} onClick={onTurn}>
            {kind.active ? "사용 중지" : "사용 재개"}
          </Button>
        </Act>
        <Act title="필요 없을 때" note="이미 보낸 알림은 선생님의 알림 창에 남습니다.">
          <Button tone="danger" disabled={busy} onClick={onRemove}>
            삭제
          </Button>
        </Act>
      </ul>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          닫기
        </Button>
      </Actions>
    </>
  );
}

interface Saving {
  onSaved: (text: string) => Promise<void>;
  onClose: () => void;
}

/** 보낸 알림은 거둘 수 없으므로 내용과 받는 사람을 다시 보여 준다. */
function SendNow({ kind, who, onSaved, onClose }: { kind: Kind; who: number } & Saving) {
  const { busy, problem, attempt } = useAttempt();
  return (
    <>
      <p className="rounded-2xl bg-paper p-4 leading-relaxed whitespace-pre-line">{kind.body}</p>
      <p className="mt-3">
        선생님 {who}명에게 보냅니다. 보낸 알림은 취소할 수 없습니다.
      </p>
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button
          icon="send"
          disabled={busy || who === 0}
          onClick={() =>
            void attempt(async () => {
              await post(`/alert-kinds/${kind.id}/send`);
              await onSaved(`1분 안에 선생님 ${who}명에게 보냅니다.`);
            })
          }
        >
          보내기
        </Button>
      </Actions>
    </>
  );
}

function Approve({ kind, onSaved, onClose }: { kind: Kind } & Saving) {
  const [id, setId] = useState(kind.state === "승인" ? (kind.template_id ?? "") : "");
  const { busy, problem, submit } = useAttempt();
  return (
    <form
      onSubmit={submit(async () => {
        await post(`/alert-kinds/${kind.id}/approve`, { template_id: id.trim() });
        await onSaved(id.trim() ? "승인 번호를 등록했습니다." : "승인 번호를 지웠습니다. 앱의 알림 창으로만 보냅니다.");
      })}
    >
      <p className="mb-2">솔라피에서 아래 문구 그대로 알림톡 템플릿을 등록하고, 카카오의 승인을 받은 뒤 나오는 번호를 입력합니다.</p>
      <p className="mb-4 rounded-2xl bg-paper p-4 leading-relaxed whitespace-pre-line select-all">{kind.body}</p>
      <Field
        label="승인된 템플릿 번호"
        hint={kind.template_id ? "비우고 저장하면 카톡으로 보내지 않습니다." : "문구를 고치면 승인을 다시 받아야 합니다."}
        required={!kind.template_id}
        maxLength={100}
        autoComplete="off"
        value={id}
        onChange={(event) => setId(event.target.value)}
      />
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" disabled={busy}>
          저장
        </Button>
      </Actions>
    </form>
  );
}

const flip = <T,>(list: T[], one: T) => (list.includes(one) ? list.filter((each) => each !== one) : [...list, one]);

function Edit({ sheet: { teachers, variables }, kind, onSaved, onClose }: { sheet: Sheet; kind: Kind | null } & Saving) {
  const [form, setForm] = useState<Form>(kind ?? BLANK);
  const body = useRef<HTMLTextAreaElement>(null);
  const { busy, problem, submit } = useAttempt();
  const put = (next: Partial<Form>) => setForm((now) => ({ ...now, ...next }));
  const count = receivers(form, teachers).length;
  /** 바로 보내는 알림의 문구를 고치는 것만으로는 다시 보내지 않는다. */
  const sends = form.repeats === "now" && kind?.repeats !== "now" && kind?.active !== false;

  /** 고르지 않은 값이 남지 않게 처음 값을 함께 적는다. */
  const repeat = (repeats: Form["repeats"]) =>
    put({
      repeats,
      send_at: form.send_at ?? "10:00",
      ...(repeats === "once" && { send_on: form.send_on ?? todayInKorea() }),
      ...(repeats === "weekly" && { weekday: form.weekday ?? 7 }),
      ...(repeats === "monthly" && { month_day: form.month_day ?? 1 }),
    });
  /** 글자를 적던 자리에 넣고, 이어서 적을 수 있게 커서를 그 뒤로 옮긴다. */
  const insert = (variable: string) => {
    const area = body.current!;
    const { selectionStart: from, selectionEnd: to } = area;
    const word = `#{${variable}}`;
    put({ body: form.body.slice(0, from) + word + form.body.slice(to) });
    requestAnimationFrame(() => {
      area.focus();
      area.setSelectionRange(from + word.length, from + word.length);
    });
  };
  const { name, body: text, audience, roles, teacher_ids, repeats, send_on, weekday, month_day, send_at } = form;
  return (
    <form
      className="space-y-5"
      onSubmit={submit(async () => {
        const values: Form = { name, body: text, audience, roles, teacher_ids, repeats, send_on, weekday, month_day, send_at };
        const { warning } = kind
          ? await call<{ warning: string | null }>("PUT", `/alert-kinds/${kind.id}`, values)
          : await post<{ warning: string | null }>("/alert-kinds", values);
        const told = sends ? `1분 안에 선생님 ${count}명에게 보냅니다.` : kind ? "알림을 수정했습니다." : "알림을 추가했습니다.";
        await onSaved(warning ? `${told} ${warning}` : told);
      })}
    >
      <Field label="이름" placeholder="예: 교사 기도회" required maxLength={40} autoComplete="off" value={name} onChange={(event) => put({ name: event.target.value })} />
      <div>
        <label className="block">
          <span className="font-semibold">내용</span>
          <textarea
            ref={body}
            required
            rows={4}
            maxLength={1000}
            placeholder="예: 오늘 저녁 8시에 교사 기도회가 있습니다."
            className="field mt-1 leading-relaxed"
            value={text}
            onChange={(event) => put({ body: event.target.value })}
          />
        </label>
        <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1">
          {variables.map((variable) => (
            <button key={variable} type="button" className="press min-h-11 rounded-full bg-leaf px-4 font-medium" onClick={() => insert(variable)}>
              받는 선생님 {variable} 넣기
            </button>
          ))}
          <span className="text-soft">학생의 이름과 연락처는 적지 않습니다.</span>
        </div>
      </div>
      <div>
        <Choices
          label="받는 사람"
          options={[
            { value: "everyone", label: "모든 선생님" },
            { value: "roles", label: "역할별" },
            { value: "people", label: "직접 선택" },
          ]}
          value={audience}
          onChange={(next) => put({ audience: next })}
        />
        {audience !== "everyone" && (
          <div role="group" aria-label={audience === "roles" ? "받을 역할" : "받을 선생님"} className="mt-3 flex max-h-64 flex-wrap gap-2 overflow-y-auto p-0.5">
            {audience === "roles"
              ? ROLES.map((each) => (
                  <Pill key={each.role} pressed={roles.includes(each.role)} onClick={() => put({ roles: flip(roles, each.role) })}>
                    {each.name}
                  </Pill>
                ))
              : teachers.map((each) => (
                  <Pill key={each.id} pressed={teacher_ids.includes(each.id)} onClick={() => put({ teacher_ids: flip(teacher_ids, each.id) })}>
                    {each.name}
                  </Pill>
                ))}
          </div>
        )}
        <p className="mt-2 text-soft">지금 받을 선생님은 {count}명입니다.</p>
      </div>
      <div>
        <Choices
          label="보내는 때"
          options={[
            { value: "now", label: "지금 바로" },
            { value: "once", label: "한 번" },
            { value: "weekly", label: "매주" },
            { value: "monthly", label: "매월" },
          ]}
          value={repeats}
          onChange={repeat}
        />
        {repeats === "now" ? (
          <p className="mt-2 text-soft">
            {sends ? "저장하면 바로 보냅니다. 보낸 알림은 취소할 수 없습니다." : "저장만 하고 보내지 않습니다. 다시 보내려면 '더 보기'에서 '지금 보내기'를 눌러 주세요."}
          </p>
        ) : (
          <div className="mt-3 grid grid-cols-2 gap-3">
            {repeats === "once" && (
              <Field label="날짜" type="date" required min={todayInKorea()} value={send_on ?? ""} onChange={(event) => put({ send_on: event.target.value || null })} />
            )}
            {repeats === "weekly" && (
              <Picker label="요일" options={DAYS.map((day, index) => ({ value: index + 1, label: `${day}요일` }))} value={weekday} onChange={(next) => put({ weekday: next })} />
            )}
            {repeats === "monthly" && (
              <Picker
                label="날짜"
                options={Array.from({ length: 31 }, (_, index) => ({ value: index + 1, label: `${index + 1}일` }))}
                value={month_day}
                onChange={(next) => put({ month_day: next })}
              />
            )}
            <Field label="시각" type="time" required value={send_at ?? ""} onChange={(event) => put({ send_at: event.target.value || null })} />
          </div>
        )}
        {repeats === "monthly" && month_day !== null && month_day > 28 && <p className="mt-2 text-soft">{month_day}일이 없는 달에는 마지막 날에 보냅니다.</p>}
      </div>
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" icon={sends ? "send" : undefined} disabled={busy}>
          {sends ? "저장하고 보내기" : "저장"}
        </Button>
      </Actions>
    </form>
  );
}
