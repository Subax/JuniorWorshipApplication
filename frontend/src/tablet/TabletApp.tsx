import { useCallback, useEffect, useState } from "react";
import { ApiError, type Church, type Me, SIGNED_OUT, get } from "../api";
import { loadChurch } from "../church";
import { Meadow } from "../kids";
import { useHashPath } from "../route";
import { TabletScreen } from "../screens/Tablet";
import { TextbookScreen } from "../screens/Textbook";
import { Button, Notice, messageOf } from "../ui";
import { RegisterScreen } from "./Register";

type Link = { state: "checking" } | { state: "failed"; message: string } | { state: "unregistered" } | { state: "registered" };

/** 교회에 두는 태블릿의 웹앱. 등록한 기기만 쓸 수 있고, 연결이 해제되면 등록 화면으로 돌아간다. */
export function TabletApp() {
  const path = useHashPath();
  const [church, setChurch] = useState<Church | null>(null);
  const [link, setLink] = useState<Link>({ state: "checking" });

  const check = useCallback(async () => {
    try {
      const found = await loadChurch();
      document.title = `${found.ministry} 태블릿`;
      setChurch(found);
      const me = await get<Me>("/me");
      setLink({ state: me.dedicated ? "registered" : "unregistered" });
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 401)) setLink({ state: "failed", message: messageOf(error) });
    }
  }, []);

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
    // 화면이 다시 켜질 때 연결을 확인한다. 설정의 '마지막 사용'도 이때 바뀐다. 와이파이가 잠깐 끊긴 것은 넘어간다.
    const woke = () => document.visibilityState === "visible" && void get("/me").catch(() => undefined);
    document.addEventListener("visibilitychange", woke);
    return () => document.removeEventListener("visibilitychange", woke);
  }, [link]);

  if (link.state === "failed")
    return (
      <Meadow title="">
        <Notice icon="triangle-alert" title={link.message}>
          <Button onClick={() => void check()}>다시 시도</Button>
        </Notice>
      </Meadow>
    );
  if (link.state === "checking" || !church)
    return (
      <Meadow title="">
        <Notice title="불러오는 중" />
      </Meadow>
    );
  if (link.state === "unregistered") return <RegisterScreen church={church} onRegistered={check} />;
  return path[0] === "textbook" ? <TextbookScreen church={church} path={path} exit="#/" /> : <TabletScreen church={church} />;
}
