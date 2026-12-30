import { type InputHTMLAttributes, type ReactNode, createContext, useContext, useEffect, useState } from "react";
import { Icon } from "./icons";

/** 이 시간 동안 만지지 않으면 저절로 가린다. */
const IDLE_MS = 3 * 60_000;
const TOUCHES = ["pointerdown", "keydown", "wheel", "touchmove"] as const;

const Hidden = createContext({ hidden: false, setHidden: (_: boolean) => {} });
export const useHidden = () => useContext(Hidden).hidden;

export function HiddenHost({ children }: { children: ReactNode }) {
  const [hidden, setHidden] = useState(false);
  useEffect(() => {
    let last = Date.now();
    const touched = () => {
      last = Date.now();
    };
    // 기기가 잠든 동안에는 타이머가 멈추므로 지난 시각과 비교한다.
    const timer = setInterval(() => Date.now() - last >= IDLE_MS && setHidden(true), 1000);
    TOUCHES.forEach((name) => addEventListener(name, touched, { passive: true, capture: true }));
    return () => {
      clearInterval(timer);
      TOUCHES.forEach((name) => removeEventListener(name, touched, { capture: true }));
    };
  }, []);
  return <Hidden value={{ hidden, setHidden }}>{children}</Hidden>;
}

export function HideToggle({ className = "" }: { className?: string }) {
  const { hidden, setHidden } = useContext(Hidden);
  return (
    <button
      type="button"
      aria-pressed={hidden}
      className={`press flex min-h-11 items-center gap-2 rounded-xl px-3 whitespace-nowrap text-soft hover:bg-leaf aria-pressed:bg-leaf aria-pressed:text-button ${className}`}
      onClick={() => setHidden(!hidden)}
    >
      <Icon name={hidden ? "eye" : "eye-off"} />
      {hidden ? "이름 표시" : "이름 가림"}
    </button>
  );
}

/** 이름, 기록, 연락처를 감싼다. 가리면 글자 대신 막대만 화면에 남는다. */
export const Private = ({ children, wide = false }: { children: ReactNode; wide?: boolean }) =>
  useHidden() ? (
    <span role="img" aria-label="가린 내용" className={`inline-block h-4 rounded-lg bg-leaf-deep align-[-0.1em] ${wide ? "w-full max-w-64" : "w-18"}`} />
  ) : (
    children
  );

/** 화면을 읽어 주는 글자에 이름을 넣을 때 쓴다. */
export function useNameFor() {
  const hidden = useHidden();
  return (name: string) => (hidden ? "가린 이름" : name);
}

/** 아이 이름이나 기록을 적는 칸. 가려도 적던 글은 바깥 상태에 그대로 남는다. */
export const PrivateInput = ({ className = "field", ...rest }: InputHTMLAttributes<HTMLInputElement>) =>
  useHidden() ? (
    <span className={`${className} flex items-center`}>{rest.value ? <Private>{null}</Private> : null}</span>
  ) : (
    <input autoComplete="off" className={className} {...rest} />
  );
