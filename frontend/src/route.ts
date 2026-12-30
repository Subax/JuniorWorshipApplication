import { useEffect, useState } from "react";

const read = () => location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);

/** 주소의 # 뒤를 나눈 값. "#/children/3"은 ["children", "3"]이다. */
export function useHashPath(): string[] {
  const [path, setPath] = useState(read);
  useEffect(() => {
    const update = () => {
      setPath(read());
      scrollTo(0, 0);
    };
    addEventListener("hashchange", update);
    return () => removeEventListener("hashchange", update);
  }, []);
  return path;
}

/** 로그인 없이 교회 밖에서 여는 화면: 자녀 앨범, 신청, 신청 확인, 입금 알림 휴대폰. */
export const isOutside = () => /^#\/(family|order|my-order|bank|manuscript)(\/|$)/.test(location.hash);
