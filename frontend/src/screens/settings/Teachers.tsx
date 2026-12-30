import { type ReactNode, useState } from "react";
import { ApiError, type Duties, type Me, type TeacherAccount, call, post } from "../../api";
import { Avatar } from "../../Stage";
import { Icon } from "../../icons";
import { Private } from "../../privacy";
import {
  Actions,
  Bar,
  Button,
  Dialog,
  Field,
  Loaded,
  MobileField,
  Problem,
  Section,
  dashed,
  plainDate,
  todayInKorea,
  useAction,
  useAttempt,
  useLoad,
  useToast,
} from "../../ui";
import { CodeDialog, type LoginCode, type MyDevices } from "./devices";

const ROLES: { role: Duties; name: string; note: string }[] = [
  { role: "homeroom", name: "담임", note: "담당 반 아이의 문서를 수정합니다." },
  { role: "pastor", name: "교역자", note: "모든 아이의 문서를 수정하고 신청 목록을 봅니다." },
  { role: "events", name: "행사 담당", note: "행사를 준비하고 신청과 입금을 관리합니다." },
  { role: "broadcast", name: "방송반", note: "예배 화면을 맡습니다." },
];

const summary = (teacher: TeacherAccount) =>
  [
    ...(teacher.role === "admin" ? ["관리자"] : []),
    ...ROLES.filter(({ role }) => teacher.roles.includes(role)).map(({ role, name }) =>
      role === "homeroom" ? (teacher.classes.length > 0 ? `${teacher.classes.join(", ")} ${name}` : `${name} (담당 반 없음)`) : name,
    ),
  ].join(", ") || "역할 없음";

const period = ({ serves_from, serves_until }: TeacherAccount) =>
  [serves_from && `${plainDate(serves_from)}부터`, serves_until && `${plainDate(serves_until)}까지`].filter(Boolean).join(" ") || "사역 기간 미입력";

/** 종료일이 지나면 로그인할 수 없다. 종료일 당일까지는 쓸 수 있다. */
const ended = (until: string | null) => !!until && until < todayInKorea();

/** 관리자가 적는 기본 정보. 빈 글자는 미입력이다. */
type Service = Record<"name" | "phone" | "serves_from" | "serves_until", string>;
const serviceOf = (teacher: TeacherAccount): Service => ({
  name: teacher.name,
  phone: teacher.phone ?? "",
  serves_from: teacher.serves_from ?? "",
  serves_until: teacher.serves_until ?? "",
});

type Open = { kind: "add" } | { kind: "edit" | "password" | "more" | "ask" | "powers"; teacher: TeacherAccount } | { kind: "code"; name: string; made: LoginCode };

export function Teachers({ me }: { me: Me }) {
  const [load, reload] = useLoad<TeacherAccount[]>("/teachers?stopped=true");
  const [mine] = useLoad<MyDevices>("/me/devices");
  /** 처음 로그인하는 기기에서 확인 번호를 묻는 앱인지. */
  const asks = mine.state === "ready" && mine.data.asks;
  const [open, setOpen] = useState<Open | null>(null);
  const toast = useToast();
  const { busy, run } = useAction();
  const close = () => setOpen(null);
  const done = async (text: string) => {
    await reload();
    close();
    toast({ text });
  };
  const turn = async (teacher: TeacherAccount, on: boolean) => {
    const over = ended(teacher.serves_until);
    if (on) await post(`/teachers/${teacher.id}/resume`);
    // 사용 재개를 취소할 때는 지워진 종료일을 다시 저장한다. 지난 종료일을 저장하면 사용도 중지된다.
    else if (over) await call("PUT", `/teachers/${teacher.id}`, serviceOf(teacher));
    else await post(`/teachers/${teacher.id}/stop`);
    await reload();
    close();
    toast({
      text: on
        ? `${teacher.name} 선생님이 다시 로그인할 수 있습니다.${over ? " 지난 종료일은 지웠습니다." : ""}`
        : `${teacher.name} 선생님의 사용을 중지했습니다. 남은 순서는 다시 편성됩니다.`,
      undo: () => void run(() => turn(teacher, !on)),
    });
  };

  return (
    <Loaded load={load} retry={reload}>
      {(all) => {
        const people = all.filter((teacher) => teacher.role !== "tablet");
        const stopped = people.filter((teacher) => !teacher.active);
        const self = people.find((teacher) => teacher.id === me.id)!;
        return (
          <>
            <div className="w-full max-w-184">
              <ul className="divide-y divide-line border-y border-line">
                {people
                  .filter((teacher) => teacher.active)
                  .map((teacher) => (
                    <Person key={teacher.id} teacher={teacher}>
                      <Button tone="plain" className="phone:px-3" onClick={() => setOpen({ kind: "edit", teacher })}>
                        수정
                      </Button>
                      {teacher.id === me.id ? (
                        <Button tone="text" onClick={() => setOpen({ kind: "powers", teacher })}>
                          권한
                        </Button>
                      ) : (
                        <>
                          <Button tone="plain" className="phone:px-3" onClick={() => setOpen({ kind: "password", teacher })}>
                            비밀번호 초기화
                          </Button>
                          <Button tone="text" onClick={() => setOpen({ kind: "more", teacher })}>
                            더 보기
                          </Button>
                        </>
                      )}
                    </Person>
                  ))}
              </ul>
              {stopped.length > 0 && (
                <Section title="사용을 중지한 선생님">
                  <ul className="divide-y divide-line border-y border-line">
                    {stopped.map((teacher) => (
                      <Person key={teacher.id} teacher={teacher}>
                        <Button tone="plain" icon="undo-2" disabled={busy} onClick={() => run(() => turn(teacher, true))}>
                          사용 재개
                        </Button>
                      </Person>
                    ))}
                  </ul>
                </Section>
              )}
            </div>
            <Bar title={`선생님 ${people.length - stopped.length}명`} note={asks ? "처음 로그인하는 선생님에게는 확인 번호도 알려 주세요." : "처음 로그인하면 세 단계 안내가 나옵니다."}>
              <Button icon="user-round-plus" onClick={() => setOpen({ kind: "add" })}>
                선생님 추가
              </Button>
            </Bar>
            {open?.kind === "add" && (
              <Dialog title="선생님 추가" onClose={close}>
                <Add me={self} onClose={close} onSaved={(name) => done(`${name} 선생님을 추가했습니다.`)} />
              </Dialog>
            )}
            {open?.kind === "edit" && (
              <Dialog title={`${open.teacher.name} 선생님`} onClose={close}>
                <Edit teacher={open.teacher} onClose={close} onSaved={done} />
              </Dialog>
            )}
            {open?.kind === "password" && (
              <Dialog title={`${open.teacher.name} 선생님 비밀번호 초기화`} onClose={close}>
                <ResetPassword
                  me={self}
                  teacher={open.teacher}
                  onClose={close}
                  onSaved={() => done("비밀번호를 초기화했습니다. 임시 비밀번호를 선생님에게 알려 주세요.")}
                />
              </Dialog>
            )}
            {open?.kind === "more" && (
              <Dialog key="more" title={`${open.teacher.name} 선생님`} onClose={close}>
                <More
                  teacher={open.teacher}
                  asks={asks}
                  onCode={() => setOpen({ kind: "ask", teacher: open.teacher })}
                  onLoggedOut={() => done(`${open.teacher.name} 선생님을 모든 기기에서 로그아웃했습니다.`)}
                  onPowers={() => setOpen({ kind: "powers", teacher: open.teacher })}
                  onStop={() => turn(open.teacher, false)}
                  onClose={close}
                />
              </Dialog>
            )}
            {open?.kind === "ask" && (
              <Dialog key="ask" title={`${open.teacher.name} 선생님 확인 번호`} onClose={close}>
                <NewCode me={self} teacher={open.teacher} onClose={close} onMade={(made) => setOpen({ kind: "code", name: open.teacher.name, made })} />
              </Dialog>
            )}
            {open?.kind === "code" && <CodeDialog key="code" made={open.made} who={open.name} onClose={close} />}
            {open?.kind === "powers" && (
              <Dialog key="powers" title={`${open.teacher.name} 선생님 권한`} onClose={close}>
                <Powers me={self} teacher={open.teacher} onClose={close} onSaved={() => done("권한을 저장했습니다.")} />
              </Dialog>
            )}
          </>
        );
      }}
    </Loaded>
  );
}

const Person = ({ teacher, children }: { teacher: TeacherAccount; children: ReactNode }) => (
  <li className="flex flex-wrap items-center gap-x-3 gap-y-1.5 py-3">
    <Avatar id={teacher.id} letter={teacher.name[0]!} />
    <span className="min-w-52 flex-1 leading-snug">
      <b className="font-semibold">{teacher.name}</b>
      {teacher.role === "admin" && <span className="ml-2 inline-block rounded-full bg-leaf px-2.5 text-base leading-7 font-medium">관리자</span>}
      <span className="block text-soft tabular-nums">{teacher.phone ? <Private>{dashed(teacher.phone)}</Private> : "전화번호 미입력"}</span>
      <span className="block text-soft">{period(teacher)}</span>
    </span>
    <span className="flex flex-wrap gap-1.5">{children}</span>
  </li>
);

/** 가끔 하는 일을 상황별로 모은다. 자주 하는 수정과 비밀번호 초기화는 목록에 있다. */
function More({
  teacher,
  asks,
  onCode,
  onLoggedOut,
  onPowers,
  onStop,
  onClose,
}: {
  teacher: TeacherAccount;
  asks: boolean;
  onCode: () => void;
  onLoggedOut: () => Promise<void>;
  onPowers: () => void;
  onStop: () => Promise<void>;
  onClose: () => void;
}) {
  const [asking, setAsking] = useState(false);
  const { busy, problem, attempt } = useAttempt();
  if (asking)
    return (
      <>
        <p>
          {teacher.name} 선생님이 쓰던 모든 기기에서 로그아웃합니다.{" "}
          {asks ? "다시 로그인하려면 비밀번호와 확인 번호가 필요합니다." : "다시 쓰려면 비밀번호를 입력해야 합니다."}
        </p>
        <p className="mt-2">잃어버린 휴대폰에 비밀번호가 저장되어 있으면 비밀번호도 초기화해 주세요.</p>
        <Problem>{problem}</Problem>
        <Actions>
          <Button tone="plain" onClick={() => setAsking(false)}>
            취소
          </Button>
          <Button
            tone="danger"
            disabled={busy}
            onClick={() =>
              void attempt(async () => {
                await post(`/teachers/${teacher.id}/logout`);
                await onLoggedOut();
              })
            }
          >
            모두 로그아웃
          </Button>
        </Actions>
      </>
    );
  return (
    <>
      <LoginId teacher={teacher} />
      <ul className="mt-3 divide-y divide-line border-y border-line">
        {asks && (
          <Help title="처음 쓰는 기기에서 로그인할 때" note="선생님의 화면에 입력할 확인 번호를 만듭니다.">
            <Button tone="plain" onClick={onCode}>
              확인 번호
            </Button>
          </Help>
        )}
        <Help title="휴대폰을 잃어버렸을 때" note="로그인한 모든 기기에서 로그아웃합니다.">
          <Button tone="plain" onClick={() => setAsking(true)}>
            모든 기기 로그아웃
          </Button>
        </Help>
        <Help title="관리자나 역할을 정할 때" note={`지금 권한: ${summary(teacher)}`}>
          <Button tone="plain" onClick={onPowers}>
            권한
          </Button>
        </Help>
        <Help title="사역을 마쳤을 때" note="바로 로그인할 수 없게 됩니다. 지난 기록은 남습니다.">
          <Button tone="danger" disabled={busy} onClick={() => void attempt(onStop)}>
            사용 중지
          </Button>
        </Help>
      </ul>
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          닫기
        </Button>
      </Actions>
    </>
  );
}

const LoginId = ({ teacher }: { teacher: TeacherAccount }) => (
  <p>
    <span className="font-semibold">아이디</span> <span className="ml-2 text-soft">{teacher.login_id}</span>
  </p>
);

const Help = ({ title, note, children }: { title: string; note: string; children: ReactNode }) => (
  <li className="flex flex-wrap items-center gap-x-3 gap-y-1.5 py-3">
    <span className="min-w-52 flex-1 leading-snug">
      <b className="font-semibold">{title}</b>
      <span className="block text-soft">{note}</span>
    </span>
    {children}
  </li>
);

/** 계정을 바꾸기 전에 관리자 본인을 확인하는 칸. 다른 선생님의 비밀번호와 섞이지 않도록 언제나 마지막에 둔다. */
const MyPassword = ({ me, note, value, onChange }: { me: TeacherAccount; note?: string; value: string; onChange: (value: string) => void }) => (
  <div>
    {/* 브라우저가 이 비밀번호를 저장할 때 위에 적은 다른 선생님의 아이디와 묶지 않게 한다. */}
    <input hidden readOnly autoComplete="username" value={me.login_id} />
    <Field
      label="내 비밀번호"
      hint={`${note ?? ""}지금 로그인한 ${me.name} 선생님의 비밀번호를 입력합니다.`}
      type="password"
      autoComplete="current-password"
      required
      value={value}
      onChange={(event) => onChange(event.target.value)}
    />
  </div>
);

const FirstPassword = ({ value, onChange }: { value: string; onChange: (value: string) => void }) => (
  <Field
    label="임시 비밀번호"
    hint="10자 이상. 선생님에게 전해야 하므로 글자가 그대로 보입니다. 선생님은 처음 로그인할 때 본인의 비밀번호로 바꿉니다."
    required
    minLength={10}
    autoComplete="off"
    spellCheck={false}
    value={value}
    onChange={(event) => onChange(event.target.value)}
  />
);

function RolePicker({ value, onChange }: { value: Duties[]; onChange: (value: Duties[]) => void }) {
  return (
    <fieldset>
      <legend className="font-semibold">역할</legend>
      <div className="mt-1 divide-y divide-line border-y border-line">
        {ROLES.map(({ role, name, note }) => (
          <label key={role} className="flex min-h-14 items-center gap-3 py-1.5 leading-snug">
            <input
              type="checkbox"
              className="size-6 shrink-0 accent-button"
              checked={value.includes(role)}
              onChange={(event) => onChange(event.target.checked ? [...value, role] : value.filter((other) => other !== role))}
            />
            <span>
              <b className="font-semibold">{name}</b>
              <span className="block text-soft">{note}</span>
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

/** 추가와 수정에서 함께 쓰는 전화번호와 사역 기간. */
function ServiceFields({ value, before, onChange }: { value: Service; before?: TeacherAccount; onChange: (value: Service) => void }) {
  const moved = before?.phone && value.phone !== before.phone;
  return (
    <>
      <MobileField
        label="전화번호"
        hint={moved ? "번호를 바꾸면 카톡 알림은 선생님이 '내 설정'에서 다시 신청해야 합니다." : "카톡 알림은 선생님이 '내 설정'에서 직접 신청합니다."}
        value={value.phone}
        onChange={(phone) => onChange({ ...value, phone })}
      />
      <Field
        label="사역 시작일"
        hint={before ? undefined : "새로 시작하는 선생님은 오늘이나 그 뒤의 날짜를 입력하면 웰컴 마니또가 저절로 연결됩니다."}
        type="date"
        value={value.serves_from}
        onChange={(event) => onChange({ ...value, serves_from: event.target.value })}
      />
      <Field
        label="사역 종료일 (선택)"
        hint="이날까지 로그인할 수 있고, 다음 날 사용이 중지됩니다."
        type="date"
        min={value.serves_from}
        value={value.serves_until}
        onChange={(event) => onChange({ ...value, serves_until: event.target.value })}
      />
      {ended(value.serves_until) && <Warning>이미 지난 종료일입니다. 저장하면 바로 로그인할 수 없게 됩니다.</Warning>}
    </>
  );
}

const Warning = ({ children }: { children: ReactNode }) => (
  <p role="status" className="flex gap-2 rounded-2xl bg-sun p-3.5 leading-snug text-sun-ink">
    <Icon name="triangle-alert" className="size-5.5" />
    <span>{children}</span>
  </p>
);

function Add({ me, onSaved, onClose }: { me: TeacherAccount; onSaved: (name: string) => Promise<void>; onClose: () => void }) {
  const [form, setForm] = useState<Service>({ name: "", phone: "", serves_from: "", serves_until: "" });
  const [login, setLogin] = useState("");
  const [password, setPassword] = useState("");
  const [mine, setMine] = useState("");
  const { busy, problem, submit } = useAttempt();
  return (
    <form
      className="space-y-4"
      onSubmit={submit(async () => {
        await post("/teachers", { ...form, login_id: login, password, my_password: mine });
        await onSaved(form.name);
      })}
    >
      <Field label="이름" required maxLength={40} autoComplete="off" value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} />
      <Field label="아이디" required maxLength={40} autoComplete="off" autoCapitalize="none" value={login} onChange={(event) => setLogin(event.target.value)} />
      <FirstPassword value={password} onChange={setPassword} />
      <ServiceFields value={form} onChange={setForm} />
      <MyPassword me={me} value={mine} onChange={setMine} />
      <p className="text-soft">관리자나 교역자로 정할 선생님은 추가한 뒤 목록의 '더 보기'에서 권한을 정합니다.</p>
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" disabled={busy}>
          추가
        </Button>
      </Actions>
    </form>
  );
}

function Edit({ teacher, onSaved, onClose }: { teacher: TeacherAccount; onSaved: (told: string) => Promise<void>; onClose: () => void }) {
  const [form, setForm] = useState(() => serviceOf(teacher));
  const { busy, problem, submit } = useAttempt();
  return (
    <form
      className="space-y-4"
      onSubmit={submit(async () => {
        await call("PUT", `/teachers/${teacher.id}`, form);
        await onSaved(ended(form.serves_until) ? `${form.name} 선생님의 사용을 중지했습니다. 남은 순서는 다시 편성됩니다.` : "선생님 정보를 저장했습니다.");
      })}
    >
      <Field label="이름" required maxLength={40} autoComplete="off" value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} />
      <ServiceFields value={form} before={teacher} onChange={setForm} />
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

/** 볼 수 있는 자료와 맡은 일. 할 수 있는 일이 달라질 때만 본인을 확인한다. */
function Powers({ me, teacher, onSaved, onClose }: { me: TeacherAccount; teacher: TeacherAccount; onSaved: () => Promise<void>; onClose: () => void }) {
  const [admin, setAdmin] = useState(teacher.role === "admin");
  const [roles, setRoles] = useState(teacher.roles);
  const [serves, setServes] = useState(teacher.serves);
  const [email, setEmail] = useState(teacher.google_email ?? "");
  const [mine, setMine] = useState("");
  /** 이 화면을 연 뒤에 다른 관리자가 역할을 바꿔서 서버가 본인 확인을 요구했다. */
  const [asked, setAsked] = useState(false);
  const confirms = asked || admin !== (teacher.role === "admin") || ROLES.some(({ role }) => roles.includes(role) !== teacher.roles.includes(role));
  const { busy, problem, submit } = useAttempt();
  const leavesClass = teacher.classes.length > 0 && !roles.includes("homeroom");
  return (
    <form
      className="space-y-4"
      onSubmit={submit(async () => {
        const change = { admin, roles, serves, google_email: email || null, my_password: confirms ? mine : "" };
        await call("PUT", `/teachers/${teacher.id}/powers`, change).catch((error: unknown) => {
          if (error instanceof ApiError && error.status === 403) setAsked(true);
          throw error;
        });
        await onSaved();
      })}
    >
      <Toggle label="관리자" note="선생님 계정과 설정을 관리하고 모든 아이의 문서를 봅니다." checked={admin} onChange={setAdmin} />
      <RolePicker value={roles} onChange={setRoles} />
      {leavesClass && <Warning>저장하면 {teacher.classes.join(", ")} 담당이 함께 해제됩니다.</Warning>}
      {!leavesClass && roles.includes("homeroom") && <p className="text-soft">담당 반은 운영 기준의 '반과 담임'에서 정합니다.</p>}
      <Toggle label="기도와 광고 순서에 포함" note="끄면 순서를 편성할 때 빠집니다." checked={serves} onChange={setServes} />
      <Field label="구글 계정 (선택)" hint="드라이브에 올린 사진이 이 이름으로 모입니다." type="email" autoComplete="off" value={email} onChange={(event) => setEmail(event.target.value)} />
      {confirms && <MyPassword me={me} note="역할이나 관리자 여부를 바꿀 때 확인합니다. " value={mine} onChange={setMine} />}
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

const Toggle = ({ label, note, checked, onChange }: { label: string; note: string; checked: boolean; onChange: (on: boolean) => void }) => (
  <label className="flex min-h-12 items-center gap-3 leading-snug">
    <input type="checkbox" className="size-6 shrink-0 accent-button" checked={checked} onChange={(event) => onChange(event.target.checked)} />
    <span>
      <b className="font-semibold">{label}</b>
      <span className="block text-soft">{note}</span>
    </span>
  </label>
);

/** 확인 번호를 만들기 전에 본인을 확인한다. */
function NewCode({ me, teacher, onMade, onClose }: { me: TeacherAccount; teacher: TeacherAccount; onMade: (made: LoginCode) => void; onClose: () => void }) {
  const [mine, setMine] = useState("");
  const { busy, problem, submit } = useAttempt();
  return (
    <form className="space-y-4" onSubmit={submit(async () => onMade(await post<LoginCode>(`/teachers/${teacher.id}/code`, { my_password: mine })))}>
      <p>선생님이 새 기기에서 비밀번호 다음에 입력할 번호를 만듭니다. 비밀번호도 잊었으면 비밀번호부터 초기화해 주세요.</p>
      <MyPassword me={me} value={mine} onChange={setMine} />
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" disabled={busy}>
          번호 생성
        </Button>
      </Actions>
    </form>
  );
}

function ResetPassword({ me, teacher, onSaved, onClose }: { me: TeacherAccount; teacher: TeacherAccount; onSaved: () => Promise<void>; onClose: () => void }) {
  const [password, setPassword] = useState("");
  const [mine, setMine] = useState("");
  const { busy, problem, submit } = useAttempt();
  return (
    <form
      className="space-y-4"
      onSubmit={submit(async () => {
        await post(`/teachers/${teacher.id}/password`, { password, my_password: mine });
        await onSaved();
      })}
    >
      <p>초기화하면 이 선생님은 모든 기기에서 다시 로그인해야 합니다.</p>
      <LoginId teacher={teacher} />
      <FirstPassword value={password} onChange={setPassword} />
      <MyPassword me={me} value={mine} onChange={setMine} />
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" disabled={busy}>
          초기화
        </Button>
      </Actions>
    </form>
  );
}
