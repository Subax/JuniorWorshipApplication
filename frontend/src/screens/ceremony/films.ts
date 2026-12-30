import { useEffect, useState } from "react";
import { STYLES, type Style } from "./scenes";

/** 다 받은 영상의 주소. null은 이 기기에서 열 수 없는 영상이라 정지 그림을 쓴다. */
export type Films = Record<string, string | null | undefined>;
const kept = new Map<string, Promise<string | null>>();

const playable = () => document.createElement("video").canPlayType('video/mp4; codecs="avc1.640028"') !== "";
export const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/** 시상식 도중에 멈추지 않도록 영상을 끝까지 받아 둔다. 창을 닫았다가 다시 열어도 받은 것을 쓴다. */
function download(file: string, onPart: (share: number) => void): Promise<string | null> {
  const old = kept.get(file);
  if (old) return old;
  const work = (async () => {
    const answer = await fetch(`/ceremony/${file}.mp4`);
    if (!answer.ok || !answer.body) throw new Error(file);
    const whole = Number(answer.headers.get("content-length")) || 0;
    const parts: Uint8Array<ArrayBuffer>[] = [];
    let got = 0;
    for (const reader = answer.body.getReader(); ; ) {
      const { done, value } = await reader.read();
      if (done) break;
      parts.push(value);
      got += value.length;
      if (whole) onPart(got / whole);
    }
    return URL.createObjectURL(new Blob(parts, { type: answer.headers.get("content-type") ?? "video/mp4" }));
  })().catch(() => {
    kept.delete(file); // 다음에 다시 시도한다.
    return null;
  });
  kept.set(file, work);
  return work;
}

/** 여는 영상부터 차례로 받는다. progress는 시작에 필요한 두 편을 얼마나 받았는지 0~1로 나타낸다. */
export function useFilms(style: Style): { films: Films; progress: number; ready: boolean } {
  const files = [...new Set(Object.values(STYLES[style].clips))];
  const [films, setFilms] = useState<Films>({});
  const [parts, setParts] = useState<Record<string, number>>({});
  useEffect(() => {
    let gone = false;
    void (async () => {
      const usable = playable() && !still();
      for (const file of files) {
        const url = usable ? await download(file, (share) => gone || setParts((now) => ({ ...now, [file]: share }))) : null;
        if (gone) return;
        setFilms((now) => ({ ...now, [file]: url }));
      }
    })();
    return () => {
      gone = true;
    };
    // files는 style로 정해진다.
  }, [style]);
  const first = files.slice(0, 2);
  const progress = first.reduce((sum, file) => sum + (films[file] !== undefined ? 1 : (parts[file] ?? 0)), 0) / first.length;
  return { films, progress, ready: first.every((file) => films[file] !== undefined) };
}
