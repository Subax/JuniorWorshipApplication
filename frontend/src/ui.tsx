import { createContext, useCallback, useContext, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { ApiError, get } from "./api";
import { Icon, type IconName, Mark } from "./icons";

type Load<T> = { state: "loading" } | { state: "failed"; message: string } | { state: "ready"; data: T };

/** 두 번째 값을 부르면 다시 읽는다. 읽는 동안에는 이전 내용이 그대로 보인다. */
export function useLoad<T>(path: string): [Load<T>, () => Promise<void>] {
  const [load, setLoad] = useState<Load<T>>({ state: "loading" });
  const latest = useRef(0);
  const reload = useCallback(() => {
    const turn = ++latest.current;
    return get<T>(path).then(
      (data) => {
        if (turn === latest.current) setLoad({ state: "ready", data });
      },
      (error: unknown) => {
        if (turn === latest.current) setLoad({ state: "failed", message: messageOf(error) });
      },
    );
  }, [path]);
  useEffect(() => {
    setLoad({ state: "loading" });
    void reload();
  }, [reload]);
  return [load, reload];
}

export const messageOf = (error: unknown) =>
  error instanceof ApiError ? error.message : "예상하지 못한 문제가 생겼습니다. 다시 시도해 주세요.";

export function Loaded<T>({ load, retry, children }: { load: Load<T>; retry: () => void; children: (data: T) => ReactNode }) {
  if (load.state === "loading") return <Notice title="불러오는 중" />;
  if (load.state === "failed")
    return (
      <Notice icon="triangle-alert" title={load.message}>
        <Button tone="plain" onClick={retry}>
          다시 시도
        </Button>
      </Notice>
    );
  return children(load.data);
}

export function Notice({ icon, title, children }: { icon?: IconName; title: string; children?: ReactNode }) {
  return (
    <div role="status" className="flex flex-1 flex-col items-center justify-center gap-4 px-6 py-16 text-center">
      {icon ? <Icon name={icon} className="size-9 text-button" /> : <Mark className="size-9" />}
      <p className="max-w-sm text-lg font-semibold">{title}</p>
      {children}
    </div>
  );
}

const TONES = {
  /** 한 화면에 하나만 쓴다. */
  solid: "bg-button px-5.5 text-white hover:bg-button-dark",
  plain: "bg-white px-4.5 text-ink inset-ring inset-ring-rim hover:bg-paper",
  text: "px-3 text-button hover:bg-leaf",
  danger: "bg-white px-4.5 text-danger inset-ring inset-ring-danger",
};
type Tone = keyof typeof TONES;
const SHAPE = "press inline-flex min-h-11.5 items-center justify-center gap-2 rounded-xl font-semibold whitespace-nowrap";

export function Button({
  tone = "solid",
  icon,
  className = "",
  children,
  ...rest
}: { tone?: Tone; icon?: IconName } & React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button type="button" className={`${SHAPE} ${TONES[tone]} ${className}`} {...rest}>
      {icon && <Icon name={icon} className="size-4.5" />}
      {children}
    </button>
  );
}

/** 버튼 모양의 링크. 바깥 주소는 새 창으로 연다. */
export function LinkButton({
  href,
  icon,
  children,
  className = "",
  tone = "plain",
}: {
  href: string;
  icon?: IconName;
  children: ReactNode;
  className?: string;
  tone?: Tone;
}) {
  const outside = href.startsWith("http") && { target: "_blank", rel: "noreferrer" };
  return (
    <a href={href} {...outside} className={`${SHAPE} ${TONES[tone]} ${className}`}>
      {icon && <Icon name={icon} className="size-4.5" />}
      {children}
    </a>
  );
}

export function Field({ label, hint, ...input }: { label: string; hint?: string } & React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <label className="block">
      <span className="font-semibold">{label}</span>
      <input className="field mt-1" {...input} />
      {hint && <span className="mt-1 block text-base text-soft">{hint}</span>}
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
            className="press flex min-h-11.5 min-w-12 flex-1 items-center justify-center rounded-xl px-3 font-semibold whitespace-nowrap inset-ring inset-ring-rim has-checked:bg-leaf-deep has-checked:inset-ring-button has-focus-visible:outline-3"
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

export function Section({ title, icon, action, children }: { title: string; icon?: IconName; action?: ReactNode; children: ReactNode }) {
  return (
    <section className="mt-7 first:mt-0">
      <div className="mb-2 flex min-h-11 items-center gap-2">
        {icon && <Icon name={icon} className="size-5.5 text-button" />}
        <h2 className="mr-auto text-xl font-bold tracking-tight">{title}</h2>
        {action}
      </div>
      {children}
    </section>
  );
}

/** 화면 가운데에 뜨는 창. 휴대폰에서는 아래에서 올라온다. */
export function Dialog({ title, wide = false, onClose, children }: { title: string; wide?: boolean; onClose: () => void; children: ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => dialog.current?.showModal(), []);
  return (
    <dialog
      ref={dialog}
      aria-label={title}
      onClose={onClose}
      className={`rise m-auto max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] overflow-y-auto rounded-[1.75rem] bg-white p-7 text-ink shadow-float phone:mb-0 phone:w-full phone:max-w-none phone:rounded-b-none phone:p-5 ${wide ? "max-w-2xl" : "max-w-lg"}`}
    >
      {/* 창이 떠 있는 동안에는 바깥의 알림이 가려진다. 안쪽 내용이 부르는 알림은 창 안에 띄운다. */}
      <ToastHost>
        <h2 className="mb-4 text-[1.375rem] leading-snug font-bold tracking-tight">{title}</h2>
        {children}
      </ToastHost>
    </dialog>
  );
}

/** 창 아래쪽의 버튼 줄. */
export const Actions = ({ children }: { children: ReactNode }) => (
  <div className="mt-6 flex justify-end gap-2 phone:*:flex-1">{children}</div>
);

/** 지우거나 끊는 일은 이유를 보여 주고 한 번 더 확인한다. onConfirm이 끝나면 부른 쪽에서 창을 닫는다. */
export function Confirm({ title, onClose, ...body }: { title: string; onClose: () => void } & Omit<Parameters<typeof ConfirmBody>[0], "onClose">) {
  return (
    <Dialog title={title} onClose={onClose}>
      <ConfirmBody {...body} onClose={onClose} />
    </Dialog>
  );
}

function ConfirmBody({
  action,
  children,
  onConfirm,
  onClose,
}: {
  action: string;
  children: ReactNode;
  onConfirm: () => Promise<void>;
  onClose: () => void;
}) {
  const { busy, run } = useAction();
  return (
    <>
      {children}
      <Actions>
        <Button tone="plain" autoFocus onClick={onClose}>
          취소
        </Button>
        <Button tone="danger" disabled={busy} onClick={() => run(onConfirm)}>
          {action}
        </Button>
      </Actions>
    </>
  );
}

interface Toast {
  text: ReactNode;
  undo?: () => void;
}
const UNDO_MS = 8_000;
const TOLD_MS = 5_000;
const ToastContext = createContext<(toast: Toast) => void>(() => undefined);
export const useToast = () => useContext(ToastContext);

export function ToastHost({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<(Toast & { id: number }) | null>(null);
  const count = useRef(0);
  const show = useCallback((next: Toast) => setToast({ ...next, id: ++count.current }), []);
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), toast.undo ? UNDO_MS : TOLD_MS);
    return () => clearTimeout(timer);
  }, [toast]);
  return (
    <ToastContext value={show}>
      {children}
      <div
        aria-live="polite"
        className="pointer-events-none fixed right-5.5 bottom-26 z-50 max-w-[min(24rem,calc(100vw-1.5rem))] phone:inset-x-3 phone:bottom-38 phone:mx-auto phone:w-fit"
      >
        {toast && (
          <div
            key={toast.id}
            className="rise pointer-events-auto relative flex min-h-14 items-center gap-3 overflow-hidden rounded-2xl bg-ink py-1.5 pr-2 pl-5 leading-snug font-semibold text-white shadow-float"
          >
            <span className="py-1 pr-3">{toast.text}</span>
            {toast.undo && (
              <>
                <button
                  type="button"
                  className="press flex min-h-11 items-center gap-1.5 rounded-xl px-3.5 whitespace-nowrap text-leaf-deep hover:bg-white/10"
                  onClick={() => {
                    toast.undo?.();
                    setToast(null);
                  }}
                >
                  <Icon name="undo-2" className="size-4.5" />
                  실행 취소
                </button>
                <span
                  aria-hidden
                  className="countdown absolute inset-x-0 bottom-0 h-0.75 bg-main"
                  style={{ animationDuration: `${UNDO_MS}ms` }}
                />
              </>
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
/** 요일 없이 "2019년 5월 14일". */
export const plainDate = (iso: string) => koreanDate(iso).replace(/ \(.*/, "");
export const monthDay = (iso: string) => plainDate(iso).slice(6);
/** 저장된 시각을 "12월 29일 오후 3:21"로 바꾼다. */
export const momentOf = (at: string) =>
  new Date(at).toLocaleString("ko-KR", { month: "long", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: "Asia/Seoul" });
