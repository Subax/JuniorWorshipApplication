import { type ReactNode, useState } from "react";
import { type Church, post } from "../api";
import { backdropStyle } from "../church";
import { Emblem, Icon } from "../icons";
import { Button, Field, messageOf } from "../ui";
import { NewDevice } from "./NewDevice";

const KAKAO_PROBLEMS: Record<string, string> = {
  unlinked: "연결된 선생님 계정이 없습니다. 아이디로 로그인한 뒤 설정에서 카카오를 연결해 주세요.",
  failed: "카카오 로그인을 마치지 못했습니다. 다시 시도해 주세요.",
};

interface LoginProps {
  church: Church;
  kakaoResult: string | undefined;
  onLogin: () => void;
}

export function LoginScreen({ church, kakaoResult, onLogin }: LoginProps) {
  const picture = church.backgrounds.login;
  return (
    <main
      className={`flex min-h-dvh flex-col justify-center px-5 py-10 ${picture ? "" : "light-kids"}`}
      style={picture ? backdropStyle(picture) : undefined}
    >
      <div className="card mx-auto w-full max-w-sm space-y-5 p-7">
        <div>
          <Emblem logo={church.logo} className="mb-3 size-10" />
          <p className="font-semibold text-soft">{church.name}</p>
          <h1 className="text-3xl font-bold tracking-tight">{church.ministry}</h1>
        </div>
        {/* 카카오로 본인을 확인한 뒤에도 처음 쓰는 기기이면 확인 번호를 묻는다. */}
        <LoginForm firstProblem={KAKAO_PROBLEMS[kakaoResult ?? ""]} codeNeeded={kakaoResult === "code"} onLogin={onLogin}>
          {church.kakao_login && (
            <a
              href="/api/kakao/start"
              className="press flex min-h-11.5 items-center justify-center gap-2 rounded-xl bg-[#FEE500] px-5 font-semibold text-black/85"
            >
              <Icon name="message-circle" className="size-5" />
              카카오 로그인
            </a>
          )}
        </LoginForm>
      </div>
    </main>
  );
}

/** shared는 학생이 쓰는 기기. 브라우저에 저장된 비밀번호를 자동으로 채우지 않게 한다. */
export function LoginForm({
  firstProblem,
  codeNeeded = false,
  shared = false,
  onLogin,
  children,
}: {
  firstProblem?: string;
  codeNeeded?: boolean;
  shared?: boolean;
  onLogin: () => void;
  children?: ReactNode;
}) {
  const [asking, setAsking] = useState(codeNeeded);
  const [loginId, setLoginId] = useState("");
  const [password, setPassword] = useState("");
  /** 아이디를 고치러 돌아와도 받은 번호를 다시 묻지 않도록 여기에 둔다. */
  const [code, setCode] = useState("");
  const [problem, setProblem] = useState<string | null>(firstProblem ?? null);
  const [busy, setBusy] = useState(false);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    try {
      const { code_needed } = await post<{ code_needed: boolean }>("/login", { login_id: loginId.trim(), password });
      if (!code_needed) return onLogin();
      setPassword("");
      setProblem(null);
      setBusy(false);
      setAsking(true);
    } catch (error) {
      setProblem(messageOf(error));
      setBusy(false);
    }
  };

  if (asking) return <NewDevice loginId={loginId.trim()} code={code} onCode={setCode} onLogin={onLogin} onBack={() => setAsking(false)} />;
  return (
    <form onSubmit={submit} className="space-y-5">
      <Field
        label="아이디"
        autoComplete={shared ? "off" : "username"}
        // 휴대폰이 첫 글자를 대문자로 바꾸거나 낱말로 고치지 않게 한다.
        autoCapitalize="none"
        autoCorrect="off"
        spellCheck={false}
        required
        value={loginId}
        onChange={(e) => setLoginId(e.target.value)}
      />
      <Field
        label="비밀번호"
        type="password"
        autoComplete={shared ? "new-password" : "current-password"}
        // 확인 번호에서 돌아오면 아이디는 남아 있으므로 비밀번호만 다시 입력한다.
        autoFocus={loginId !== ""}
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
        로그인
      </Button>
      {children}
    </form>
  );
}
