import { useEffect, useState } from "react";
import { post } from "../api";
import { Actions, Button, Dialog, Field, messageOf } from "../ui";
import { LoginForm } from "./Login";

/** 비밀번호를 떠올리는 동안 아이 손에 남지 않도록 짧게 연다. */
const IDLE_MS = 20_000;

/** 태블릿 화면에서 선생님 화면으로 돌아가는 창. */
export function LeaveDialog({ onLeft, onClose }: { onLeft: () => void; onClose: () => void }) {
  const [other, setOther] = useState(false);
  const [password, setPassword] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let timer = setTimeout(onClose, IDLE_MS);
    const restart = () => {
      clearTimeout(timer);
      timer = setTimeout(onClose, IDLE_MS);
    };
    addEventListener("pointerdown", restart);
    addEventListener("input", restart);
    return () => {
      clearTimeout(timer);
      removeEventListener("pointerdown", restart);
      removeEventListener("input", restart);
    };
  }, [onClose]);

  const leave = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    try {
      await post("/student-screen/leave", { password });
      onLeft();
    } catch (error) {
      setProblem(messageOf(error));
      setPassword("");
      setBusy(false);
    }
  };

  if (other)
    return (
      <Dialog key="other" title="다른 선생님 로그인" onClose={onClose}>
        <LoginForm shared onLogin={onLeft} />
        <Button tone="text" icon="arrow-left" className="mt-3 w-full" onClick={() => setOther(false)}>
          화면을 연 선생님
        </Button>
      </Dialog>
    );
  return (
    <Dialog title="선생님 비밀번호" onClose={onClose}>
      <form onSubmit={leave}>
        <p className="mb-4">이 화면을 연 선생님의 비밀번호로 업무 화면이 열립니다.</p>
        {/* 아이들이 쓰는 기기라서 저장된 비밀번호를 자동으로 채우지 않게 한다. */}
        <Field
          label="비밀번호"
          type="password"
          autoComplete="new-password"
          autoFocus
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        {problem && (
          <p role="alert" className="mt-3 font-semibold text-danger">
            {problem}
          </p>
        )}
        <Button tone="text" className="mt-3 -ml-3" onClick={() => setOther(true)}>
          다른 선생님
        </Button>
        <Actions>
          <Button tone="plain" onClick={onClose}>
            취소
          </Button>
          <Button type="submit" disabled={busy}>
            확인
          </Button>
        </Actions>
      </form>
    </Dialog>
  );
}
