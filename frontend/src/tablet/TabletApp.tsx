import { useCallback, useEffect, useState } from "react";
import { ApiError, type Church, type Me, SIGNED_OUT, get, isAway } from "../api";
import { loadChurch } from "../church";
import { Meadow } from "../kids";
import { Curtain, Loading, Together, useHoldPictures, useTurn } from "../loading";
import { useHashPath } from "../route";
import { TabletScreen } from "../screens/Tablet";
import { TextbookScreen } from "../screens/Textbook";
import { CheckTablet } from "../screens/events/CheckTablet";
import { Failed, messageOf } from "../ui";
import { RegisterScreen } from "./Register";

type Link = { state: "checking" } | { state: "failed"; message: string; away: boolean } | { state: "unregistered" } | { state: "registered" };

/** 교회에 두는 태블릿의 웹앱. 등록한 기기만 쓸 수 있고, 연결이 해제되면 등록 화면으로 돌아간다. */
export const TabletApp = () => (
  <Together app>
    <Curtain app>
      <Screens />
    </Curtain>
  </Together>
);

function Screens() {
  const path = useHashPath();
  const [church, setChurch] = useState<Church | null>(null);
  const [link, setLink] = useState<Link>({ state: "checking" });
  useTurn(link.state);
  useHoldPictures([church?.logo, church?.backgrounds.tablet?.url]);

  const readChurch = useCallback(async () => {
    const found = await loadChurch();
    document.title = `${found.ministry} 태블릿`;
    setChurch(found);
  }, []);
  const check = useCallback(async () => {
    try {
      await readChurch();
      const me = await get<Me>("/me");
      setLink({ state: me.dedicated ? "registered" : "unregistered" });
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 401)) setLink({ state: "failed", message: messageOf(error), away: isAway(error) });
    }
  }, [readChurch]);

  useEffect(() => {
    const revoked = () => {
      location.hash = "#/";
      setLink({ state: "unregistered" });
    };
    addEventListener(SIGNED_OUT, revoked);
    void check();
    return () => removeEventListener(SIGNED_OUT, revoked);
  }, [check]);

  useEffect(() => {
    if (link.state !== "registered") return;
    // 화면이 다시 켜질 때 연결을 확인하고, 그사이 바뀐 배경과 기능을 읽는다. 와이파이가 잠깐 끊긴 것은 넘어간다.
    const woke = () =>
      document.visibilityState === "visible" && void Promise.all([get("/me"), readChurch()]).catch(() => undefined);
    document.addEventListener("visibilitychange", woke);
    return () => document.removeEventListener("visibilitychange", woke);
  }, [link, readChurch]);

  if (link.state === "failed")
    return (
      <Meadow title="">
        <Failed message={link.message} away={link.away} retry={check} />
      </Meadow>
    );
  if (link.state === "checking" || !church) return <Loading />;
  if (link.state === "unregistered") return <RegisterScreen church={church} onRegistered={check} />;
  if (path[0] === "check") return <CheckTablet path={path.slice(1)} dedicated />;
  return path[0] === "textbook" ? <TextbookScreen church={church} path={path} exit="#/" tablet={{ dedicated: true }} /> : <TabletScreen church={church} />;
}
