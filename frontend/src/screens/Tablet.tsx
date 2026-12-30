import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { ApiError, type Church, type Person, type TabletStudent, type WaitingTalents, call, get, post } from "../api";
import { KidsTitle, Meadow } from "../kids";
import { PICTURES_NEEDED, PicturePad } from "../pictures";
import { messageOf, usePolling } from "../ui";
import { CheckLink } from "./events/CheckTablet";

type Task = "arrive" | "talents";
type Step =
  | { at: "home" }
  | { at: "camera"; task: Task }
  | { at: "confirm"; task: Task; student: Person; ticket: string }
  | { at: "grade"; task: Task; note?: string }
  | { at: "name"; task: Task; students: TabletStudent[] }
  | { at: "pictures"; task: Task; student: Person; picked: number[]; again?: true }
  | { at: "arrived"; student: Person }
  | { at: "gifts"; student: Person; ticket: string; talents: WaitingTalents }
  | { at: "claimed"; student: Person; balance: number }
  | { at: "picked"; emoji: string }
  | { at: "late" }
  | { at: "problem"; message: string };

/** 선생님이 토론에서 띄운 그림 세 개. */
interface Choice {
  id: number;
  options: { emoji: string; label: string }[];
}
const CHOICE_MS = 5_000;

const HOME: Step = { at: "home" };
const IDLE_MS = 10_000;
/** 할 일이 끝난 화면. 다음 친구를 위해 빨리 첫 화면으로 돌아간다. */
const DONE_MS = 4_000;
const isDone = (step: Step) => ["arrived", "claimed", "picked", "late"].includes(step.at) || (step.at === "gifts" && step.talents.gifts.length === 0);

/** onLeave가 없으면 첫 화면에 돌아가기 화살표가 없다. 학생용으로 등록한 기기가 그렇다. */
export function TabletScreen({ church, onLeave }: { church: Church; onLeave?: () => void }) {
  // 지금까지 누른 순서. 돌아가기는 마지막에 누른 한 번을 되돌린다.
  const [trail, setTrail] = useState<Step[]>([HOME]);
  const [asked, setAsked] = useState<Step[] | null>(null);
  const step = trail.at(-1)!;
  const busy = asked === trail;
  const [choice, refreshChoice] = useChoice(church.modules.includes("discussion") && step.at === "home");

  const push = (next: Step) => setTrail([...trail, next]);
  /** 카메라가 스스로 넘어간 화면은 카메라 자리에 넣는다. 돌아가기를 눌렀을 때 다시 저절로 넘어오지 않는다. */
  const replace = (next: Step) => setTrail([...trail.slice(0, -1), next]);
  const reach = (next: Step) => (isDone(next) ? [HOME, next] : [...trail, next]);

  useEffect(() => {
    if (trail.length === 1) return;
    const done = isDone(trail.at(-1)!);
    const reset = () => setTrail([HOME]);
    let timer = setTimeout(reset, done ? DONE_MS : IDLE_MS);
    if (done) return () => clearTimeout(timer);
    const restart = () => {
      clearTimeout(timer);
      timer = setTimeout(reset, IDLE_MS);
    };
    addEventListener("pointerdown", restart);
    addEventListener("scroll", restart, true);
    return () => {
      clearTimeout(timer);
      removeEventListener("pointerdown", restart);
      removeEventListener("scroll", restart, true);
    };
  }, [trail]);

  const start = (task: Task) => push({ at: church.face_login ? "camera" : "grade", task });

  /** 답을 기다리는 동안 돌아가기를 눌렀으면 늦게 온 답은 버린다. */
  const go = async (work: () => Promise<Step[]>, from = trail) => {
    setTrail(from);
    setAsked(from);
    const next = await work().catch((error: unknown): Step[] => [...trail, { at: "problem", message: messageOf(error) }]);
    setTrail((now) => (now === from ? next : now));
  };

  const proceed = async (task: Task, student: Person, ticket: string): Promise<Step[]> => {
    if (task === "arrive") {
      await call("POST", "/tablet/arrive", { student_id: student.id }, ticket);
      return reach({ at: "arrived", student });
    }
    const talents = await call<WaitingTalents>("GET", `/tablet/talents/${student.id}`, undefined, ticket);
    return reach({ at: "gifts", student, ticket, talents });
  };

  const enter = async (task: Task, student: Person, pictures: number[] | null) => {
    const { ticket } = await post<{ ticket: string }>("/tablet/enter", { student_id: student.id, pictures });
    return proceed(task, student, ticket);
  };

  /** 누가 골랐는지는 보내지 않는다. 그사이 선생님이 마감했으면 알려 주고 처음으로 간다. */
  const choose = (id: number, at: number, emoji: string) =>
    go(async () => {
      try {
        await post(`/tablet/poll/${id}`, { choice: at });
        return reach({ at: "picked", emoji });
      } catch (error) {
        if (!(error instanceof ApiError && error.status === 409)) throw error;
        void refreshChoice();
        return reach({ at: "late" });
      }
    });

  const pick = (now: Extract<Step, { at: "pictures" }>, picked: number[]) => {
    const { task, student } = now;
    const next: Step[] = [...trail, { at: "pictures", task, student, picked }];
    if (picked.length < PICTURES_NEEDED) return setTrail(next);
    void go(async () => {
      try {
        return await enter(task, student, picked);
      } catch (error) {
        if (!(error instanceof ApiError && error.status === 403)) throw error;
        return [...trail.filter((passed) => passed.at !== "pictures"), { at: "pictures", task, student, picked: [], again: true }];
      }
    }, next);
  };

  const textbook = (
    <a href="#/textbook" className={`${SMALL} max-w-fit`}>
      <span aria-hidden>🌱</span>새 친구 교재
    </a>
  );
  return (
    <Meadow
      title={church.ministry}
      church={church}
      onBack={trail.length > 1 ? () => setTrail(trail.slice(0, -1)) : onLeave}
      tools={church.modules.includes("events") && step.at === "home" && <CheckLink />}
    >
      <div aria-live="polite" className="flex w-full flex-1 flex-col items-center justify-center gap-6 px-5 pt-2 pb-10 *:w-full sm:gap-9 sm:px-9">
        {step.at === "home" && choice && (
          <>
            <KidsTitle>어느 것이 제일 좋아요?</KidsTitle>
            <div className="grid max-w-248 gap-3 sm:grid-cols-3 sm:gap-6">
              {choice.options.map((option, at) => (
                <button
                  key={at}
                  type="button"
                  disabled={busy}
                  className="press flex items-center gap-4 rounded-[2.25rem] bg-white px-5 py-4 text-left text-2xl leading-tight font-bold tracking-tight shadow-kids sm:min-h-80 sm:flex-col sm:justify-center sm:rounded-[3rem] sm:text-center sm:text-[2.125rem]"
                  onClick={() => choose(choice.id, at, option.emoji)}
                >
                  <span aria-hidden className="text-[4rem] leading-none sm:text-[8rem]">
                    {option.emoji}
                  </span>
                  {option.label}
                </button>
              ))}
            </div>
            <div className="flex max-w-fit flex-wrap justify-center gap-3 sm:gap-4">
              <Small emoji="👋" onClick={() => start("arrive")}>
                출석 체크
              </Small>
              <Small emoji="🎁" onClick={() => start("talents")}>
                달란트 적립
              </Small>
              {textbook}
            </div>
          </>
        )}
        {step.at === "home" && !choice && (
          <>
            <KidsTitle>안녕! 무엇을 할까요?</KidsTitle>
            <div className="grid max-w-240 gap-4 sm:grid-cols-2 sm:gap-8">
              <Big emoji="👋" onClick={() => start("arrive")}>
                출석 체크
              </Big>
              <Big emoji="🎁" onClick={() => start("talents")}>
                달란트 적립
              </Big>
            </div>
            {textbook}
          </>
        )}
        {step.at === "camera" && (
          <Camera
            onFound={(student, ticket) => replace({ at: "confirm", task: step.task, student, ticket })}
            onSkip={(note) => replace({ at: "grade", task: step.task, note })}
            onByName={() => push({ at: "grade", task: step.task })}
          />
        )}
        {step.at === "confirm" && (
          <Card emoji="🙂" title={`${step.student.name} 맞아요?`}>
            <div className="mt-6 grid grid-cols-2 gap-4">
              <button
                type="button"
                className="press min-h-20 rounded-[1.75rem] font-bold inset-ring-2 inset-ring-rim"
                onClick={() => push({ at: "grade", task: step.task })}
              >
                아니에요
              </button>
              <button
                type="button"
                disabled={busy}
                className="press min-h-20 rounded-[1.75rem] bg-button font-bold text-white"
                onClick={() => go(() => proceed(step.task, step.student, step.ticket))}
              >
                맞아요
              </button>
            </div>
          </Card>
        )}
        {step.at === "grade" && (
          <>
            {step.note && <p className="text-center font-bold">{step.note}</p>}
            <KidsTitle>몇 학년이에요?</KidsTitle>
            <div className="grid max-w-200 grid-cols-2 gap-4 sm:grid-cols-3 sm:gap-5">
              {church.grades.map((grade) => (
                <Tile
                  key={grade}
                  disabled={busy}
                  onClick={() =>
                    go(async () => [
                      ...trail,
                      { at: "name", task: step.task, students: await get<TabletStudent[]>(`/tablet/students?grade=${grade}`) },
                    ])
                  }
                >
                  {grade}학년
                </Tile>
              ))}
            </div>
          </>
        )}
        {step.at === "name" && (
          <>
            <KidsTitle>{step.students.length > 0 ? "이름을 눌러 주세요" : "선생님을 불러 주세요 🙋"}</KidsTitle>
            <div className="flex max-w-248 flex-wrap justify-center gap-4 sm:gap-5">
              {step.students.map((student) => (
                <Tile
                  key={student.id}
                  disabled={busy}
                  className="w-[calc(50%-0.5rem)] sm:w-56"
                  onClick={() =>
                    student.pictures
                      ? push({ at: "pictures", task: step.task, student, picked: [] })
                      : go(() => enter(step.task, student, null))
                  }
                >
                  {student.name}
                </Tile>
              ))}
            </div>
          </>
        )}
        {step.at === "pictures" && (
          <>
            <KidsTitle>{step.again ? "그림이 달라요. 다시 눌러 볼까요?" : `${step.student.name}의 그림 3개를 눌러 주세요`}</KidsTitle>
            <PicturePad disabled={busy} picked={step.picked} onPick={(picked) => pick(step, picked)} />
          </>
        )}
        {step.at === "arrived" && (
          <Card emoji="⭐" title={`${step.student.name}, 반가워요!`}>
            스티커 붙이러 가요!
            <Countdown />
          </Card>
        )}
        {step.at === "gifts" &&
          (step.talents.gifts.length === 0 ? (
            <Card emoji="😊" title="지금 받을 달란트가 없어요">
              {step.student.name}의 달란트는 {step.talents.balance}개예요
              <Countdown />
            </Card>
          ) : (
            <Card emoji="🎁" title={`${step.student.name}, 달란트가 왔어요!`}>
              <ul className="mb-6 space-y-2">
                {step.talents.gifts.map((gift) => (
                  <li key={gift.id}>
                    {gift.reason} <b>+{gift.amount}</b>
                  </li>
                ))}
              </ul>
              <button
                type="button"
                disabled={busy}
                className="press min-h-20 w-full rounded-[1.75rem] bg-button font-bold text-white"
                onClick={() =>
                  go(async () => {
                    const after = await call<WaitingTalents>("POST", `/tablet/talents/${step.student.id}/claim`, undefined, step.ticket);
                    return reach({ at: "claimed", student: step.student, balance: after.balance });
                  })
                }
              >
                달란트 적립
              </button>
            </Card>
          ))}
        {step.at === "claimed" && (
          <Card emoji="🎉" title="달란트를 받았어요!">
            {step.student.name}의 달란트는 이제 <b>{step.balance}개</b>예요
            <Countdown />
          </Card>
        )}
        {step.at === "picked" && (
          <Card emoji={step.emoji} title="골라 줘서 고마워요!">
            <Countdown />
          </Card>
        )}
        {step.at === "late" && (
          <Card emoji="😊" title="고르는 시간이 끝났어요">
            <Countdown />
          </Card>
        )}
        {step.at === "problem" && (
          <Card emoji="🙋" title="선생님을 불러 주세요">
            {step.message}
          </Card>
        )}
      </div>
    </Meadow>
  );
}

/** 선생님이 띄운 그림이 있는지 첫 화면에서만 몇 초마다 묻는다. */
function useChoice(asking: boolean) {
  const [choice, setChoice] = useState<Choice | null>(null);
  const ask = useCallback(async () => {
    if (asking) setChoice(await get<Choice | null>("/tablet/poll").catch(() => null));
  }, [asking]);
  useEffect(() => void ask(), [ask]);
  usePolling(ask, CHOICE_MS);
  return [choice, ask] as const;
}

const LOOK_MS = 8_000;
const PAUSE_MS = 300;
/** 이 횟수만큼 이어서 모르는 얼굴로 나오면 더 기다리지 않고 이름을 묻는다. */
const STRANGER_LIMIT = 4;

type Seen = "nobody" | "far" | "stranger" | "student";
interface Look {
  seen: Seen;
  student: Person | null;
  ticket: string;
}

const GUIDES: Record<Seen | "starting", string> = {
  starting: "카메라를 켜고 있어요",
  nobody: "얼굴을 보여 주세요",
  far: "조금 더 가까이 와 주세요",
  stranger: "그대로 앞을 봐 주세요",
  student: "찾았어요!",
};
const BY_NAME = "이름으로 찾아볼게요 😊";
const NO_CAMERA = "카메라가 쉬고 있어서 이름으로 찾아볼게요 😊";

/** 알아볼 때까지 이어서 확인하고, 시간이 지나면 이름 선택으로 넘어간다. */
function Camera({
  onFound,
  onSkip,
  onByName,
}: {
  onFound: (student: Person, ticket: string) => void;
  onSkip: (note: string) => void;
  onByName: () => void;
}) {
  const video = useRef<HTMLVideoElement>(null);
  const handlers = useRef({ onFound, onSkip });
  handlers.current = { onFound, onSkip };
  const [seen, setSeen] = useState<Seen | "starting">("starting");

  useEffect(() => {
    let live = true;
    let stream: MediaStream | null = null;
    const wait = (ms: number) => new Promise((done) => setTimeout(done, ms));

    const look = async () => {
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "user", width: 1280 } });
      if (!live) return stream.getTracks().forEach((track) => track.stop());
      const screen = video.current!;
      screen.srcObject = stream;
      await screen.play();
      setSeen("nobody");
      const until = Date.now() + LOOK_MS;
      let strangers = 0;
      while (live && Date.now() < until && strangers < STRANGER_LIMIT) {
        await wait(PAUSE_MS);
        const frame = new OffscreenCanvas(screen.videoWidth, screen.videoHeight);
        frame.getContext("2d")!.drawImage(screen, 0, 0);
        const body = new FormData();
        body.append("photo", await frame.convertToBlob({ type: "image/jpeg", quality: 0.9 }), "face.jpg");
        const result = await post<Look>("/tablet/identify", body);
        if (!live) return;
        setSeen(result.seen);
        if (result.student) return handlers.current.onFound(result.student, result.ticket);
        strangers = result.seen === "stranger" ? strangers + 1 : 0;
      }
      if (live) handlers.current.onSkip(BY_NAME);
    };
    look().catch(() => live && handlers.current.onSkip(NO_CAMERA));

    return () => {
      live = false;
      stream?.getTracks().forEach((track) => track.stop());
    };
  }, []);

  return (
    <>
      <KidsTitle>{GUIDES[seen]}</KidsTitle>
      <video
        ref={video}
        muted
        playsInline
        aria-label="내 얼굴"
        className="mx-auto aspect-square max-w-[44dvh] -scale-x-100 rounded-[3rem] bg-ink object-cover"
      />
      <button
        type="button"
        className="press mx-auto min-h-20 w-full max-w-md rounded-[2rem] bg-white font-bold shadow-kids"
        onClick={onByName}
      >
        ✍️ 이름 선택
      </button>
    </>
  );
}

/** 첫 화면으로 돌아가기까지 남은 시간. */
const Countdown = () => (
  <span aria-hidden className="mt-8 block h-3 overflow-hidden rounded-full bg-line">
    <span className="countdown block h-full rounded-full bg-main" style={{ animationDuration: `${DONE_MS}ms` }} />
  </span>
);

const Big = ({ emoji, children, onClick }: { emoji: string; children: string; onClick: () => void }) => (
  <button
    type="button"
    className="press flex flex-col items-center justify-center gap-4 rounded-[2.25rem] bg-white px-4 py-6 text-4xl leading-tight font-bold tracking-tight shadow-kids sm:rounded-[3rem] sm:pt-11 sm:pb-10 sm:text-[3.25rem]"
    onClick={onClick}
  >
    <span aria-hidden className="text-[5rem] leading-none sm:text-[8.5rem]">
      {emoji}
    </span>
    {children}
  </button>
);

const SMALL = "press flex min-h-16 items-center gap-3 rounded-full bg-white px-8 font-bold shadow-kids";
const Small = ({ emoji, children, onClick }: { emoji: string; children: string; onClick: () => void }) => (
  <button type="button" className={SMALL} onClick={onClick}>
    <span aria-hidden>{emoji}</span>
    {children}
  </button>
);

const Tile = ({ className = "", ...rest }: React.ButtonHTMLAttributes<HTMLButtonElement>) => (
  <button
    type="button"
    className={`press min-h-20 rounded-[2rem] bg-white px-3 text-2xl font-bold shadow-kids sm:min-h-32 sm:text-[2.125rem] ${className}`}
    {...rest}
  />
);

function Card({ emoji, title, children }: { emoji: string; title: string; children: ReactNode }) {
  return (
    <div className="max-w-176 rounded-[2.25rem] bg-white px-6 py-8 text-center text-2xl shadow-kids sm:rounded-[3rem] sm:px-18 sm:py-11 sm:text-3xl">
      <span aria-hidden className="block text-[5rem] leading-none sm:text-[7.5rem]">
        {emoji}
      </span>
      <h1 className="mt-5 mb-3 text-3xl leading-tight font-bold tracking-tight sm:text-[2.75rem]">{title}</h1>
      {children}
    </div>
  );
}
