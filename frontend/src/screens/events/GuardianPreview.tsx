import { useEffect, useRef, useState } from "react";
import type { Church } from "../../api";
import { EventSteps, stepsOf } from "../../outside/EventForm";
import { Actions, Button, Dialog, useToast } from "../../ui";
import type { Signup } from "./event";

/** 미리보기에만 쓰는 견본. 실제 목록은 신청 화면이 서버에서 읽는다. */
const FOODS = ["달걀", "우유", "땅콩", "밀", "새우", "복숭아"];

type Shown = Pick<Signup, "name" | "starts_on" | "ends_on" | "place" | "price" | "closes_on" | "note" | "asks" | "meals">;

/** 신청을 시작하기 전에 보호자의 휴대폰 화면을 그대로 넘겨 본다. */
export const GuardianPreview = ({ signup, onClose, church, grades }: { signup: Shown; onClose: () => void; church: Pick<Church, "name" | "ministry">; grades: number[] }) => (
  <Dialog title="보호자 화면 미리보기" onClose={onClose}>
    <Phone signup={signup} church={church} grades={grades} onClose={onClose} />
  </Dialog>
);

function Phone({ signup, church, grades, onClose }: Parameters<typeof GuardianPreview>[0]) {
  const [step, setStep] = useState(1);
  const frame = useRef<HTMLDivElement>(null);
  const toast = useToast();
  useEffect(() => {
    frame.current?.scrollTo(0, 0);
  }, [step]);
  const { asks, meals } = signup;
  const last = stepsOf({ asks, meals }).length;
  return (
    <>
      <p className="-mt-2 mb-4 text-soft">눌러 보아도 신청되지 않습니다. 빈칸이 있어도 다음 화면으로 넘어갑니다.</p>
      <div
        ref={frame}
        data-phone
        className="mx-auto h-(--frame) max-w-98 overflow-x-hidden overflow-y-auto overscroll-contain rounded-[1.75rem] shadow-[0_0_0_1px_var(--color-rim),var(--shadow-lift)] [--frame:min(38rem,56dvh)] [&_.min-h-dvh]:min-h-(--frame)"
      >
        <EventSteps
          preview
          church={church}
          info={{ name: signup.name, price: signup.price ?? 0, closes_on: signup.closes_on ?? signup.starts_on, note: signup.note ?? "", grades, event: { ...signup, allergies: FOODS, full: false } }}
          step={step}
          back={(to) => () => setStep(to)}
          go={setStep}
          onSend={() => toast({ text: "미리보기에서는 신청되지 않습니다. 실제 화면에서는 신청 번호와 입금 계좌가 나옵니다." })}
        />
      </div>
      <Actions>
        <span className="mr-auto self-center text-soft" aria-live="polite">
          {last}장 중 {step}장
        </span>
        <Button tone="plain" onClick={onClose}>
          닫기
        </Button>
      </Actions>
    </>
  );
}
