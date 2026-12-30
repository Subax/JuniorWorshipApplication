import { useState } from "react";
import { type Church, post } from "../api";
import { Meadow } from "../kids";
import { Button, messageOf } from "../ui";

const DIGITS = 8;

export function RegisterScreen({ church, onRegistered }: { church: Church; onRegistered: () => Promise<void> }) {
  const [code, setCode] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const register = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    try {
      await post("/devices/register", { code });
      await onRegistered();
    } catch (error) {
      setProblem(messageOf(error));
      setCode("");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Meadow title={church.ministry} church={church}>
      <form
        onSubmit={register}
        className="m-auto w-[calc(100%-2.5rem)] max-w-136 rounded-[2.25rem] bg-white px-6 py-8 text-center shadow-kids sm:rounded-[3rem] sm:p-12"
      >
        <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">태블릿 등록</h1>
        <p className="mt-3 text-lg text-soft">등록 번호는 관리자 선생님이 설정의 '선생님과 권한'에서 만듭니다.</p>
        <label className="mt-7 block text-lg font-semibold">
          등록 번호 여덟 자리
          <input
            inputMode="numeric"
            autoComplete="off"
            autoFocus
            required
            value={code}
            onChange={(e) => {
              setProblem(null);
              setCode(e.target.value.replace(/\D/g, "").slice(0, DIGITS));
            }}
            className="field mt-2 min-h-18 rounded-2xl text-center text-3xl font-bold tracking-[0.16em] tabular-nums sm:text-[2.5rem]"
          />
        </label>
        {problem && (
          <p role="alert" className="mt-4 text-lg font-semibold text-danger">
            {problem}
          </p>
        )}
        <Button type="submit" disabled={busy || code.length < DIGITS} className="mt-6 min-h-16 w-full rounded-2xl text-xl">
          기기 등록
        </Button>
      </form>
    </Meadow>
  );
}
