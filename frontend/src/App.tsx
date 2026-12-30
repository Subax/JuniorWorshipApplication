import { useCallback, useEffect, useState } from "react";
import type { Church, Me, MyScreen } from "./api";
import { ApiError, get, isAway } from "./api";
import { Shell } from "./Shell";
import { loadChurch } from "./church";
import { Curtain, Loading, Together, useHoldPictures, useTurn } from "./loading";
import { Closed, Modules } from "./modules";
import { useHashPath } from "./route";
import { applyTextSize, pxOf } from "./screen";
import { FirstSteps } from "./screens/FirstSteps";
import { LeaveDialog } from "./screens/LeaveDialog";
import { LoginScreen } from "./screens/Login";
import { ReplacePassword } from "./screens/password";
import { TabletScreen } from "./screens/Tablet";
import { TextbookScreen } from "./screens/Textbook";
import { CheckTablet } from "./screens/events/CheckTablet";
import { DraftHost } from "./screens/settings/drafts";
import { Failed, messageOf } from "./ui";

type Session =
  | { state: "checking" }
  | { state: "out" }
  | { state: "failed"; message: string; away: boolean }
  /** screen은 선생님마다 저장한 화면 설정. 태블릿이거나 읽지 못했으면 null. */
  | { state: "in"; me: Me; screen: MyScreen | null };

async function enterAs(): Promise<Session> {
  const me = await get<Me>("/me");
  const screen = me.role === "tablet" || me.password_temporary ? null : await get<MyScreen>("/me/screen").catch(() => null);
  // 아직 고른 적이 없으면 이 기기에서 쓰던 크기를 그대로 둔다.
  if (screen?.steps.includes("text_size")) applyTextSize(pxOf(screen.text_size));
  return { state: "in", me, screen };
}

/** 메뉴와 배경, 첫 화면의 내용을 모두 받은 뒤에 한꺼번에 보여 준다. */
export const App = () => (
  <Together app>
    <Curtain app>
      <Screens />
    </Curtain>
  </Together>
);

function Screens() {
  const [church, setChurch] = useState<Church | null>(null);
  const path = useHashPath();
  const [session, setSession] = useState<Session>({ state: "checking" });
  const [leaving, setLeaving] = useState(false);
  useTurn(session.state);

  const readChurch = useCallback(async () => setChurch(await loadChurch()), []);
  const check = useCallback(() => {
    readChurch()
      .then(enterAs)
      .then(setSession, (error: unknown) =>
        setSession(
          error instanceof ApiError && error.status === 401
            ? { state: "out" }
            : { state: "failed", message: messageOf(error), away: isAway(error) },
        ),
      );
  }, [readChurch]);
  const start = useCallback(() => {
    setSession({ state: "checking" });
    check();
  }, [check]);
  useEffect(start, [start]);

  const [route, token] = path;
  const place = session.state === "out" ? "login" : session.state !== "in" ? null : session.me.role === "tablet" ? "tablet" : route ? null : "home";
  useHoldPictures([church?.logo, place && church?.backgrounds[place]?.url]);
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
  if (session.state === "checking" || !church) return <Loading />;
  if (session.state === "out") return <LoginScreen church={church} kakaoResult={route === "login" ? token : undefined} onLogin={enter} />;

  const { me, screen } = session;
  if (me.password_temporary) return <ReplacePassword me={me} onDone={start} onLogout={goHome} />;
  if (route === "textbook")
    return me.role === "tablet" ? (
      <TextbookScreen church={church} path={path} exit="#/" tablet={me} />
    ) : (
      <TextbookScreen church={church} path={path} exit="#/newcomers" />
    );
  if (me.role === "tablet" && route === "check") return <CheckTablet path={path.slice(1)} dedicated={me.dedicated} />;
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
    // 기능과 화면의 이름이 같은 것(위키, 안전 카드 등)은 화면을 숨기면 다른 화면 안의 조각도 나오지 않는다.
    <Modules value={church.modules.filter((name) => !me.closed.includes(name))}>
      <Closed value={me.closed}>
        <DraftHost>
          <Together>
            <Shell church={church} me={me} path={path} onLogout={goHome} onTablet={goHome} onChurch={readChurch} />
          </Together>
        </DraftHost>
      </Closed>
    </Modules>
  );
}
