import { useState } from "react";
import { post } from "../api";
import { Button, Problem, messageOf } from "../ui";

const DIGITS = 8;

interface NewDeviceProps {
  /** 카카오로 본인을 확인했으면 비어 있다. */
  loginId: string;
  code: string;
  onCode: (code: string) => void;
  onLogin: () => void;
  onBack: () => void;
}

/** 처음 로그인하는 기기에서 확인 번호를 묻는다. 비밀번호가 맞았는지는 아직 모르므로 다시 입력하는 길을 함께 둔다. */
export function NewDevice({ loginId, code, onCode, onLogin, onBack }: NewDeviceProps) {
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const confirm = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    try {
      await post("/login/code", { code });
      onLogin();
    } catch (error) {
      setProblem(messageOf(error));
      setBusy(false);
    }
  };

  return (
    <form onSubmit={confirm} className="space-y-5">
      <div>
        <h2 className="text-xl font-bold tracking-tight">처음 로그인하는 기기입니다</h2>
        <p className="mt-1">확인 번호를 한 번 입력하면 다음부터는 묻지 않습니다.</p>
      </div>
      {loginId && (
        <div className="rounded-2xl bg-paper p-4">
          <p>
            아이디 <b className="ml-1">{loginId}</b>
          </p>
          <p className="mt-1 leading-snug text-soft">아이디나 비밀번호를 잘못 눌러도 이 화면이 나옵니다.</p>
          <Button tone="plain" icon="arrow-left" className="mt-3 w-full" onClick={onBack}>
            비밀번호 다시 입력
          </Button>
        </div>
      )}
      <label className="block">
        <span className="font-semibold">확인 번호 여덟 자리</span>
        <input
          inputMode="numeric"
          autoComplete="one-time-code"
          autoFocus
          required
          value={code}
          // 남아 있는 번호가 틀렸으면 지우지 않고 바로 새 번호를 입력한다.
          onFocus={(event) => event.target.select()}
          onChange={(event) => {
            setProblem(null);
            onCode(event.target.value.replace(/\D/g, "").slice(0, DIGITS));
          }}
          className="field mt-1 min-h-14 text-center text-2xl font-bold tracking-[0.14em] tabular-nums"
        />
      </label>
      <Problem>{problem}</Problem>
      <Button type="submit" disabled={busy || code.length < DIGITS} className="w-full">
        확인
      </Button>
      <div className="border-t border-line pt-4">
        <h3 className="font-semibold">확인 번호 받는 방법</h3>
        <ul className="mt-1 list-disc space-y-1 pl-5 text-soft">
          <li>이미 로그인한 기기가 있으면 '내 설정'의 '내 기기'에서 만듭니다.</li>
          <li>없으면 관리자 선생님에게 전화로 부탁합니다.</li>
        </ul>
        {!loginId && (
          <Button tone="text" icon="arrow-left" className="mt-2 -ml-3" onClick={onBack}>
            아이디로 로그인
          </Button>
        )}
      </div>
    </form>
  );
}
