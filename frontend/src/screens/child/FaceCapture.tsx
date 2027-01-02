import { type CSSProperties, type ReactNode, useEffect, useRef, useState } from "react";
import { ApiError, type FaceAgain, type Person, type Student, isAway, post } from "../../api";
import { type Facing, closeCamera, grab, openCamera, wait } from "../../camera";
import { chime } from "../../chime";
import { Icon } from "../../icons";
import { Button, messageOf } from "../../ui";

type Pose = "front" | "left" | "right" | "up" | "down";
type Counts = Record<Pose, number>;
type Trouble =
  | "nobody" | "many" | "closer" | "back" | "center" | "tilt" | "dark" | "backlit" | "bright" | "moving" | "turned" | "covered" | "other";
interface Seen {
  say: Trouble | "good" | "next" | "wait";
  have: Counts;
  missing: Pose[];
  /** 동그라미의 색. 0은 빨강, 0.5는 노랑, 1은 초록. */
  fit: number;
}
type Answer =
  | { result: "saved"; again: FaceAgain[] }
  | { result: "more"; missing: Pose[]; savable: boolean; reasons: (Trouble | "unsteady")[] }
  | { result: "alike"; others: Person[] }
  | { result: "different" };
type Stage =
  | { at: "opening" | "shooting" | "judging" }
  | { at: "answered"; answer: Answer }
  | { at: "stopped"; message: string; retry: "camera" | "capture" | null };

const PATH = (student: Student) => `/students/${student.id}/face/captures`;
/** 초당 다섯 장까지 보낸다. */
const FRAME_MS = 200;
const FRAME_PX = 640;
/** 이 시간이 지나면 지금까지 모은 것으로 판정한다. */
const LIMIT_MS = 40_000;
/** 얼굴이 동그라미에 맞기를 기다리는 시간. 화면을 켜 둔 채 두어도 카메라 장면을 계속 보내지 않는다. */
const SEEK_MS = 90_000;
/** 연결이 잠깐 끊겨도 이만큼은 다시 보낸다. */
const RETRIES = 5;
const SIDE = "face-camera";

/** 아이가 읽거나 선생님이 읽어 주는 안내. */
const HINTS: Record<Trouble, string> = {
  nobody: "얼굴을 동그라미 안에 보여 주세요",
  many: "한 명만 나오게 해 주세요",
  closer: "조금 더 가까이 와 주세요",
  back: "조금만 뒤로 가 주세요",
  center: "얼굴을 가운데로 옮겨 주세요",
  tilt: "고개를 똑바로 세워 주세요",
  dark: "어두워요. 밝은 곳으로 가 주세요",
  backlit: "뒤쪽이 너무 밝아요. 창문을 마주 봐 주세요",
  bright: "빛이 너무 세요. 자리를 옮겨 주세요",
  moving: "움직임이 많아요. 잠깐 멈춰 주세요",
  turned: "조금만 덜 돌려 주세요",
  covered: "얼굴을 가린 것을 치워 주세요",
  other: "다른 얼굴이에요. 처음부터 다시 찍을게요",
};
/** 앞 카메라는 아이가, 뒤 카메라는 선생님이 화면을 본다. */
const TURNS: Record<Facing, Record<Pose, string>> = {
  user: {
    front: "화면을 봐 주세요",
    left: "왼쪽을 살짝 봐 주세요",
    right: "오른쪽을 살짝 봐 주세요",
    up: "위를 살짝 봐 주세요",
    down: "아래를 살짝 봐 주세요",
  },
  environment: {
    front: "아이가 카메라를 보게 해 주세요",
    left: "아이의 왼쪽을 보게 해 주세요",
    right: "아이의 오른쪽을 보게 해 주세요",
    up: "살짝 위를 보게 해 주세요",
    down: "살짝 아래를 보게 해 주세요",
  },
};
const POSE_NAMES: Record<Pose, string> = { front: "정면", left: "왼쪽", right: "오른쪽", up: "위", down: "아래" };
/** 다시 찍기 전에 선생님이 고칠 것. */
const FIXES: Partial<Record<Trouble | "unsteady", string>> = {
  many: "다른 아이가 함께 보였습니다. 한 명씩 촬영해 주세요.",
  dark: "조명이 어둡습니다. 밝은 곳에서 촬영해 주세요.",
  backlit: "뒤쪽이 밝습니다. 창문을 마주 보고 촬영해 주세요.",
  bright: "빛이 얼굴에 너무 세게 비칩니다. 그늘진 자리로 옮겨 주세요.",
  moving: "움직임이 많았습니다. 기기를 세워 두면 더 잘 됩니다.",
  covered: "눈이나 입이 가려졌을 수 있습니다. 마스크, 모자, 머리카락을 확인해 주세요.",
  closer: "얼굴이 작게 보였습니다. 더 가까이에서 촬영해 주세요.",
  nobody: "얼굴이 화면을 자주 벗어났습니다. 동그라미 안에 맞춰 주세요.",
  unsteady: "장면마다 얼굴이 다르게 보입니다. 한 아이만 촬영했는지 확인해 주세요.",
};

const cameraMessage = (error: unknown) => {
  const name = error instanceof DOMException ? error.name : "";
  if (name === "NotAllowedError") return "카메라 사용이 막혀 있습니다. 주소 옆의 카메라 표시를 눌러 허용한 뒤 다시 시도해 주세요.";
  if (name === "SecurityError") return "이 주소에서는 카메라를 쓸 수 없습니다. https로 시작하는 앱 주소로 열어 주세요.";
  if (name === "NotReadableError") return "다른 앱이 카메라를 쓰고 있습니다. 그 앱을 닫은 뒤 다시 시도해 주세요.";
  return "이 기기에서 카메라를 찾을 수 없습니다. 카메라가 있는 휴대폰이나 태블릿으로 이 화면을 열어 주세요.";
};

/** 영상처럼 계속 보면서 서버가 좋은 순간만 고른다. 영상과 장면은 저장하지 않는다. */
export function FaceCapture({ student, onSaved, onClose }: { student: Student; onSaved: () => void; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const [facing, setFacing] = useState<Facing>(() => (localStorage.getItem(SIDE) === "environment" ? "environment" : "user"));
  const [tries, setTries] = useState(0);
  const [cameras, setCameras] = useState(1);
  const [stage, setStage] = useState<Stage>({ at: "opening" });
  const [seen, setSeen] = useState<Seen | null>(null);
  const [need, setNeed] = useState<Counts | null>(null);
  const [started, setStarted] = useState(false);
  const capture = useRef("");
  useEffect(() => dialog.current?.showModal(), []);

  const saved = stage.at === "answered" && stage.answer.result === "saved";

  /** 서버에 새 촬영을 연다. 앞에서 모은 것은 버린다. */
  const prepare = async () => {
    setSeen(null);
    setStarted(false);
    const made = await post<{ id: string; need: Counts }>(PATH(student));
    capture.current = made.id;
    setNeed(made.need);
  };
  const ready = useRef(prepare);
  ready.current = prepare;

  useEffect(() => {
    if (saved) return;
    let live = true;
    let stream: MediaStream | null = null;
    const open = async () => {
      // 촬영할 수 없는 서버이면 카메라를 켜기 전에 알린다.
      try {
        await ready.current();
      } catch (error) {
        if (live) setStage({ at: "stopped", message: messageOf(error), retry: error instanceof ApiError && error.status === 503 ? null : "camera" });
        return;
      }
      if (!live) return;
      stream = await openCamera(facing);
      if (!live) return closeCamera(stream);
      video.current!.srcObject = stream;
      await video.current!.play();
      const inputs = (await navigator.mediaDevices.enumerateDevices()).filter((device) => device.kind === "videoinput");
      if (!live) return;
      setCameras(inputs.length);
      setStage({ at: "shooting" });
    };
    open().catch((error: unknown) => live && setStage({ at: "stopped", message: cameraMessage(error), retry: "camera" }));
    return () => {
      live = false;
      closeCamera(stream);
    };
  }, [facing, tries, saved]);

  const finish = async (body: { partial?: true; sure?: true } = {}) => {
    setStage({ at: "judging" });
    try {
      const answer = await post<Answer>(`${PATH(student)}/${capture.current}/finish`, body);
      if (answer.result === "saved") chime("right");
      setStage({ at: "answered", answer });
      if (answer.result === "saved") onSaved();
    } catch (error) {
      setStage({ at: "stopped", message: messageOf(error), retry: "capture" });
    }
  };
  const latest = useRef(finish);
  latest.current = finish;

  /** 카메라는 켜 둔 채 처음부터 다시 촬영한다. */
  const restart = async () => {
    setStage({ at: "judging" });
    try {
      await prepare();
      setStage({ at: "shooting" });
    } catch (error) {
      setStage({ at: "stopped", message: messageOf(error), retry: "capture" });
    }
  };

  useEffect(() => {
    if (stage.at !== "shooting") return;
    let live = true;
    const shoot = async () => {
      let going = started;
      let until = Date.now() + (going ? LIMIT_MS : SEEK_MS);
      let failures = 0;
      let left = 0;
      while (live && Date.now() < until) {
        const began = Date.now();
        try {
          const body = new FormData();
          body.append("photo", await grab(video.current!, FRAME_PX, true), "frame.jpg");
          const next = await post<Seen>(`${PATH(student)}/${capture.current}/frames`, body);
          if (!live) return;
          failures = 0;
          setSeen(next);
          if (!going && next.fit === 1) {
            going = true;
            until = Date.now() + LIMIT_MS;
            setStarted(true);
            chime("pop");
          }
          if (next.missing.length === 0) break;
          // 옆이나 아래를 보는 아이는 화면을 볼 수 없으므로 한 방향이 끝날 때마다 소리로 알린다.
          if (next.missing.length < left) chime("pop");
          left = next.missing.length;
        } catch (error) {
          if (!isAway(error) || ++failures >= RETRIES) throw error;
          await wait(1_000);
        }
        await wait(FRAME_MS - (Date.now() - began));
      }
      if (!live) return;
      if (going) await latest.current();
      else setStage({ at: "stopped", message: "얼굴이 동그라미에 맞지 않아 잠시 멈췄습니다.", retry: "capture" });
    };
    shoot().catch((error: unknown) => {
      if (!live) return;
      const message = error instanceof ApiError ? error.message : "카메라 영상을 읽지 못했습니다. 다시 촬영해 주세요.";
      setStage({ at: "stopped", message, retry: "capture" });
    });
    return () => {
      live = false;
    };
  }, [stage.at, student]);

  const mirrored = facing === "user";
  const turning = stage.at === "shooting" && started ? seen?.missing[0] ?? "front" : null;
  const steadySay = useSteady(seen);
  const guide =
    stage.at === "opening"
      ? "카메라를 켜고 있어요"
      : stage.at === "judging"
        ? "얼굴을 확인하고 있어요"
        : stage.at === "shooting" && (steadySay ? HINTS[steadySay] : turning ? TURNS[facing][turning] : "얼굴을 동그라미 안에 맞춰 주세요");
  const count = need && seen ? (Object.keys(need) as Pose[]).filter((pose) => seen.have[pose] >= need[pose]).length : 0;

  return (
    <dialog
      ref={dialog}
      aria-label={`${student.name} 얼굴 촬영`}
      onClose={onClose}
      className="m-0 h-dvh max-h-none w-dvw max-w-none overflow-y-auto bg-white text-ink"
    >
      <div className="mx-auto flex min-h-full max-w-3xl flex-col px-5 pt-3 pb-6">
        <header className="flex min-h-14 items-center gap-3">
          <h2 className="min-w-0 flex-1 text-xl leading-tight font-bold tracking-tight">{student.name} 얼굴 촬영</h2>
          <Button tone="text" icon="x" onClick={() => dialog.current?.close()}>
            닫기
          </Button>
        </header>
        {saved ? (
          <div className="grid flex-1 place-items-center">
            <Result icon="circle-check" title="얼굴을 등록했습니다">
              {stage.answer.result === "saved" && stage.answer.again.includes("poses") ? (
                <p>모자란 방향이 있어서 아이들 목록에 재촬영 권장으로 표시됩니다.</p>
              ) : (
                <p>여러 방향의 얼굴이 고르게 모였습니다.</p>
              )}
              <Buttons>
                <Button icon="check" onClick={() => dialog.current?.close()}>
                  확인
                </Button>
              </Buttons>
            </Result>
          </div>
        ) : (
          <div className="flex flex-1 flex-col items-center justify-center gap-5 text-center">
            {guide && (
              <p aria-live="polite" className="flex min-h-[2.5em] items-end text-[1.75rem] leading-tight font-bold tracking-tight phone:text-2xl">
                {guide}
              </p>
            )}
            <div
              className={`relative aspect-square shrink-0 ${stage.at === "stopped" ? "hidden" : stage.at === "answered" ? "w-[min(40vw,22dvh)]" : "w-[min(84vw,max(14rem,calc(100dvh-27rem)))]"}`}
            >
              <video
                ref={video}
                muted
                playsInline
                aria-label="카메라에 보이는 얼굴"
                className={`absolute inset-[9%] size-[82%] rounded-full bg-leaf object-cover ${mirrored ? "-scale-x-100" : ""}`}
              />
              <Glow fit={stage.at === "shooting" && seen ? seen.fit : null} />
              <Ring need={need} have={seen?.have ?? null} target={turning} mirrored={mirrored} />
            </div>
            {stage.at === "opening" || (stage.at === "shooting" && !started) ? (
              <div className="min-h-46 space-y-2">
                <ul className="flex flex-wrap justify-center gap-x-5 gap-y-1 font-semibold">
                  {LEGEND.map(([fit, meaning]) => (
                    <li key={meaning} className="flex items-center gap-2">
                      <span aria-hidden className="size-4 rounded-full" style={{ background: fitColor(fit) }} />
                      {meaning}
                    </li>
                  ))}
                </ul>
                <p className="max-w-md text-soft">
                  얼굴이 동그라미에 맞으면 바로 촬영합니다. 고개를 천천히 네 방향으로 돌리면 좋은 순간만 골라 등록합니다. 영상과 사진은 저장하지 않고, 얼굴 특징만 암호화해서 보관합니다.
                </p>
                {cameras > 1 && (
                  <Buttons>
                    <Button
                      tone="plain"
                      icon="refresh-cw"
                      onClick={() => {
                        const next = mirrored ? "environment" : "user";
                        localStorage.setItem(SIDE, next);
                        setStage({ at: "opening" });
                        setFacing(next);
                      }}
                    >
                      {mirrored ? "뒤 카메라" : "앞 카메라"}로 전환
                    </Button>
                  </Buttons>
                )}
              </div>
            ) : stage.at === "shooting" || stage.at === "judging" ? (
              <p className="min-h-46 text-soft">
                다섯 방향 중 <b className="font-semibold text-ink">{count}개</b> 완료
              </p>
            ) : stage.at === "stopped" ? (
              <Result icon="triangle-alert" title={stage.message}>
                {stage.retry && (
                  <Buttons>
                    <Button
                      icon="refresh-cw"
                      onClick={() => {
                        if (stage.retry === "capture") return void restart();
                        setStage({ at: "opening" });
                        setTries(tries + 1);
                      }}
                    >
                      {stage.retry === "camera" ? "다시 시도" : "다시 촬영"}
                    </Button>
                  </Buttons>
                )}
              </Result>
            ) : (
              stage.at === "answered" && (
                <Question
                  student={student}
                  answer={stage.answer}
                  onGoOn={() => setStage({ at: "shooting" })}
                  onRestart={restart}
                  onSave={finish}
                  onCancel={() => dialog.current?.close()}
                />
              )
            )}
          </div>
        )}
      </div>
    </dialog>
  );
}

/** 문제가 한 장에서만 보이면 안내를 바꾸지 않는다. 초당 다섯 번 바뀌는 글은 읽을 수 없다. */
function useSteady(seen: Seen | null): Trouble | null {
  const [shown, setShown] = useState<Trouble | null>(null);
  const last = useRef<{ say: Trouble | null; times: number }>({ say: null, times: 0 });
  useEffect(() => {
    if (!seen || seen.say === "wait") return;
    const say = seen.say === "good" || seen.say === "next" ? null : seen.say;
    last.current = { say, times: last.current.say === say ? last.current.times + 1 : 1 };
    if (last.current.times >= 2 || say === "other") setShown(say);
  }, [seen]);
  return seen ? shown : null;
}

/** 저장하지 못한 까닭과 다음에 할 일. */
function Question({
  student,
  answer,
  onGoOn,
  onRestart,
  onSave,
  onCancel,
}: {
  student: Student;
  answer: Answer;
  onGoOn: () => void;
  onRestart: () => void;
  onSave: (body: { partial?: true; sure?: true }) => void;
  onCancel: () => void;
}) {
  if (answer.result === "saved") return null;
  if (answer.result === "more") {
    const unsteady = answer.reasons.includes("unsteady");
    const fixes = answer.reasons.flatMap((reason) => FIXES[reason] ?? []);
    return (
      <Result icon="triangle-alert" title="재촬영이 필요합니다">
        <ul className="space-y-1">
          {!unsteady && <li>모자란 방향: {answer.missing.map((pose) => POSE_NAMES[pose]).join(", ")}</li>}
          {fixes.map((fix) => (
            <li key={fix}>{fix}</li>
          ))}
        </ul>
        <Buttons>
          {answer.savable && (
            <Button tone="plain" onClick={() => onSave({ partial: true })}>
              지금까지 찍은 것으로 저장
            </Button>
          )}
          <Button icon="camera" onClick={unsteady ? onRestart : onGoOn}>
            {unsteady ? "처음부터 다시 촬영" : "이어서 촬영"}
          </Button>
        </Buttons>
      </Result>
    );
  }
  const alike = answer.result === "alike";
  return (
    <Result
      icon="users-round"
      title={alike ? `이미 등록한 ${answer.others.map((one) => one.name).join(", ")} 학생과 많이 닮았습니다` : "지난번에 등록한 얼굴과 다릅니다"}
    >
      <p>
        {alike
          ? `지금 촬영한 아이가 ${student.name} 학생이 맞는지 확인해 주세요. 쌍둥이나 형제이면 저장해도 됩니다. 태블릿이 둘을 구분하지 못할 때는 이름을 물어봅니다.`
          : `지금 촬영한 아이가 ${student.name} 학생이 맞는지 확인해 주세요. 저장하면 지난 얼굴을 지우고 새 얼굴로 바꿉니다.`}
      </p>
      <Buttons>
        <Button tone="plain" onClick={onCancel}>
          저장하지 않음
        </Button>
        <Button icon="check" onClick={() => onSave({ sure: true, partial: true })}>
          {student.name} 맞음, 저장
        </Button>
      </Buttons>
    </Result>
  );
}

const Result = ({ icon, title, children }: { icon: "circle-check" | "triangle-alert" | "users-round"; title: string; children: ReactNode }) => (
  <div role="status" className="max-w-lg space-y-3 text-center">
    <Icon name={icon} className="mx-auto size-12 text-button" />
    <p className="text-[1.375rem] leading-snug font-bold tracking-tight">{title}</p>
    {children}
  </div>
);

const Buttons = ({ children }: { children: ReactNode }) => <div className="flex flex-wrap justify-center gap-2 pt-3">{children}</div>;

/** 빨강(0)에서 노랑(0.5)을 지나 초록(1)까지의 밝기와 색상. 사이 값은 섞는다. */
const FIT_COLORS = [
  [0.6, 27],
  [0.86, 95],
  [0.68, 145],
] as const;
const fitParts = (fit: number) => {
  const at = Math.min(1, Math.floor(fit * 2));
  const part = fit * 2 - at;
  const mix = (index: 0 | 1) => FIT_COLORS[at]![index] + (FIT_COLORS[at + 1]![index] - FIT_COLORS[at]![index]) * part;
  return { light: mix(0), hue: mix(1) };
};
const fitColor = (fit: number) => `oklch(${fitParts(fit).light} 0.19 ${fitParts(fit).hue})`;
const LEGEND = [
  [0, "인식 불가"],
  [0.5, "더 가까이"],
  [1, "촬영 시작"],
] as const;

/** 얼굴이 맞은 정도를 색으로 알린다. 장면 사이의 색은 style.css의 fit-glow가 서서히 잇는다. */
function Glow({ fit }: { fit: number | null }) {
  const last = useRef(0);
  if (fit !== null) last.current = fit;
  const { light, hue } = fitParts(last.current);
  return (
    <span
      aria-hidden
      data-fit={fit ?? undefined}
      className={`fit-glow absolute inset-[8%] rounded-full ${fit === null ? "opacity-0" : ""}`}
      style={{ "--fit-light": light, "--fit-hue": hue } as CSSProperties}
    />
  );
}

const TICKS = 72;
/** 위에서 시계 방향으로 나눈 네 칸. */
const QUARTERS = ["up", "right", "down", "left"] as const;
const ARROWS = { up: "arrow-up", right: "arrow-right", down: "arrow-down", left: "arrow-left" } as const;
const ARROW_SPOTS = { up: "top-0 left-1/2 -translate-x-1/2", right: "top-1/2 right-0 -translate-y-1/2", down: "bottom-0 left-1/2 -translate-x-1/2", left: "top-1/2 left-0 -translate-y-1/2" };

/** 얼굴을 둘러싼 눈금. 정면이 끝나면 고리가 연두로 바뀌고, 고개를 돌린 쪽부터 진한 초록으로 찬다. */
function Ring({ need, have, target, mirrored }: { need: Counts | null; have: Counts | null; target: Pose | null; mirrored: boolean }) {
  // 거울처럼 보이는 앞 카메라에서는 아이의 왼쪽이 화면의 왼쪽이다.
  const flip = (side: Pose): Pose => (mirrored ? side : side === "left" ? "right" : side === "right" ? "left" : side);
  const share = (pose: Pose) => (need && have ? have[pose] / need[pose] : 0);
  const arrow = target && target !== "front" ? (flip(target) as (typeof QUARTERS)[number]) : null;
  return (
    <>
      <svg viewBox="-50 -50 100 100" aria-hidden className="absolute inset-0 size-full">
        {Array.from({ length: TICKS }, (_, at) => {
          const quarter = Math.floor(((at + TICKS / 8) % TICKS) / (TICKS / 4));
          const inside = (((at + TICKS / 8) % (TICKS / 4)) + 0.5) / (TICKS / 4);
          const full = inside <= share(flip(QUARTERS[quarter]!));
          const front = (at + 0.5) / TICKS <= share("front");
          return (
            <line
              key={at}
              y1={-43}
              y2={full ? -49.5 : -47}
              strokeWidth={1.6}
              strokeLinecap="round"
              transform={`rotate(${((at + 0.5) * 360) / TICKS})`}
              className={`transition-[stroke] duration-300 ${full ? "stroke-button" : front ? "stroke-main" : "stroke-rim"}`}
            />
          );
        })}
      </svg>
      {arrow && (
        <span key={arrow} aria-hidden className={`pop-in absolute grid size-12 place-items-center rounded-full bg-sun text-sun-ink shadow-float ${ARROW_SPOTS[arrow]}`}>
          <Icon name={ARROWS[arrow]} className="size-7 stroke-[2.5]" />
        </span>
      )}
    </>
  );
}
