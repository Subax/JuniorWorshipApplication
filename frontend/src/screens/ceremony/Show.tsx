import { type ReactNode, useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Church } from "../../api";
import { Icon, type IconName } from "../../icons";
import "./ceremony.css";
import type { Films } from "./films";
import type { Music } from "./music";
import { type Clip, type Layout, STYLES, type Scene, type Style, layoutOf, posterOf } from "./scenes";

/** 북소리 뒤에 이름이 나타나는 때(초). media/ceremony/sound.py의 소리와 같다. */
const REVEAL_S = 1;

/** 큰 화면에서 진행하는 시상식. 영상 위에 이름과 상을 겹친다. */
export function Show({
  scenes,
  style,
  films,
  progress,
  ready,
  church,
  month,
  music,
  sound,
  onSound,
  onClose,
}: {
  scenes: Scene[];
  style: Style;
  films: Films;
  progress: number;
  ready: boolean;
  church: Church;
  month: string;
  music: Music;
  sound: boolean;
  onSound: (sound: boolean) => void;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const [going, setGoing] = useState(ready);
  const [{ index, take, played }, setAt] = useState({ index: 0, take: 0, played: false });
  const [awake, stir] = useAwake();
  const [full, setFull] = useState(false);
  const { clips, rest } = STYLES[style];
  const scene = scenes[index]!;
  const opening = scene.kind === "title" && !played;
  const clip: Clip = scene.kind === "title" ? (played ? "stage" : "open") : scene.kind === "names" ? "stage" : scene.kind === "prize" ? "prize" : played ? rest : "end";

  useEffect(() => {
    dialog.current?.showModal();
    // 전체 화면을 허락하지 않는 기기에서는 창 크기로 진행한다.
    stage.current?.requestFullscreen?.({ navigationUI: "hide" }).catch(() => {});
    const change = () => setFull(document.fullscreenElement !== null);
    document.addEventListener("fullscreenchange", change);
    return () => document.removeEventListener("fullscreenchange", change);
  }, []);
  useScreenOn();
  useEffect(() => {
    if (ready) setGoing(true);
  }, [ready]);

  useEffect(() => {
    if (!going) return;
    if (scene.kind === "title") {
      void music.loop(style, false);
      void music.play(style, "open", 0);
    } else if (scene.kind === "end") {
      void music.loop(style, false);
      void music.play(style, "end", 0);
    } else {
      void music.loop(style, true);
      void music.play(style, scene.kind === "names" ? "reveal" : "announce", scene.kind === "names" ? 4.5 : 1.5);
    }
  }, [going, index, take]);
  useEffect(() => {
    if (going && played) void music.loop(style, true, scene.kind === "title" ? 1.6 : 6);
  }, [going, played]);

  const go = (step: number) => {
    if (!going) return;
    if (opening && step > 0) {
      music.hush();
      setAt({ index, take, played: true });
    } else {
      const next = index + step;
      // 뒤로 돌아온 여는 화면은 영상을 건너뛰고 제목부터 보여 준다.
      if (scenes[next]) setAt({ index: next, take: 0, played: next === 0 });
    }
  };
  useEffect(() => {
    // 누른 단추가 사라지면 초점이 창 밖으로 나가므로 창이 아닌 화면 전체에서 듣는다. 리모컨은 PageUp과 PageDown을 보낸다.
    const press = (e: KeyboardEvent) => {
      const step = { ArrowRight: 1, PageDown: 1, " ": 1, Enter: 1, ArrowLeft: -1, PageUp: -1 }[e.key];
      const onButton = e.target instanceof Element && e.target.closest("button") !== null;
      if (!step || (onButton && (e.key === " " || e.key === "Enter"))) return;
      e.preventDefault();
      stage.current?.focus(); // 단추에 초점이 남으면 조작 줄이 사라지지 않는다.
      if (!e.repeat) go(step);
    };
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  });
  const again = () => setAt({ index, take: take + 1, played: false });
  const finished = () => setAt((now) => ({ ...now, played: true }));
  const screenful = () => (full ? void document.exitFullscreen() : void stage.current?.requestFullscreen?.().catch(() => {}));

  return (
    <dialog
      ref={dialog}
      aria-label="시상식"
      onClose={onClose}
      className="ceremony m-0 h-dvh max-h-none w-full max-w-none overflow-hidden bg-[#0b1026] text-white"
      data-style={style}
    >
      <div ref={stage} tabIndex={-1} autoFocus className={`relative size-full overflow-hidden bg-[#0b1026] outline-none select-none ${awake ? "" : "cursor-none"}`} onPointerMove={stir} onPointerDown={stir}>
        {going ? (
          <>
            <Pictures files={clips} films={films} clip={clip} take={take} onEnd={finished} />
            <div className="ceremony-shade" data-kind={scene.kind} data-opening={opening || undefined} />
            <div className="absolute inset-0" onClick={() => go(1)}>
              <div key={`${index}-${take}-${opening}`} aria-live="polite" className="size-full">
                <Words scene={scene} opening={opening} church={church} month={month} style={style} />
              </div>
            </div>
          </>
        ) : (
          <Waiting file={clips.open} progress={progress} onSkip={() => setGoing(true)} />
        )}
        {going && opening && (
          <button type="button" onClick={() => go(1)} className="ceremony-button absolute top-[3vmin] right-[3vmin] px-5">
            건너뛰기
            <Icon name="chevron-right" className="size-5" />
          </button>
        )}
        <nav aria-label="시상식 조작" className={`ceremony-bar ${awake ? "" : "ceremony-bar-hidden"}`}>
          {going && (
            <>
              <Control icon="chevron-left" name="이전" disabled={index === 0} onClick={() => go(-1)} />
              <Control icon="chevron-right" name="다음" disabled={index === scenes.length - 1} onClick={() => go(1)} />
              <Control icon="refresh-cw" name="다시 보기" onClick={again} />
            </>
          )}
          <Control icon={sound ? "volume" : "volume-x"} name={sound ? "소리 끄기" : "소리 켜기"} onClick={() => onSound(!sound)} />
          {document.fullscreenEnabled && <Control icon="maximize" name={full ? "작은 화면" : "전체 화면"} className="ceremony-wide-only" onClick={screenful} />}
          <Control icon="x" name="마치기" onClick={() => dialog.current?.close()} />
        </nav>
      </div>
    </dialog>
  );
}

const Control = ({ icon, name, className = "", ...rest }: { icon: IconName; name: string; className?: string; disabled?: boolean; onClick: () => void }) => (
  <button type="button" className={`ceremony-control ${className}`} {...rest}>
    <Icon name={icon} className="size-6" />
    {name}
  </button>
);

/** 움직이면 조작 단추가 나타나고, 잠시 두면 사라진다. */
function useAwake(): [boolean, () => void] {
  const [awake, setAwake] = useState(true);
  const timer = useRef(0);
  const stir = () => {
    setAwake(true);
    clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setAwake(false), 3000);
  };
  useEffect(() => {
    stir();
    return () => clearTimeout(timer.current);
  }, []);
  return [awake, stir];
}

/** 진행하는 동안 화면이 꺼지지 않게 한다. */
function useScreenOn() {
  useEffect(() => {
    let lock: WakeLockSentinel | undefined;
    let gone = false;
    navigator.wakeLock?.request("screen").then(
      (made) => {
        lock = made;
        if (gone) void made.release();
      },
      () => {},
    );
    return () => {
      gone = true;
      void lock?.release();
    };
  }, []);
}

/** 장면의 영상을 겹쳐 두고 부드럽게 바꾼다. 영상이 없으면 정지 그림이 천천히 다가온다. */
function Pictures({ files, films, clip, take, onEnd }: { files: Record<Clip, string>; films: Films; clip: Clip; take: number; onEnd: () => void }) {
  const now = files[clip];
  const [order, setOrder] = useState([now]);
  if (order[0] !== now) setOrder([now, order[0]!]);
  const once = clip === "open" || clip === "end";
  const url = films[now];
  useEffect(() => {
    if (!once) return;
    // 영상이 없거나 멈추면 정해진 시간 뒤에 넘어간다.
    const timer = setTimeout(onEnd, url ? 14_000 : 4500);
    return () => clearTimeout(timer);
  }, [now, take, once, !url]);
  return (
    <div aria-hidden className="absolute inset-0">
      {[...new Set(Object.values(files))].map((file) => (
        <Picture key={file} file={file} url={films[file]} place={order.indexOf(file)} take={file === now ? take : 0} once={once && file === now} onEnd={onEnd} />
      ))}
    </div>
  );
}

function Picture({ file, url, place, take, once, onEnd }: { file: string; url: string | null | undefined; place: number; take: number; once: boolean; onEnd: () => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const [broken, setBroken] = useState(false);
  const active = place === 0;
  useEffect(() => {
    const film = video.current;
    if (!film) return;
    if (!active) {
      const rest = setTimeout(() => film.pause(), 1200);
      return () => clearTimeout(rest);
    }
    film.currentTime = 0;
    film.play().catch(() => {});
  }, [active, take, url]);
  return (
    <div className="ceremony-picture" data-place={active ? "front" : place === 1 ? "behind" : undefined}>
      {url && !broken ? (
        <video ref={video} src={url} muted playsInline preload="auto" loop={!once} onEnded={onEnd} onError={() => setBroken(true)} className="size-full object-cover" />
      ) : (
        <img src={posterOf(file)} alt="" className="ceremony-still size-full object-cover" />
      )}
    </div>
  );
}

function Waiting({ file, progress, onSkip }: { file: string; progress: number; onSkip: () => void }) {
  const done = Math.round(progress * 100);
  return (
    <div className="absolute inset-0 grid place-items-center">
      <img src={posterOf(file)} alt="" className="ceremony-still absolute inset-0 size-full scale-110 object-cover blur-xl brightness-50" />
      <div className="relative flex w-[min(30rem,80vw)] flex-col items-center gap-5 text-center">
        <p className="ceremony-title text-[clamp(2rem,7vmin,4.5rem)]" data-text="곧 시작합니다">
          곧 시작합니다
        </p>
        <div role="progressbar" aria-label="영상 준비" aria-valuenow={done} aria-valuemin={0} aria-valuemax={100} className="ceremony-progress">
          <span style={{ width: `${Math.max(4, done)}%` }} />
        </div>
        <p className="text-lg">영상을 준비하고 있습니다. {done}%</p>
        <button type="button" onClick={onSkip} className="ceremony-button px-5">
          기다리지 않고 시작
        </button>
      </div>
    </div>
  );
}

function Words({ scene, opening, church, month, style }: { scene: Scene; opening: boolean; church: Church; month: string; style: Style }) {
  if (opening)
    return (
      <div className="ceremony-credit">
        <p>{church.name}</p>
        <p>{church.ministry}</p>
      </div>
    );
  if (scene.kind === "title")
    return (
      <Center>
        <p className="ceremony-small ceremony-in">
          {church.name} {church.ministry}
        </p>
        <Title size="text-[clamp(3rem,17vmin,15rem)]" delay="0.25s">
          {`${Number(month.slice(5))}월 시상식`}
        </Title>
        <Motto church={church} delay="0.9s" />
      </Center>
    );
  if (scene.kind === "end")
    return (
      <div className="ceremony-last">
        <Title size="text-[clamp(2.75rem,15vmin,13rem)]" delay={style === "movie" ? "1.3s" : "0.5s"}>
          모두 축하합니다!
        </Title>
        <Motto church={church} delay={style === "movie" ? "2.2s" : "1.2s"} />
      </div>
    );
  if (scene.kind === "prize")
    return (
      <div className="ceremony-prize">
        {style === "friends" && (
          <span aria-hidden className="ceremony-in text-[18vmin] leading-none">
            {scene.prize.emoji}
          </span>
        )}
        <Title size="text-[clamp(2.75rem,14vmin,12rem)]" delay="0.35s">
          {scene.prize.name}
        </Title>
        <p className="ceremony-small ceremony-in" style={{ animationDelay: "0.8s" }}>
          {scene.prize.note}
        </p>
      </div>
    );
  return (
    <div className="ceremony-names">
      <p className="ceremony-award">
        {style === "friends" && <span aria-hidden>{scene.prize.emoji} </span>}
        {scene.prize.name}
        {scene.pages > 1 && (
          <span className="ml-[0.6em] text-[0.7em] opacity-85">
            {scene.page} / {scene.pages}
          </span>
        )}
      </p>
      <div className="ceremony-flash" style={{ animationDelay: `${REVEAL_S - 0.12}s` }} />
      <Names names={scene.names} style={style} />
    </div>
  );
}

const Center = ({ children }: { children: ReactNode }) => <div className="ceremony-center">{children}</div>;

/** 금빛은 같은 글자를 한 겹 더 올려 그린다(data-text). 그림자까지 매번 다시 그리지 않아 움직임이 끊기지 않는다. */
const Title = ({ children, size, delay }: { children: string; size: string; delay: string }) => (
  <h2 className={`ceremony-title ceremony-in ${size}`} data-text={children} style={{ animationDelay: delay }}>
    {children}
  </h2>
);

const Motto = ({ church, delay }: { church: Church; delay: string }) =>
  church.motto && (
    <p lang="en" className="ceremony-motto ceremony-in" style={{ animationDelay: delay }}>
      {church.motto}
    </p>
  );

/** 이름이 한 명이든 열두 명이든, 짧든 길든 화면에 꽉 차게 놓는다. */
function Names({ names, style }: { names: string[]; style: Style }) {
  const box = useRef<HTMLUListElement>(null);
  const [layout, setLayout] = useState<Layout | null>(null);
  useLayoutEffect(() => {
    const place = box.current!;
    const pen = document.createElement("canvas").getContext("2d")!;
    const font = '800 100px "Pretendard Variable", "Apple SD Gothic Neo", sans-serif';
    const fit = () => {
      pen.font = font;
      const { width, height } = place.getBoundingClientRect();
      const largest = Math.min(height * 0.52, width * 0.2);
      setLayout(layoutOf(names, { width, height }, largest, style === "friends" ? 1.35 : 0.8, (text) => pen.measureText(text).width / 100));
    };
    fit();
    // 글꼴이 늦게 오면 글자 너비가 달라진다.
    void document.fonts.load(font, names.join("")).then(fit);
    const watch = new ResizeObserver(fit);
    watch.observe(place);
    return () => watch.disconnect();
  }, [names, style]);
  return (
    <ul ref={box} className="ceremony-list" style={layout ? { fontSize: layout.size, gridTemplateColumns: `repeat(${layout.columns * 2}, minmax(0, 1fr))` } : undefined}>
      {layout?.lines.map((lines, n) => {
        const { columns } = layout;
        const alone = names.length % columns;
        // 마지막 줄이 덜 차면 가운데로 모은다.
        const start = alone && n === names.length - alone ? columns - alone + 1 : undefined;
        return (
          <li key={n} style={{ gridColumn: start ? `${start} / span 2` : "span 2", animationDelay: `${REVEAL_S + Math.min(n * 0.11, 0.9)}s` }}>
            <span className="ceremony-name" data-text={lines.join("\n")}>
              {lines.map((line) => (
                <span key={line} className="block">
                  {line}
                </span>
              ))}
            </span>
          </li>
        );
      })}
    </ul>
  );
}
