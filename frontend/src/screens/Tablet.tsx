import { type ReactNode, useEffect, useRef, useState } from "react";
import { ApiError, type Church, type Person, type TabletStudent, type WaitingTalents, call, get, post } from "../api";
import { PicturePad } from "../pictures";
import { messageOf } from "../ui";

type Task = "arrive" | "talents";
type Step =
  | { at: "home" }
  | { at: "camera"; task: Task }
  | { at: "confirm"; task: Task; student: Person; ticket: string }
  | { at: "grade"; task: Task }
  | { at: "name"; task: Task; students: TabletStudent[] }
  | { at: "pictures"; task: Task; student: Person; again: boolean }
  | { at: "arrived"; student: Person }
  | { at: "gifts"; student: Person; ticket: string; talents: WaitingTalents }
  | { at: "claimed"; student: Person; balance: number }
  | { at: "problem"; message: string };

const IDLE_MS = 10_000;

export function TabletScreen({ church }: { church: Church }) {
  const [step, setStep] = useState<Step>({ at: "home" });
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (step.at === "home") return;
    let timer = setTimeout(() => setStep({ at: "home" }), IDLE_MS);
    const restart = () => {
      clearTimeout(timer);
      timer = setTimeout(() => setStep({ at: "home" }), IDLE_MS);
    };
    addEventListener("pointerdown", restart);
    addEventListener("scroll", restart, true);
    return () => {
      clearTimeout(timer);
      removeEventListener("pointerdown", restart);
      removeEventListener("scroll", restart, true);
    };
  }, [step]);

  const start = (task: Task) => setStep({ at: church.face_login ? "camera" : "grade", task });

  const go = async (next: () => Promise<Step>) => {
    setBusy(true);
    try {
      setStep(await next());
    } catch (error) {
      setStep({ at: "problem", message: messageOf(error) });
    } finally {
      setBusy(false);
    }
  };

  const proceed = async (task: Task, student: Person, ticket: string): Promise<Step> => {
    if (task === "arrive") {
      await call("POST", "/tablet/arrive", { student_id: student.id }, ticket);
      return { at: "arrived", student };
    }
    const talents = await call<WaitingTalents>("GET", `/tablet/talents/${student.id}`, undefined, ticket);
    return { at: "gifts", student, ticket, talents };
  };

  const enter = (task: Task, student: Person, pictures: number[] | null) =>
    go(async () => {
      let ticket: string;
      try {
        ({ ticket } = await post<{ ticket: string }>("/tablet/enter", { student_id: student.id, pictures }));
      } catch (error) {
        if (error instanceof ApiError && error.status === 403) return { at: "pictures", task, student, again: true };
        throw error;
      }
      return proceed(task, student, ticket);
    });

  return (
    <main className="flex min-h-dvh flex-col bg-main p-6 text-2xl sm:p-10">
      <div className="flex min-h-16 items-center justify-between">
        <p className="font-extrabold">{church.ministry}</p>
        {step.at !== "home" && (
          <button
            type="button"
            className="min-h-16 rounded-2xl bg-white px-8 font-bold"
            onClick={() => setStep({ at: "home" })}
          >
            🏠 처음으로
          </button>
        )}
      </div>
      <div aria-live="polite" className="mx-auto flex w-full max-w-4xl flex-1 flex-col justify-center gap-8 py-6">
        {step.at === "home" && (
          <div className="grid gap-6 md:grid-cols-2">
            <Big onClick={() => start("arrive")}>
              <span aria-hidden className="mb-8 block text-8xl leading-none">👋</span>왔어요
            </Big>
            <Big onClick={() => start("talents")}>
              <span aria-hidden className="mb-8 block text-8xl leading-none">🎁</span>달란트 받기
            </Big>
            <a
              href="#/textbook"
              className="flex min-h-24 items-center justify-center gap-4 rounded-[2.5rem] bg-white text-4xl font-extrabold md:col-span-2"
            >
              <span aria-hidden>🌱</span>새 친구 교재
            </a>
          </div>
        )}
        {step.at === "camera" && (
          <Camera
            onFound={(student, ticket) => setStep({ at: "confirm", task: step.task, student, ticket })}
            onSkip={() => setStep({ at: "grade", task: step.task })}
          />
        )}
        {step.at === "confirm" && (
          <Card emoji="🙂" title={`${step.student.name} 맞아요?`}>
            <div className="mt-6 grid grid-cols-2 gap-4">
              <button
                type="button"
                className="min-h-24 rounded-3xl border-2 border-line font-bold"
                onClick={() => setStep({ at: "grade", task: step.task })}
              >
                아니에요
              </button>
              <button
                type="button"
                disabled={busy}
                className="min-h-24 rounded-3xl bg-button font-bold text-white"
                onClick={() => go(() => proceed(step.task, step.student, step.ticket))}
              >
                맞아요
              </button>
            </div>
          </Card>
        )}
        {step.at === "grade" && (
          <>
            <Title>몇 학년이에요?</Title>
            <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
              {church.grades.map((grade) => (
                <Choice
                  key={grade}
                  disabled={busy}
                  onClick={() =>
                    go(async () => ({
                      at: "name",
                      task: step.task,
                      students: await get<TabletStudent[]>(`/tablet/students?grade=${grade}`),
                    }))
                  }
                >
                  {grade}학년
                </Choice>
              ))}
            </div>
          </>
        )}
        {step.at === "name" && (
          <>
            <Title>{step.students.length > 0 ? "이름을 눌러 주세요" : "선생님을 불러 주세요 🙋"}</Title>
            <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
              {step.students.map((student) => (
                <Choice key={student.id} disabled={busy} onClick={() =>
                    student.pictures
                      ? setStep({ at: "pictures", task: step.task, student, again: false })
                      : enter(step.task, student, null)
                  }
                >
                  {student.name}
                </Choice>
              ))}
            </div>
          </>
        )}
        {step.at === "pictures" && (
          <>
            <Title>{step.again ? "그림이 달라요. 다시 눌러 볼까요?" : `${step.student.name}의 그림 3개를 눌러 주세요`}</Title>
            <PicturePad disabled={busy} onPicked={(pictures) => enter(step.task, step.student, pictures)} />
          </>
        )}
        {step.at === "arrived" && (
          <Card emoji="⭐" title={`${step.student.name}, 반가워요!`}>
            스티커 붙이러 가요!
          </Card>
        )}
        {step.at === "gifts" &&
          (step.talents.gifts.length === 0 ? (
            <Card emoji="😊" title="지금 받을 달란트가 없어요">
              {step.student.name}의 달란트는 {step.talents.balance}개예요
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
                className="min-h-24 w-full rounded-3xl bg-button text-4xl font-extrabold text-white"
                onClick={() =>
                  go(async () => {
                    const after = await call<WaitingTalents>(
                      "POST",
                      `/tablet/talents/${step.student.id}/claim`,
                      undefined,
                      step.ticket,
                    );
                    return { at: "claimed", student: step.student, balance: after.balance };
                  })
                }
              >
                받기
              </button>
            </Card>
          ))}
        {step.at === "claimed" && (
          <Card emoji="🎉" title="달란트를 받았어요!">
            {step.student.name}의 달란트는 이제 <b>{step.balance}개</b>예요
          </Card>
        )}
        {step.at === "problem" && (
          <Card emoji="🙋" title="선생님을 불러 주세요">
            {step.message}
          </Card>
        )}
      </div>
    </main>
  );
}

const TRIES = 5;

/** 1초마다 한 장씩 확인하고, 알아보지 못하면 이름 선택으로 넘어간다. */
function Camera({ onFound, onSkip }: { onFound: (student: Person, ticket: string) => void; onSkip: () => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const handlers = useRef({ onFound, onSkip });
  handlers.current = { onFound, onSkip };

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
      for (let turn = 0; turn < TRIES && live; turn++) {
        await wait(1000);
        const frame = new OffscreenCanvas(screen.videoWidth, screen.videoHeight);
        frame.getContext("2d")!.drawImage(screen, 0, 0);
        const body = new FormData();
        body.append("photo", await frame.convertToBlob({ type: "image/jpeg", quality: 0.9 }), "face.jpg");
        const { student, ticket } = await post<{ student: Person | null; ticket: string }>("/tablet/identify", body);
        if (student && live) return handlers.current.onFound(student, ticket);
      }
      if (live) handlers.current.onSkip();
    };
    look().catch(() => live && handlers.current.onSkip());

    return () => {
      live = false;
      stream?.getTracks().forEach((track) => track.stop());
    };
  }, []);

  return (
    <>
      <Title>얼굴을 보여 주세요</Title>
      <video
        ref={video}
        muted
        playsInline
        aria-label="내 얼굴"
        className="mx-auto aspect-square w-[min(100%,50dvh)] -scale-x-100 rounded-[2.5rem] bg-ink object-cover"
      />
      <button
        type="button"
        className="mx-auto min-h-24 w-full max-w-lg rounded-3xl bg-white font-bold"
        onClick={onSkip}
      >
        ✍️ 이름으로 찾기
      </button>
    </>
  );
}

const Title = ({ children }: { children: ReactNode }) => (
  <h1 className="text-center text-4xl font-extrabold sm:text-5xl">{children}</h1>
);

const Big = (props: React.ButtonHTMLAttributes<HTMLButtonElement>) => (
  <button type="button" className="min-h-72 space-y-6 rounded-[2.5rem] bg-white text-5xl font-extrabold" {...props} />
);

const Choice = (props: React.ButtonHTMLAttributes<HTMLButtonElement>) => (
  <button type="button" className="min-h-24 rounded-3xl bg-white px-3 text-3xl font-bold" {...props} />
);

function Card({ emoji, title, children }: { emoji: string; title: string; children: ReactNode }) {
  return (
    <div className="rounded-[2.5rem] bg-white p-10 text-center text-3xl">
      <span aria-hidden className="block text-8xl">
        {emoji}
      </span>
      <h1 className="mt-6 mb-4 text-4xl font-extrabold">{title}</h1>
      {children}
    </div>
  );
}
