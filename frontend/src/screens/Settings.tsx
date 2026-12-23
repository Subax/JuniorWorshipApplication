import { useState } from "react";
import { type Church, type Me, type TeacherAccount, call, post } from "../api";
import { Button, Choices, Field, Loaded, Section, todayInKorea, useAction, useLoad, useToast } from "../ui";

export function SettingsScreen({
  church,
  me,
  kakaoResult,
  onLogout,
}: {
  church: Church;
  me: Me;
  kakaoResult: string;
  onLogout: () => void;
}) {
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
      {church.kakao_login && <KakaoLink result={kakaoResult} />}
      <MyAlerts />
      {me.role === "admin" && <Mottos />}
      {me.role === "admin" && <Teachers />}
    </div>
  );
}

const KAKAO_RESULTS: Record<string, string> = {
  "kakao-taken": "이미 다른 선생님과 연결된 카카오 계정입니다.",
  "kakao-failed": "카카오 연결을 마치지 못했습니다. 다시 시도해 주세요.",
};

function KakaoLink({ result }: { result: string }) {
  const [load, reload] = useLoad<{ linked: boolean }>("/me/kakao");
  const { busy, run } = useAction();
  return (
    <Section title="카카오 로그인">
      <Loaded load={load} retry={reload}>
        {({ linked }) => (
          <div className="space-y-3 rounded-3xl bg-white p-5">
            {!linked && KAKAO_RESULTS[result] && (
              <p role="alert" className="font-semibold text-danger">
                {KAKAO_RESULTS[result]}
              </p>
            )}
            <p>{linked ? "✅ 카카오와 연결되었습니다." : "연결하면 비밀번호 없이 카카오로 들어올 수 있습니다."}</p>
            <Button
              tone="plain"
              disabled={busy}
              onClick={() =>
                run(async () => {
                  if (linked) {
                    await call("DELETE", "/me/kakao");
                    reload();
                  } else {
                    location.assign((await post<{ url: string }>("/me/kakao")).url);
                  }
                })
              }
            >
              {linked ? "연결 끊기" : "💬 카카오 연결하기"}
            </Button>
          </div>
        )}
      </Loaded>
    </Section>
  );
}

function Mottos() {
  const [load, reload] = useLoad<{ year: number; text: string }[]>("/mottos");
  const [year, setYear] = useState(() => `${Number(todayInKorea().slice(0, 4)) + 1}`);
  const [text, setText] = useState("");
  const toast = useToast();
  const { busy, run } = useAction();
  return (
    <Section title="연도별 표어">
      <form
        className="space-y-4 rounded-3xl bg-white p-5"
        onSubmit={(event) => {
          event.preventDefault();
          void run(async () => {
            await call("PUT", `/mottos/${year}`, { text });
            toast({ text: `${year}년 표어를 저장했습니다.` });
            setText("");
            reload();
          });
        }}
      >
        <Loaded load={load} retry={reload}>
          {(mottos) => (
            <ul>
              {mottos.map((motto) => (
                <li key={motto.year}>
                  <b>{motto.year}</b> {motto.text}
                </li>
              ))}
            </ul>
          )}
        </Loaded>
        <Field label="연도" type="number" min={2026} max={2100} required value={year} onChange={(e) => setYear(e.target.value)} />
        <Field
          label="표어"
          hint="해당 연도가 되면 배경이 자동으로 바뀝니다."
          required
          maxLength={60}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <Button type="submit" disabled={busy}>
          저장하기
        </Button>
      </form>
    </Section>
  );
}

function MyAlerts() {
  const [load, reload] = useLoad<{ phone: string | null }>("/me/alerts");
  const [phone, setPhone] = useState("");
  const { busy, run } = useAction();
  const save = (value: string | null) =>
    run(async () => {
      await call("PUT", "/me/alerts", { phone: value });
      reload();
    });
  return (
    <Section title="카톡 알림">
      <Loaded load={load} retry={reload}>
        {(mine) =>
          mine.phone ? (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-3xl bg-white p-5">
              <p>
                🔔 <b className="tabular-nums">{mine.phone}</b> 번호로 순서를 알려 드립니다.
              </p>
              <Button tone="plain" disabled={busy} onClick={() => save(null)}>
                알림 끄기
              </Button>
            </div>
          ) : (
            <form
              className="space-y-4 rounded-3xl bg-white p-5"
              onSubmit={(event) => {
                event.preventDefault();
                void save(phone.replace(/\D/g, ""));
              }}
            >
              <Field
                label="휴대폰 번호"
                hint="알림 발송을 위해 이름과 번호를 발송 업체(솔라피)와 카카오에 전달합니다."
                type="tel"
                autoComplete="tel"
                required
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
              />
              <Button type="submit" disabled={busy}>
                동의하고 알림 받기
              </Button>
            </form>
          )
        }
      </Loaded>
    </Section>
  );
}

const BLANK = { first_sunday: "", name: "", login_id: "", password: "", google_email: "", role: "teacher" as "teacher" | "tablet" };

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
              await post("/teachers", { ...form, first_sunday: form.first_sunday || null });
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
          {form.role === "teacher" && (
            <Field
              label="첫 출석 주일 (신입 선생님)"
              hint="입력하면 웰컴 마니또가 자동으로 연결됩니다."
              type="date"
              {...bind("first_sunday")}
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
