import { type ReactNode, useState } from "react";
import { type Duties, type Me, type TeacherAccount, call, post } from "../../api";
import { Avatar } from "../../Stage";
import { Icon } from "../../icons";
import { Actions, Bar, Button, Dialog, Field, LinkButton, Loaded, Problem, Section, useAction, useAttempt, useLoad, useToast } from "../../ui";

const ROLES: { role: Duties; name: string; note: string }[] = [
  { role: "homeroom", name: "담임", note: "담당 반 아이의 문서와 기록을 봅니다." },
  { role: "pastor", name: "교역자", note: "모든 아이의 문서와 심방 기록을 봅니다." },
  { role: "events", name: "행사 담당", note: "행사를 준비합니다. 아이 문서는 보지 않습니다." },
  { role: "broadcast", name: "방송반", note: "예배 화면을 맡습니다. 아이 문서는 보지 않습니다." },
];

const summary = (teacher: TeacherAccount) =>
  [
    ...(teacher.role === "admin" ? ["관리자"] : []),
    ...ROLES.filter(({ role }) => teacher.roles.includes(role)).map(({ role, name }) =>
      role === "homeroom" ? (teacher.classes.length > 0 ? `${teacher.classes.join(", ")} ${name}` : `${name} (담당 반 없음)`) : name,
    ),
  ].join(", ") || "역할 없음";

type Open = { kind: "add" } | { kind: "edit" | "password"; teacher: TeacherAccount };

export function Teachers({ me }: { me: Me }) {
  const [load, reload] = useLoad<TeacherAccount[]>("/teachers?stopped=true");
  const [open, setOpen] = useState<Open | null>(null);
  const toast = useToast();
  const { busy, run } = useAction();
  const close = () => setOpen(null);
  const done = async (text: string) => {
    await reload();
    close();
    toast({ text });
  };
  const turn = (teacher: TeacherAccount, on: boolean) =>
    run(async () => {
      await post(`/teachers/${teacher.id}/${on ? "resume" : "stop"}`);
      await reload();
      toast({
        text: on ? `${teacher.name} 선생님이 다시 로그인할 수 있습니다.` : `${teacher.name} 선생님의 사용을 중지했습니다. 남은 순서는 다시 편성됩니다.`,
        undo: () => void turn(teacher, !on),
      });
    });

  return (
    <Loaded load={load} retry={reload}>
      {(all) => {
        const people = all.filter((teacher) => teacher.role !== "tablet");
        const stopped = people.filter((teacher) => !teacher.active);
        return (
          <>
            <div className="w-full max-w-184">
              <ul className="divide-y divide-line border-y border-line">
                {people
                  .filter((teacher) => teacher.active)
                  .map((teacher) => (
                    <Person key={teacher.id} teacher={teacher}>
                      {teacher.roles.includes("homeroom") && teacher.classes.length === 0 && (
                        <LinkButton tone="text" href="#/rules/classes">
                          담당 반 지정
                        </LinkButton>
                      )}
                      <Button tone="plain" icon="pencil" onClick={() => setOpen({ kind: "edit", teacher })}>
                        수정
                      </Button>
                      <Button tone="text" onClick={() => setOpen({ kind: "password", teacher })}>
                        비밀번호 재설정
                      </Button>
                      {teacher.id !== me.id && (
                        <Button tone="text" disabled={busy} onClick={() => turn(teacher, false)}>
                          사용 중지
                        </Button>
                      )}
                    </Person>
                  ))}
              </ul>
              {stopped.length > 0 && (
                <Section title="사용을 중지한 선생님">
                  <ul className="divide-y divide-line border-y border-line">
                    {stopped.map((teacher) => (
                      <Person key={teacher.id} teacher={teacher}>
                        <Button tone="plain" icon="undo-2" disabled={busy} onClick={() => turn(teacher, true)}>
                          사용 재개
                        </Button>
                      </Person>
                    ))}
                  </ul>
                </Section>
              )}
            </div>
            <Bar title={`선생님 ${people.length - stopped.length}명`} note="처음 로그인하면 세 단계 안내가 나옵니다.">
              <Button icon="user-round-plus" onClick={() => setOpen({ kind: "add" })}>
                선생님 추가
              </Button>
            </Bar>
            {open?.kind === "add" && (
              <Dialog title="선생님 추가" onClose={close}>
                <Add onClose={close} onSaved={(name) => done(`${name} 선생님을 추가했습니다.`)} />
              </Dialog>
            )}
            {open?.kind === "edit" && (
              <Dialog title={`${open.teacher.name} 선생님`} onClose={close}>
                <Edit teacher={open.teacher} onClose={close} onSaved={() => done("선생님 정보를 저장했습니다.")} />
              </Dialog>
            )}
            {open?.kind === "password" && (
              <Dialog title={`${open.teacher.name} 선생님 비밀번호 재설정`} onClose={close}>
                <NewPassword teacher={open.teacher} onClose={close} onSaved={() => done("비밀번호를 바꿨습니다. 새 비밀번호를 선생님에게 알려 주세요.")} />
              </Dialog>
            )}
          </>
        );
      }}
    </Loaded>
  );
}

const Person = ({ teacher, children }: { teacher: TeacherAccount; children: ReactNode }) => (
  <li className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5">
    <Avatar id={teacher.id} letter={teacher.name[0]!} />
    <span className="min-w-52 flex-1 leading-snug">
      <b className="font-semibold">{teacher.name}</b>
      <span className="block text-soft">{summary(teacher)}</span>
    </span>
    <span className="flex flex-wrap gap-1">{children}</span>
  </li>
);

const FirstPassword = ({ value, onChange }: { value: string; onChange: (value: string) => void }) => (
  <Field
    label="새 비밀번호"
    hint="10자 이상. 선생님에게 전해야 하므로 글자가 그대로 보입니다. 로그인한 뒤 내 설정에서 바꾸도록 안내해 주세요."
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

const BLANK = { name: "", login_id: "", password: "", google_email: "", first_sunday: "" };

function Add({ onSaved, onClose }: { onSaved: (name: string) => Promise<void>; onClose: () => void }) {
  const [form, setForm] = useState(BLANK);
  const [roles, setRoles] = useState<Duties[]>([]);
  const { busy, problem, submit } = useAttempt();
  const bind = (name: keyof typeof BLANK) => ({
    value: form[name],
    onChange: (event: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [name]: event.target.value }),
  });
  return (
    <form
      className="space-y-4"
      onSubmit={submit(async () => {
        await post("/teachers", { ...form, roles, first_sunday: form.first_sunday || null });
        await onSaved(form.name);
      })}
    >
      <Field label="이름" required maxLength={40} autoComplete="off" {...bind("name")} />
      <Field label="아이디" required maxLength={40} autoComplete="off" autoCapitalize="none" {...bind("login_id")} />
      <FirstPassword value={form.password} onChange={(password) => setForm({ ...form, password })} />
      <RolePicker value={roles} onChange={setRoles} />
      {roles.includes("homeroom") && <p className="text-soft">담당 반은 추가한 뒤에 운영 기준의 '반과 담임'에서 정합니다.</p>}
      <Field label="구글 계정 (선택)" hint="입력하면 드라이브에 올린 사진이 이 이름으로 모입니다." type="email" autoComplete="off" {...bind("google_email")} />
      <Field label="첫 출석 주일 (신입 선생님만)" hint="입력하면 웰컴 마니또가 저절로 연결됩니다." type="date" {...bind("first_sunday")} />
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

function Edit({ teacher, onSaved, onClose }: { teacher: TeacherAccount; onSaved: () => Promise<void>; onClose: () => void }) {
  const [name, setName] = useState(teacher.name);
  const [email, setEmail] = useState(teacher.google_email ?? "");
  const [admin, setAdmin] = useState(teacher.role === "admin");
  const [roles, setRoles] = useState(teacher.roles);
  const [serves, setServes] = useState(teacher.serves);
  const { busy, problem, submit } = useAttempt();
  const leavesClass = teacher.classes.length > 0 && !roles.includes("homeroom");
  return (
    <form
      className="space-y-4"
      onSubmit={submit(async () => {
        await call("PUT", `/teachers/${teacher.id}`, { name, google_email: email || null, admin, roles, serves });
        await onSaved();
      })}
    >
      <Field label="이름" required maxLength={40} value={name} onChange={(event) => setName(event.target.value)} />
      <p>
        <span className="font-semibold">아이디</span> <span className="ml-2 text-soft">{teacher.login_id}</span>
      </p>
      <RolePicker value={roles} onChange={setRoles} />
      {leavesClass && (
        <p role="status" className="flex gap-2 rounded-2xl bg-sun p-3.5 leading-snug text-sun-ink">
          <Icon name="triangle-alert" className="size-5.5" />
          저장하면 {teacher.classes.join(", ")} 담당이 함께 해제됩니다.
        </p>
      )}
      {!leavesClass && roles.includes("homeroom") && <p className="text-soft">담당 반은 운영 기준의 '반과 담임'에서 정합니다.</p>}
      <Toggle label="관리자" note="설정을 바꾸고 모든 아이의 문서를 봅니다." checked={admin} onChange={setAdmin} />
      <Toggle label="기도와 광고 순서에 포함" note="끄면 순서를 편성할 때 빠집니다." checked={serves} onChange={setServes} />
      <Field label="구글 계정 (선택)" hint="드라이브에 올린 사진이 이 이름으로 모입니다." type="email" autoComplete="off" value={email} onChange={(event) => setEmail(event.target.value)} />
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

function NewPassword({ teacher, onSaved, onClose }: { teacher: TeacherAccount; onSaved: () => Promise<void>; onClose: () => void }) {
  const [password, setPassword] = useState("");
  const { busy, problem, submit } = useAttempt();
  return (
    <form
      onSubmit={submit(async () => {
        await post(`/teachers/${teacher.id}/password`, { password });
        await onSaved();
      })}
    >
      <p className="mb-4">저장하면 이 선생님은 모든 기기에서 다시 로그인해야 합니다.</p>
      <FirstPassword value={password} onChange={setPassword} />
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
