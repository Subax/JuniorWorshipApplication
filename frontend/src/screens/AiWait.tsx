import { useEffect, useState } from "react";

/** 서버는 이 시간 동안 답이 없으면 한 번 더 요청한다. app/ai.py의 TIMEOUT_SECONDS와 같다. */
const FIRST_TRY_MS = 45_000;

/** AI의 답을 기다리는 동안의 안내. 기다릴 때만 그린다. */
export function AiWait() {
  const [late, setLate] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setLate(true), FIRST_TRY_MS);
    return () => clearTimeout(timer);
  }, []);
  return late ? "답이 늦어 한 번 더 요청했습니다. 길어도 1분 안에 결과를 알려 드립니다." : "1분 넘게 걸릴 수 있습니다. 이 화면을 열어 두세요.";
}
