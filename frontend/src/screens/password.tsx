import { useState } from "react";
import { type Me, call, post } from "../api";
import { Button, Field, Problem, useAttempt } from "../ui";

/** 새 비밀번호를 정하는 칸. 잘못 입력해 잠기지 않도록 입력한 글자를 볼 수 있다. */
export function NewPasswordField({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  const [shown, setShown] = useState(false);
  return (
    <div>
      <Field
        label="새 비밀번호"
        hint="10자 이상. 아이디나 1234처럼 추측하기 쉬운 비밀번호는 쓸 수 없습니다."
        type={shown ? "text" : "password"}
        autoComplete="new-password"
        autoCapitalize="none"
        spellCheck={false}
        minLength={10}
        required
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
      <label className="mt-1 inline-flex min-h-11 items-center gap-2.5 pr-3">
        <input type="checkbox" className="size-6 shrink-0 accent-button" checked={shown} onChange={(event) => setShown(event.target.checked)} />
        비밀번호 보기
      </label>
    </div>
  );
}

/** 관리자가 정해 준 임시 비밀번호로 처음 로그인했을 때. 새로 정하기 전에는 다른 화면이 열리지 않는다. */
export function ReplacePassword({ me, onDone, onLogout }: { me: Me; onDone: () => void; onLogout: () => void }) {
  const [password, setPassword] = useState("");
  const { busy, problem, submit } = useAttempt();
  return (
    <main className="light flex min-h-dvh flex-col justify-center px-5 py-10">
      <form
        className="card mx-auto w-full max-w-md space-y-5 p-7 phone:p-5"
        onSubmit={submit(async () => {
          await call("PUT", "/me/password", { password });
          onDone();
        })}
      >
        <div>
          <p className="font-semibold text-soft">{me.name} 선생님</p>
          <h1 className="text-2xl font-bold tracking-tight">내 비밀번호를 정해 주세요</h1>
          <p className="mt-2">지금 비밀번호는 관리자가 만든 임시 비밀번호입니다. 새로 정하면 바로 시작합니다.</p>
        </div>
        <NewPasswordField value={password} onChange={setPassword} />
        <Problem>{problem}</Problem>
        <Button type="submit" disabled={busy} className="w-full">
          저장
        </Button>
        <Button tone="text" className="w-full" onClick={() => void post("/logout").then(onLogout)}>
          로그아웃
        </Button>
      </form>
    </main>
  );
}
