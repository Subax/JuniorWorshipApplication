import { useRef, useState } from "react";
import { Icon } from "../icons";
import { Button, useLoad } from "../ui";

const LEAST = 4;
const MOST = 8;
const DIGITS = ["1", "2", "3", "4", "5", "6", "7", "8", "9"];

/** 공용 비밀번호를 물을 수 있는지. 정하지 않았거나 잠겼거나 읽지 못했으면 선생님의 비밀번호를 묻는다. */
export function usePin() {
  const [load, reload] = useLoad<{ set: boolean; locked: boolean }>("/tablet/pin");
  const { set, locked } = load.state === "ready" ? load.data : { set: false, locked: false };
  return { reading: load.state === "loading", usable: set && !locked, locked: set && locked, reload };
}

/** 태블릿 공용 비밀번호를 누르는 숫자 자판. 누른 숫자는 별표로만 보인다. onEnter가 끝나면 비우고 다시 받는다. */
export function PinPad({ busy, onEnter }: { busy: boolean; onEnter: (pin: string) => Promise<void> }) {
  const [pin, setPin] = useState("");
  const box = useRef<HTMLInputElement>(null);
  const press = (digit: string) => setPin((now) => (busy || now.length >= MOST ? now : now + digit));
  const erase = () => setPin((now) => now.slice(0, -1));
  const key = "press min-h-16 rounded-2xl bg-white text-2xl font-semibold tabular-nums inset-ring inset-ring-rim hover:bg-paper";
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (busy || pin.length < LEAST) return;
        void onEnter(pin).then(() => {
          setPin("");
          box.current?.focus(); // 누른 '확인'이 꺼지면서 초점을 잃어도 자판으로 이어서 적게 한다.
        });
      }}
      onKeyDown={(event) => {
        if (/^\d$/.test(event.key)) press(event.key);
        else if (event.key === "Backspace") erase();
      }}
    >
      {/* 화면 자판과 저장된 비밀번호가 나오지 않도록 글자를 적지 않는 칸으로 둔다. */}
      <input
        ref={box}
        readOnly
        autoFocus
        autoComplete="off"
        aria-label={`공용 비밀번호, ${pin.length}자리 입력함`}
        className="field mb-3 min-h-15 text-center text-3xl tracking-[0.4em]"
        value={"*".repeat(pin.length)}
      />
      <div role="group" aria-label="숫자 자판" className="grid grid-cols-3 gap-2.5">
        {DIGITS.map((digit) => (
          <button key={digit} type="button" className={key} onClick={() => press(digit)}>
            {digit}
          </button>
        ))}
        <button type="button" className={`${key} flex items-center justify-center gap-1.5 text-lg!`} disabled={pin === ""} onClick={erase}>
          <Icon name="chevron-left" className="size-5" />
          지우기
        </button>
        <button type="button" className={key} onClick={() => press("0")}>
          0
        </button>
        <Button type="submit" disabled={busy || pin.length < LEAST} className="min-h-16 rounded-2xl! text-lg">
          확인
        </Button>
      </div>
    </form>
  );
}
