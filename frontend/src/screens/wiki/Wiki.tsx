import { type ReactNode, useState } from "react";
import type { Me } from "../../api";
import { Stage } from "../../Stage";
import { CheckScreen } from "./Check";
import { EditScreen, NewPageScreen } from "./Edit";
import { Home } from "./Home";
import { PageScreen } from "./Page";
import { DraftScreen } from "./Review";
import { WrapScreen } from "./Wrap";

const isNumber = (part: string | undefined) => part !== undefined && /^\d+$/.test(part);

/** 주니어 위키. 첫 화면, 페이지, 행사 정리, 초안 확인, 월 1회 점검. */
export function WikiScreen({ me, rest: [first, second], tabs }: { me: Me; rest: string[]; tabs: ReactNode }) {
  // 저장을 실행 취소하면 열어 둔 페이지를 다시 읽는다.
  const [turn, setTurn] = useState(0);
  if (first === "check") return <CheckScreen />;
  if (first === "new") return <NewPageScreen me={me} />;
  if (first === "drafts" && isNumber(second)) return <DraftScreen key={second} id={second!} />;
  if (first === "wrap" && isNumber(second)) return <WrapScreen key={second} eventId={second!} />;
  if (isNumber(first) && second === "edit") return <EditScreen key={first} id={first!} me={me} onUndone={() => setTurn((now) => now + 1)} />;
  if (isNumber(first)) return <PageScreen key={`${first}/${turn}`} id={first!} log={second === "log"} />;
  return (
    <Stage title="문서" tabs={tabs} scrollKey="wiki">
      <Home me={me} />
    </Stage>
  );
}
