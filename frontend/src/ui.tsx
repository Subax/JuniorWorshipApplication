import { createContext, useCallback, useContext, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { ApiError, get } from "./api";

export type Load<T> = { state: "loading" } | { state: "failed"; message: string } | { state: "ready"; data: T };

export function useLoad<T>(path: string): [Load<T>, () => void] {
  const [load, setLoad] = useState<Load<T>>({ state: "loading" });
  const latest = useRef(0);
  const reload = useCallback(() => {
    const turn = ++latest.current;
    get<T>(path).then(
      (data) => turn === latest.current && setLoad({ state: "ready", data }),
      (error: unknown) => turn === latest.current && setLoad({ state: "failed", message: messageOf(error) }),
    );
  }, [path]);
  useEffect(() => {
    setLoad({ state: "loading" });
    reload();
  }, [reload]);
  return [load, reload];
}

export const messageOf = (error: unknown) =>
  error instanceof ApiError ? error.message : "예상하지 못한 문제가 생겼습니다. 다시 시도해 주세요.";

export function Loaded<T>({ load, retry, children }: { load: Load<T>; retry: () => void; children: (data: T) => ReactNode }) {
  if (load.state === "loading") return <Notice emoji="⏳" title="불러오는 중" />;
  if (load.state === "failed")
    return (
      <Notice emoji="😥" title={load.message}>
        <Button onClick={retry}>다시 시도</Button>
      </Notice>
    );
  return children(load.data);
}

export function Notice({ emoji, title, children }: { emoji: string; title: string; children?: ReactNode }) {
  return (
    <div role="status" className="flex flex-col items-center gap-4 px-6 py-16 text-center">
      <span aria-hidden className="text-5xl">
        {emoji}
      </span>
      <p className="max-w-sm text-lg font-semibold">{title}</p>
      {children}
    </div>
  );
}

const TONES = {
  solid: "bg-button text-white",
  plain: "border border-line bg-white text-ink",
  danger: "border border-danger bg-white text-danger",
};

export function Button({
  tone = "solid",
  className = "",
  ...rest
}: { tone?: keyof typeof TONES } & React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      type="button"
      className={`press min-h-12 rounded-xl px-5 font-semibold disabled:opacity-50 ${TONES[tone]} ${className}`}
      {...rest}
    />
  );
}

export function LinkButton({ href, children, tone = "solid" }: { href: string; children: ReactNode; tone?: keyof typeof TONES }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className={`inline-flex min-h-12 items-center justify-center rounded-xl px-5 font-semibold ${TONES[tone]}`}
    >
      {children}
    </a>
  );
}

export function Field({ label, hint, ...input }: { label: string; hint?: string } & React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <label className="block">
      <span className="font-semibold">{label}</span>
      <input className="mt-1 block min-h-12 w-full rounded-xl border border-line bg-white px-4 text-base" {...input} />
      {hint && <span className="mt-1 block text-sm text-soft">{hint}</span>}
    </label>
  );
}

export function Choices<T extends string | number>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: { value: T; label: string }[];
  value: T | null;
  onChange: (value: T) => void;
}) {
  const group = useId();
  return (
    <fieldset>
      <legend className="font-semibold">{label}</legend>
      <div className="mt-1 flex flex-wrap gap-2">
        {options.map((option) => (
          <label
            key={option.value}
            className="flex min-h-12 min-w-12 flex-1 items-center justify-center rounded-xl border border-line px-3 font-semibold whitespace-nowrap has-checked:border-main has-checked:bg-main has-focus-visible:outline-3"
          >
            <input
              type="radio"
              name={group}
              className="sr-only"
              checked={value === option.value}
              onChange={() => onChange(option.value)}
            />
            {option.label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mt-8 first:mt-0">
      <h2 className="mb-3 text-xl font-bold">{title}</h2>
      {children}
    </section>
  );
}

interface Toast {
  text: string;
  undo?: () => void;
}
const ToastContext = createContext<(toast: Toast) => void>(() => undefined);
export const useToast = () => useContext(ToastContext);

export function ToastHost({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<Toast | null>(null);
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 5000);
    return () => clearTimeout(timer);
  }, [toast]);
  return (
    <ToastContext value={setToast}>
      {children}
      <div aria-live="polite" className="pointer-events-none fixed inset-x-0 top-4 z-50 flex justify-center px-4">
        {toast && (
          <div className="pointer-events-auto flex items-center gap-4 rounded-xl bg-ink px-5 py-3 font-semibold text-white">
            {toast.text}
            {toast.undo && (
              <button
                type="button"
                className="min-h-10 underline"
                onClick={() => {
                  toast.undo?.();
                  setToast(null);
                }}
              >
                되돌리기
              </button>
            )}
          </div>
        )}
      </div>
    </ToastContext>
  );
}

/** 서버에 변경을 보내고, 실패하면 이유를 알림으로 보여 준다. */
export function useAction() {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    try {
      await work();
    } catch (error) {
      toast({ text: messageOf(error) });
    } finally {
      setBusy(false);
    }
  };
  return { busy, run };
}

export const todayInKorea = () => new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Seoul" });

const WEEKDAYS = "일월화수목금토";
export function koreanDate(iso: string): string {
  const [year, month, day] = iso.split("-").map(Number) as [number, number, number];
  return `${year}년 ${month}월 ${day}일 (${WEEKDAYS[new Date(year, month - 1, day).getDay()]})`;
}
export const shortDate = (iso: string) => koreanDate(iso).slice(6);
