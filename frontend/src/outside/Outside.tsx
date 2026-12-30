import { useCallback, useEffect, useState } from "react";
import { type Church, isAway } from "../api";
import { loadChurch } from "../church";
import { Curtain, Loading, Together } from "../loading";
import { useHashPath } from "../route";
import { useWidth } from "../screen";
import { FamilyScreen } from "../screens/Family";
import { ManuscriptScreen } from "../screens/Manuscript";
import { Failed, Notice, ToastHost, messageOf } from "../ui";
import { BankLink } from "./BankLink";
import { MyOrder } from "./MyOrder";
import { OrderForm } from "./OrderForm";

/** 로그인 없이 교회 밖에서 여는 화면. 선생님 화면의 코드를 여기에서 부르지 않는다. */
export function Outside() {
  const [route, key, step] = useHashPath();
  const { phone } = useWidth();
  const [church, setChurch] = useState<Church | null>(null);
  const [failure, setFailure] = useState<{ message: string; away: boolean } | null>(null);
  const read = useCallback(() => {
    loadChurch().then(
      (found) => {
        setChurch(found);
        setFailure(null);
      },
      (error: unknown) => setFailure({ message: messageOf(error), away: isAway(error) }),
    );
  }, []);
  useEffect(read, [read]);

  const screen = () => {
    if (failure) return <Failed {...failure} retry={read} />;
    if (!church) return <Loading />;
    if (route === "bank") return <BankLink church={church} />;
    if (key && route === "family") return <FamilyScreen church={church} token={key} />;
    if (key && route === "manuscript") return <ManuscriptScreen church={church} token={key} />;
    if (key && route === "order") return <OrderForm key={key} church={church} token={key} step={Number(step) || 1} />;
    if (key && route === "my-order") return <MyOrder key={key} church={church} receipt={key} />;
    return <Notice icon="link" title="링크의 주소가 완전하지 않습니다. 받은 링크를 다시 눌러 주세요." />;
  };
  return (
    <div data-phone={phone || undefined}>
      {/* 다른 신청을 열면 앞 신청의 '실행 취소'가 남아 버튼을 가리지 않는다. */}
      <ToastHost key={`${route}/${key}`}>
        <Together app>
          <Curtain app>{screen()}</Curtain>
        </Together>
      </ToastHost>
    </div>
  );
}
