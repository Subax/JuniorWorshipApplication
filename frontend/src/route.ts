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
