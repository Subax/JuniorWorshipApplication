import { type ReactNode, useState } from "react";
import { type Attendee, type FirstStep, type Me, type MyScreen, call } from "../api";
import { Mark } from "../icons";
import { TEXT_SIZES, saveTextSize, textSize, useWidth } from "../screen";
import { Actions, Button, Choices, ToastHost, useAction } from "../ui";
import { AttendanceRow } from "./Attendance";

const STEPS: { step: FirstStep; title: string }[] = [
  { step: "profile", title: "이름과 반 확인" },
  { step: "text_size", title: "글자 크기" },
  { step: "practice", title: "출석 연습" },
];

interface Props {
  me: Me;
  screen: MyScreen;
  /** 내 설정에서 다시 연 안내. 이미 마친 단계도 처음부터 보여 준다. */
  again: boolean;
  onScreen: (screen: MyScreen) => void;
  onDone: () => void;
}

/** 처음 로그인한 선생님이 보는 세 단계 안내. */
export const FirstSteps = (props: Props) => {
  const { phone } = useWidth();
  return (
    <div data-tight data-phone={phone || undefined}>
      <ToastHost>
        <Steps {...props} />
      </ToastHost>
    </div>
  );
};

function Steps({ me, screen, again, onScreen, onDone }: Props) {
  const [at, setAt] = useState(() => (again ? 0 : Math.max(0, STEPS.findIndex(({ step }) => step === screen.next_step))));
  const { busy, run } = useAction();
  const finish = (step: FirstStep) => call<MyScreen>("PUT", "/me/screen", { step });
  const { step, title } = STEPS[at]!;

  const next = () =>
    run(async () => {
      const saved = await finish(step);
      if (at + 1 < STEPS.length) return setAt(at + 1);
      onScreen(saved);
      onDone();
    });
  const skip = () =>
    run(async () => {
      // 저장하지 못해도 앱을 쓰는 데에는 지장이 없으므로 그냥 넘어간다.
      for (const left of STEPS.slice(at)) await finish(left.step).catch(() => undefined);
      onScreen({ ...screen, next_step: null });
      onDone();
    });

  return (
    <main className="light flex min-h-dvh flex-col items-center justify-center px-4 py-8 phone:px-2">
      <section className="card w-full max-w-152 p-8 phone:p-5" aria-label="처음 사용 안내">
        <div className="flex min-h-11 items-center gap-2">
          <Mark className="size-8" />
          <p className="mr-auto text-soft">
            {STEPS.length}단계 중 {at + 1}단계
          </p>
          <Button tone="text" disabled={busy} onClick={skip}>
            건너뛰기
          </Button>
        </div>
        <h1 className="mt-4 text-[1.875rem] leading-tight font-bold tracking-tight">{title}</h1>
        <div className="mt-4">
          {step === "profile" && <Profile me={me} classes={screen.classes} />}
          {step === "text_size" && <Size />}
          {step === "practice" && <Practice />}
        </div>
        <Actions>
          {at > 0 && (
            <Button tone="plain" disabled={busy} onClick={() => setAt(at - 1)}>
              이전
            </Button>
          )}
          <Button disabled={busy} onClick={next}>
            {at + 1 < STEPS.length ? "다음" : "안내 완료"}
          </Button>
        </Actions>
      </section>
    </main>
  );
}

const Line = ({ name, children }: { name: string; children: ReactNode }) => (
  <div className="grid grid-cols-[6rem_1fr] items-center gap-3 border-b border-line py-3">
    <dt className="text-soft">{name}</dt>
    <dd className="text-lg font-semibold">{children}</dd>
  </div>
);

const Profile = ({ me, classes }: { me: Me; classes: string[] }) => (
  <>
    <p>{me.name} 선생님, 반갑습니다. 아래 내용이 맞는지 확인해 주세요.</p>
    <dl className="mt-4 border-t border-line">
      <Line name="이름">{me.name}</Line>
      <Line name="담임 반">{classes.length > 0 ? classes.join(", ") : "없음"}</Line>
    </dl>
    <p className="mt-4 text-soft">다른 내용이 있으면 관리자 선생님에게 알려 주세요.</p>
  </>
);

function Size() {
  const [size, setSize] = useState(() => TEXT_SIZES.find((each) => each.px === textSize())?.size ?? null);
  const { run } = useAction();
  return (
    <>
      <Choices
        label="읽기 편한 크기를 선택해 주세요."
        options={TEXT_SIZES.map((each) => ({ value: each.size, label: each.label }))}
        value={size}
        onChange={(next) => {
          setSize(next);
          void run(async () => {
            await saveTextSize(next);
          });
        }}
      />
      <div className="mt-5 rounded-2xl bg-paper p-5">
        <p className="text-xl font-bold">10명 중 8명 출석</p>
        <p className="text-soft">이 글이 편하게 읽히면 됩니다. 다른 기기에서 로그인해도 같은 크기로 보입니다.</p>
      </div>
    </>
  );
}

const PRETEND: Attendee[] = ["가상 하늘", "가상 바다", "가상 노을"].map((name, index) => ({
  id: index,
  name,
  grade: 1,
  state: null,
  attitude: null,
  class_name: "연습 반",
  mine: true,
}));

function Practice() {
  const [students, setStudents] = useState(PRETEND);
  const change = (id: number, mark: Partial<Attendee>) =>
    setStudents(students.map((student) => (student.id === id ? { ...student, ...mark } : student)));
  const left = students.filter((student) => student.state === null).length;
  return (
    <>
      <p>가상 아이 세 명의 출석을 눌러 보세요. 연습이라서 저장되지 않습니다.</p>
      <ul className="mt-4 divide-y divide-line border-y border-line">
        {students.map((student) => (
          <AttendanceRow
            key={student.id}
            student={student}
            onState={(state) => change(student.id, { state })}
            onAttitude={(attitude) => change(student.id, { attitude })}
          />
        ))}
      </ul>
      <p aria-live="polite" className="mt-4 font-semibold">
        {left > 0 ? `미입력 ${left}명` : "모두 입력했습니다. 주일에도 이렇게 누르면 됩니다."}
      </p>
      <p className="text-soft">잘못 눌렀으면 다른 버튼을 누르고, 같은 버튼을 한 번 더 누르면 지워집니다.</p>
    </>
  );
}
