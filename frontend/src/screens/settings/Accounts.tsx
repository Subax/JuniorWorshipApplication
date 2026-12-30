import { useState } from "react";
import { type TeacherAccount, post } from "../../api";
import { Button, Field, Loaded, Section, useAction, useLoad, useToast } from "../../ui";

const BLANK = { first_sunday: "", name: "", login_id: "", password: "", google_email: "" };

export function AccountsScreen() {
  const [load, reload] = useLoad<TeacherAccount[]>("/teachers");
  const [form, setForm] = useState(BLANK);
  const toast = useToast();
  const { busy, run } = useAction();
  const bind = (name: keyof typeof BLANK) => ({
    value: form[name],
    onChange: (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [name]: e.target.value }),
  });
  return (
    <div className="mx-auto w-full max-w-160">
      <Section title="선생님 계정" icon="key-round">
        <Loaded load={load} retry={reload}>
          {(teachers) => (
            <ul className="divide-y divide-line border-t border-line">
              {teachers
                .filter((teacher) => teacher.role !== "tablet")
                .map((teacher) => (
                  <li key={teacher.id} className="flex min-h-14 flex-wrap items-center justify-between gap-x-3 py-2">
                    <span>
                      <b>{teacher.name}</b>
                      {teacher.role === "admin" && <span className="ml-2 text-soft">관리자</span>}
                    </span>
                    <span className="text-soft">{teacher.google_email ?? "구글 계정 없음"}</span>
                  </li>
                ))}
            </ul>
          )}
        </Loaded>
      </Section>
      <Section title="계정 추가">
        <form
          className="card space-y-4 p-6 phone:p-5"
          onSubmit={(event) => {
            event.preventDefault();
            void run(async () => {
              await post("/teachers", { ...form, role: "teacher", first_sunday: form.first_sunday || null });
              await reload();
              toast({ text: `${form.name} 계정을 추가했습니다.` });
              setForm(BLANK);
            });
          }}
        >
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
          <Field
            label="구글 계정"
            hint="입력하면 드라이브에 올린 사진이 이 이름으로 모입니다."
            type="email"
            {...bind("google_email")}
          />
          <Field
            label="첫 출석 주일 (신입 선생님)"
            hint="입력하면 웰컴 마니또가 자동으로 연결됩니다."
            type="date"
            {...bind("first_sunday")}
          />
          <Button type="submit" icon="plus" disabled={busy}>
            계정 추가
          </Button>
        </form>
      </Section>
    </div>
  );
}
