import { type ReactNode, useEffect, useState } from "react";
import { type Church, type Person, type WaitingTalents, get, post } from "../api";
import { messageOf } from "../ui";

type Task = "arrive" | "talents";
type Step =
  | { at: "home" }
  | { at: "grade"; task: Task }
  | { at: "name"; task: Task; students: Person[] }
  | { at: "arrived"; student: Person }
  | { at: "gifts"; student: Person; talents: WaitingTalents }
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

  const choose = (task: Task, student: Person) =>
    go(async () => {
      if (task === "arrive") {
        await post("/tablet/arrive", { student_id: student.id });
        return { at: "arrived", student };
      }
      return { at: "gifts", student, talents: await get<WaitingTalents>(`/tablet/talents/${student.id}`) };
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
            <Big onClick={() => setStep({ at: "grade", task: "arrive" })}>
              <span aria-hidden className="mb-8 block text-8xl leading-none">👋</span>왔어요
            </Big>
            <Big onClick={() => setStep({ at: "grade", task: "talents" })}>
              <span aria-hidden className="mb-8 block text-8xl leading-none">🎁</span>달란트 받기
            </Big>
          </div>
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
                      students: await get<Person[]>(`/tablet/students?grade=${grade}`),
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
                <Choice key={student.id} disabled={busy} onClick={() => choose(step.task, student)}>
                  {student.name}
                </Choice>
              ))}
            </div>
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
                    const after = await post<WaitingTalents>(`/tablet/talents/${step.student.id}/claim`);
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
