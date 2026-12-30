import { useEffect, useRef, useState } from "react";
import type { Church } from "../../api";
import { Icon } from "../../icons";
import { Actions, Button, Dialog } from "../../ui";
import { useFilms } from "./films";
import { Music } from "./music";
import { type Prize, STYLES, type Style, keepTaste, posterOf, readTaste, scenesOf } from "./scenes";
import { Show } from "./Show";

/** 시상식. 먼저 영상을 고르고, 시작하면 화면 전체에서 진행한다. */
export function Ceremony({ prizes, church, month, onClose }: { prizes: Prize[]; church: Church; month: string; onClose: () => void }) {
  const [taste, setTaste] = useState(readTaste);
  const [started, setStarted] = useState(false);
  const { films, progress, ready } = useFilms(taste.style);
  const music = useRef<Music>(null);
  music.current ??= new Music(taste.sound);

  useEffect(() => () => music.current?.close(), []);
  useEffect(() => {
    void music.current?.prepare(taste.style);
  }, [taste.style]);

  const change = (next: Partial<typeof taste>) => {
    const all = { ...taste, ...next };
    setTaste(all);
    keepTaste(all);
    if (next.sound !== undefined) music.current!.muted = !next.sound;
  };

  if (started)
    return (
      <Show
        scenes={scenesOf(prizes)}
        style={taste.style}
        films={films}
        progress={progress}
        ready={ready}
        church={church}
        month={month}
        music={music.current}
        sound={taste.sound}
        onSound={(sound) => change({ sound })}
        onClose={onClose}
      />
    );
  return (
    <Dialog title="시상식 영상" wide onClose={onClose}>
      <fieldset>
        <legend className="sr-only">영상 종류</legend>
        <div className="grid grid-cols-2 gap-4 phone:grid-cols-1">
          {(Object.keys(STYLES) as Style[]).map((style) => (
            <label key={style} className="press block overflow-hidden rounded-2xl inset-ring inset-ring-rim has-checked:bg-leaf-deep has-checked:outline-3 has-checked:outline-button has-focus-visible:outline-3">
              <input type="radio" name="ceremony-style" className="sr-only" checked={taste.style === style} onChange={() => change({ style })} />
              <img src={posterOf(STYLES[style].clips[style === "movie" ? "open" : "stage"])} alt="" className="aspect-video w-full object-cover phone:aspect-[5/2]" />
              <span className="block px-4 py-3">
                <span className="flex items-center gap-1.5 text-lg font-bold">
                  {taste.style === style && <Icon name="check" className="size-5 text-button" />}
                  {STYLES[style].name}
                </span>
                <span className="block text-soft">{STYLES[style].note}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      <label className="mt-4 flex min-h-11 items-center gap-3 font-semibold">
        <input type="checkbox" className="size-5 accent-button" checked={taste.sound} onChange={(e) => change({ sound: e.target.checked })} />
        음악과 효과음
      </label>
      <p className="mt-1 text-soft">
        화면을 누르거나 스페이스, 오른쪽 화살표를 누르면 다음으로 넘어갑니다. 왼쪽 화살표는 이전, Esc는 마치기입니다.
      </p>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button
          icon="play"
          onClick={() => {
            music.current!.wake();
            setStarted(true);
          }}
        >
          시상식 시작
        </Button>
      </Actions>
    </Dialog>
  );
}
