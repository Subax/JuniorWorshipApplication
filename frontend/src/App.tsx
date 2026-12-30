import { useCallback, useEffect, useState } from "react";
import type { Church, Me, MyScreen } from "./api";
import { ApiError, get, isAway } from "./api";
import { Shell } from "./Shell";
import { loadChurch } from "./church";
import { useHashPath } from "./route";
import { applyTextSize, pxOf } from "./screen";
import { FamilyScreen } from "./screens/Family";
import { FirstSteps } from "./screens/FirstSteps";
import { LeaveDialog } from "./screens/LeaveDialog";
import { LoginScreen } from "./screens/Login";
import { TabletScreen } from "./screens/Tablet";
import { TextbookScreen } from "./screens/Textbook";
import { DraftHost } from "./screens/settings/drafts";
import { Failed, Notice, messageOf } from "./ui";

type Session =
  | { state: "checking" }
  | { state: "out" }
  | { state: "failed"; message: string; away: boolean }
  /** screen은 선생님마다 저장한 화면 설정. 태블릿이거나 읽지 못했으면 null. */
  | { state: "in"; me: Me; screen: MyScreen | null };

/** 보호자 화면은 교사 로그인 상태를 묻지 않는다. */
const NEVER = new Promise<Session>(() => undefined);

async function enterAs(): Promise<Session> {
  const me = await get<Me>("/me");
  const screen = me.role === "tablet" ? null : await get<MyScreen>("/me/screen").catch(() => null);
  // 아직 고른 적이 없으면 이 기기에서 쓰던 크기를 그대로 둔다.
  if (screen?.steps.includes("text_size")) applyTextSize(pxOf(screen.text_size));
  return { state: "in", me, screen };
}

export function App() {
  const [church, setChurch] = useState<Church | null>(null);
  const path = useHashPath();
  const [session, setSession] = useState<Session>({ state: "checking" });
  const [leaving, setLeaving] = useState(false);

  const family = path[0] === "family";
  const readChurch = useCallback(async () => setChurch(await loadChurch()), []);
  const check = useCallback(() => {
    readChurch()
      .then(() => (family ? NEVER : enterAs()))
      .then(setSession, (error: unknown) =>
        setSession(
          error instanceof ApiError && error.status === 401
            ? { state: "out" }
            : { state: "failed", message: messageOf(error), away: isAway(error) },
        ),
      );
  }, [family, readChurch]);
  const start = useCallback(() => {
    setSession({ state: "checking" });
    check();
  }, [check]);
  useEffect(start, [start]);

  const [route, token] = path;
  if (route === "family" && token && church) return <FamilyScreen church={church} token={token} />;

  const enter = () => {
    if (route === "login") location.hash = "#/";
    start();
  };
  const goHome = () => {
    location.hash = "#/";
    setLeaving(false);
    start();
  };

  if (session.state === "failed") return <Failed message={session.message} away={session.away} retry={check} />;
  if (session.state === "checking" || !church) return <Notice title="불러오는 중" />;
  if (session.state === "out") return <LoginScreen church={church} kakaoResult={route === "login" ? token : undefined} onLogin={enter} />;

  const { me, screen } = session;
  if (route === "textbook")
    return <TextbookScreen church={church} path={path} exit={me.role === "tablet" ? "#/" : "#/newcomers"} />;
  if (me.role === "tablet")
    return (
      <>
        <TabletScreen church={church} onLeave={me.dedicated ? undefined : () => setLeaving(true)} />
        {leaving && <LeaveDialog onLeft={goHome} onClose={() => setLeaving(false)} />}
      </>
    );
  if (screen && (route === "start" || screen.next_step))
    return (
      <FirstSteps
        me={me}
        screen={screen}
        again={route === "start"}
        onScreen={(next) => setSession({ ...session, screen: next })}
        onDone={() => {
          if (route === "start") location.hash = "#/";
        }}
      />
    );
  return (
    <DraftHost>
      <Shell church={church} me={me} path={path} onLogout={goHome} onTablet={goHome} onChurch={readChurch} />
    </DraftHost>
  );
}
