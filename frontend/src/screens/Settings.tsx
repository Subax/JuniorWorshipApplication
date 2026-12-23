import { useState } from "react";
import { type Me, type TeacherAccount, post } from "../api";
import { Button, Choices, Field, Loaded, Section, useAction, useLoad, useToast } from "../ui";

export function SettingsScreen({ me, onLogout }: { me: Me; onLogout: () => void }) {
  const { busy, run } = useAction();
  return (
    <div className="mx-auto max-w-2xl">
      <Section title={`${me.name}님`}>
        <Button
          tone="plain"
          disabled={busy}
          onClick={() =>
            run(async () => {
              await post("/logout");
              onLogout();
            })
          }
        >
          로그아웃
        </Button>
      </Section>
      {me.role === "admin" && <Teachers />}
    </div>
  );
}

const BLANK = { name: "", login_id: "", password: "", google_email: "", role: "teacher" as "teacher" | "tablet" };

function Teachers() {
  const [load, reload] = useLoad<TeacherAccount[]>("/teachers");
  const [form, setForm] = useState(BLANK);
  const toast = useToast();
  const { busy, run } = useAction();
  const bind = (name: Exclude<keyof typeof BLANK, "role">) => ({
    value: form[name],
    onChange: (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [name]: e.target.value }),
  });
  return (
    <>
      <Section title="계정">
        <Loaded load={load} retry={reload}>
          {(teachers) => (
            <ul className="divide-y divide-line rounded-3xl bg-white px-5">
              {teachers.map((teacher) => (
                <li key={teacher.id} className="flex min-h-14 items-center justify-between gap-3">
                  <b>{teacher.name}</b>
                  <span className="text-sm text-soft">{teacher.role === "tablet" ? "학생용 태블릿" : (teacher.google_email ?? "구글 계정 없음")}</span>
                </li>
              ))}
            </ul>
          )}
        </Loaded>
      </Section>
      <Section title="계정 추가">
        <form
          className="space-y-4 rounded-3xl bg-white p-5"
          onSubmit={(event) => {
            event.preventDefault();
            void run(async () => {
              await post("/teachers", form);
              toast({ text: `${form.name} 계정을 추가했습니다.` });
              setForm(BLANK);
              reload();
            });
          }}
        >
          <Choices
            label="사용할 곳"
            options={[
              { value: "teacher", label: "선생님" },
              { value: "tablet", label: "학생용 태블릿" },
            ]}
            value={form.role}
            onChange={(role) => setForm({ ...form, role })}
          />
          <Field label="이름" required maxLength={40} {...bind("name")} />
          <Field label="아이디" required maxLength={40} autoComplete="off" {...bind("login_id")} />
          <Field
            label="비밀번호"
            hint="10자 이상"
            type="password"
            required
            minLength={10}
            autoComplete="new-password"
            {...bind("password")}
          />
          {form.role === "teacher" && (
            <Field
              label="구글 계정"
              hint="입력하면 드라이브에 올린 사진이 이 이름으로 모입니다."
              type="email"
              {...bind("google_email")}
            />
          )}
          <Button type="submit" disabled={busy}>
            추가하기
          </Button>
        </form>
      </Section>
    </>
  );
}
