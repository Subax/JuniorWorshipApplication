import { useState } from "react";
import { type Church, post } from "../api";
import { Button, Field, messageOf } from "../ui";

const KAKAO_PROBLEMS: Record<string, string> = {
  unlinked: "연결된 선생님 계정이 없습니다. 아이디로 들어온 뒤 설정에서 카카오를 연결해 주세요.",
  failed: "카카오 로그인을 마치지 못했습니다. 다시 시도해 주세요.",
};

export function LoginScreen({ church, kakaoResult, onLogin }: { church: Church; kakaoResult: string | undefined; onLogin: () => void }) {
  const [loginId, setLoginId] = useState("");
  const [password, setPassword] = useState("");
  const [problem, setProblem] = useState<string | null>(KAKAO_PROBLEMS[kakaoResult ?? ""] ?? null);
  const [busy, setBusy] = useState(false);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    try {
      await post("/login", { login_id: loginId.trim(), password });
      onLogin();
    } catch (error) {
      setProblem(messageOf(error));
      setBusy(false);
    }
  };

  return (
    <main className="flex min-h-dvh flex-col justify-center bg-main px-5 py-10">
      <form onSubmit={submit} className="mx-auto w-full max-w-sm space-y-5 rounded-3xl bg-white p-6">
        <div>
          <p className="font-semibold text-soft">{church.name}</p>
          <h1 className="text-3xl font-extrabold">{church.ministry} 👋</h1>
        </div>
        <Field label="아이디" autoComplete="username" required value={loginId} onChange={(e) => setLoginId(e.target.value)} />
        <Field
          label="비밀번호"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        {problem && (
          <p role="alert" className="font-semibold text-danger">
            {problem}
          </p>
        )}
        <Button type="submit" disabled={busy} className="w-full">
          들어가기
        </Button>
        {church.kakao_login && (
          <a
            href="/api/kakao/start"
            className="flex min-h-12 items-center justify-center rounded-xl bg-[#FEE500] px-5 font-semibold text-black/85"
          >
            💬 카카오 로그인
          </a>
        )}
      </form>
    </main>
  );
}
