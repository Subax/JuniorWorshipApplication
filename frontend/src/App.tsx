import { useEffect, useState } from "react";
import type { Church, Me } from "./api";
import { ApiError, get } from "./api";
import { Shell } from "./Shell";
import { loadChurch } from "./church";
import { useHashPath } from "./route";
import { FamilyScreen } from "./screens/Family";
import { LeaveDialog } from "./screens/LeaveDialog";
import { LoginScreen } from "./screens/Login";
import { TabletScreen } from "./screens/Tablet";
import { TextbookScreen } from "./screens/Textbook";
import { Button, Notice, messageOf } from "./ui";

type Session = { state: "checking" } | { state: "out" } | { state: "failed"; message: string } | { state: "in"; me: Me };

/** 보호자 화면은 교사 로그인 상태를 묻지 않는다. */
const NEVER = new Promise<Me>(() => undefined);

export function App() {
  const [church, setChurch] = useState<Church | null>(null);
  const path = useHashPath();
  const [session, setSession] = useState<Session>({ state: "checking" });
  const [leaving, setLeaving] = useState(false);

  const family = path[0] === "family";
  const check = () => {
    setSession({ state: "checking" });
    loadChurch()
      .then((found) => {
        setChurch(found);
        return family ? NEVER : get<Me>("/me");
      })
      .then(
        (me) => setSession({ state: "in", me }),
        (error: unknown) =>
          setSession(
            error instanceof ApiError && error.status === 401
              ? { state: "out" }
              : { state: "failed", message: messageOf(error) },
          ),
      );
  };
  useEffect(check, [family]);

  const [route, token] = path;
  if (route === "family" && token && church) return <FamilyScreen church={church} token={token} />;

  const enter = () => {
    if (route === "login") location.hash = "#/";
    check();
  };
  const goHome = () => {
    location.hash = "#/";
    setLeaving(false);
    check();
  };

  if (session.state === "failed")
    return (
      <Notice icon="triangle-alert" title={session.message}>
        <Button onClick={check}>다시 시도</Button>
      </Notice>
    );
  if (session.state === "checking" || !church) return <Notice title="불러오는 중" />;
  if (session.state === "out") return <LoginScreen church={church} kakaoResult={route === "login" ? token : undefined} onLogin={enter} />;

  const { me } = session;
  if (route === "textbook")
    return <TextbookScreen church={church} path={path} exit={me.role === "tablet" ? "#/" : "#/newcomers"} />;
  if (me.role === "tablet")
    return (
      <>
        <TabletScreen church={church} onLeave={me.dedicated ? undefined : () => setLeaving(true)} />
        {leaving && <LeaveDialog onLeft={goHome} onClose={() => setLeaving(false)} />}
      </>
    );
  return <Shell church={church} me={me} path={path} onLogout={goHome} onTablet={goHome} />;
}
