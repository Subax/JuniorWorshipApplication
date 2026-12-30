import { createContext, useCallback, useContext, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { ApiError, get, isAway } from "./api";
import { Icon, type IconName, Mark } from "./icons";
import { Curtain, Loading, Together, useHold } from "./loading";
import { useOpens } from "./modules";

type Load<T> = { state: "loading" } | { state: "failed"; message: string; away: boolean } | { state: "ready"; data: T };

const LOADING = { state: "loading" } as const;

/** 두 번째 값을 부르면 다시 읽는다. 읽는 동안에는 이전 내용이 그대로 보인다. 화면을 처음 열 때의 읽기는 모두 끝난 뒤에 함께 보인다. */
export function useLoad<T>(path: string): [Load<T>, () => Promise<void>] {
  const [found, setFound] = useState<{ path: string; load: Load<T> }>({ path, load: LOADING });
  // 주소가 바뀌면 앞 주소의 내용을 한 순간도 보여 주지 않는다.
  const load = found.path === path ? found.load : LOADING;
  useHold(load.state === "loading");
  const latest = useRef(0);
  const reload = useCallback(() => {
    const turn = ++latest.current;
    return get<T>(path).then(
      (data) => {
        if (turn === latest.current) setFound({ path, load: { state: "ready", data } });
      },
      (error: unknown) => {
        if (turn === latest.current) setFound({ path, load: { state: "failed", message: messageOf(error), away: isAway(error) } });
      },
    );
  }, [path]);
  useEffect(() => void reload(), [reload]);
  return [load, reload];
}

/** 다른 기기에서 바뀐 내용을 몇 초마다 확인한다. 화면을 보고 있을 때만 묻고, 다시 볼 때 바로 한 번 묻는다. */
export function usePolling(work: () => unknown, ms: number) {
  const latest = useRef(work);
  latest.current = work;
  useEffect(() => {
    const ask = () => document.visibilityState === "visible" && void latest.current();
    const timer = setInterval(ask, ms);
    document.addEventListener("visibilitychange", ask);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", ask);
    };
  }, [ms]);
}

export const messageOf = (error: unknown) =>
  error instanceof ApiError ? error.message : "예상하지 못한 문제가 생겼습니다. 다시 시도해 주세요.";

export function Loaded<T>({ load, retry, children }: { load: Load<T>; retry: () => void; children: (data: T) => ReactNode }) {
  if (load.state === "loading") return <Loading />;
  if (load.state === "failed") return <Failed message={load.message} away={load.away} retry={retry} />;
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

const RETRY_MS = 5_000;

/** 내용을 읽지 못했을 때. 앱이 잠시 멈춘 것이면(away) 누르지 않아도 자동으로 이어진다. */
export function Failed({ message, away, retry }: { message: string; away: boolean; retry: () => void }) {
  useEffect(() => {
    if (!away) return;
    const timer = setInterval(retry, RETRY_MS);
    return () => clearInterval(timer);
  }, [away, retry]);
  return (
    <Notice icon="triangle-alert" title={message}>
      {away && <p className="-mt-2 text-soft">연결되면 자동으로 이어집니다.</p>}
      <Button tone="plain" onClick={retry}>
        다시 시도
      </Button>
    </Notice>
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

/** 버튼 모양의 링크. 바깥 주소는 새 창으로 연다. 이 선생님에게 닫힌 화면으로 가는 버튼은 나오지 않는다. */
export function LinkButton({
  href,
  icon,
  children,
  className = "",
  tone = "plain",
  download,
  newTab = false,
}: {
  href: string;
  icon?: IconName;
  children: ReactNode;
  className?: string;
  tone?: Tone;
  /** 저장할 파일의 이름. 서버가 이름을 정해 주지 않는 파일에만 쓴다. */
  download?: string;
  newTab?: boolean;
}) {
  const outside = (newTab || href.startsWith("http")) && { target: "_blank", rel: "noreferrer" };
  if (!useOpens()(href)) return null;
  return (
    <a href={href} download={download} {...outside} className={`${SHAPE} ${TONES[tone]} ${className}`}>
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

/** 이름이나 기록을 적는 칸. 다른 사람이 적은 값을 기기가 제안하지 않게 한다. */
export const TextInput = ({ className = "field", ...rest }: React.InputHTMLAttributes<HTMLInputElement>) => <input autoComplete="off" className={className} {...rest} />;

/** 저장된 휴대폰 번호나 적고 있는 번호를 010-0000-0000 모양으로 보여 준다. */
export const dashed = (digits: string) =>
  digits.length < 4 ? digits : digits.length < 8 ? `${digits.slice(0, 3)}-${digits.slice(3)}` : `${digits.slice(0, 3)}-${digits.slice(3, -4)}-${digits.slice(-4)}`;

/** 선생님의 휴대폰 번호 칸. 숫자만 알려 준다. */
export const MobileField = ({
  label,
  hint,
  value,
  onChange,
  ...input
}: { label: string; hint?: string; value: string; onChange: (digits: string) => void } & Omit<React.InputHTMLAttributes<HTMLInputElement>, "value" | "onChange">) => (
  <label className="block">
    <span className="font-semibold">{label}</span>
    <TextInput
      className="field mt-1"
      type="tel"
      placeholder="010-0000-0000"
      pattern="01[0-9]-[0-9]{3,4}-[0-9]{4}"
      title="예: 010-0000-0000"
      value={dashed(value)}
      onChange={(event) => onChange(event.target.value.replace(/\D/g, "").slice(0, 11))}
      {...input}
    />
    {hint && <span className="mt-1 block text-base text-soft">{hint}</span>}
  </label>
);

/** 여러 개 중 하나를 펼쳐서 고르는 칸. */
export function Picker<T extends string | number>({
  label,
  shown = true,
  options,
  value,
  onChange,
  ...rest
}: {
  label: string;
  /** false면 이름을 화면에 적지 않고 읽어 주기만 한다. */
  shown?: boolean;
  options: { value: T; label: string }[];
  value: T | null;
  onChange: (value: T) => void;
} & Omit<React.SelectHTMLAttributes<HTMLSelectElement>, "value" | "onChange">) {
  return (
    <label className="block">
      {shown && <span className="font-semibold">{label}</span>}
      <select
        aria-label={shown ? undefined : label}
        className={`field ${shown ? "mt-1" : ""}`}
        value={value ?? ""}
        onChange={(event) => onChange(options.find((option) => `${option.value}` === event.target.value)!.value)}
        {...rest}
      >
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  );
}

/** 누르면 켜지고 다시 누르면 꺼지는 버튼. 목록을 거르거나 여러 개를 고를 때 쓴다. */
export const Pill = ({ pressed, children, className = "", ...rest }: { pressed: boolean } & React.ButtonHTMLAttributes<HTMLButtonElement>) => (
  <button
    type="button"
    aria-pressed={pressed}
    className={`press inline-flex min-h-11.5 shrink-0 items-center gap-1.5 rounded-full px-4 font-medium whitespace-nowrap inset-ring inset-ring-rim aria-pressed:bg-leaf-deep aria-pressed:font-semibold aria-pressed:inset-ring-button ${className}`}
    {...rest}
  >
    {children}
  </button>
);

/** 저장하지 못한 이유. 고칠 칸 가까이에 둔다. */
export const Problem = ({ children }: { children: ReactNode }) =>
  children ? (
    <p role="alert" className="mt-3 font-semibold text-danger">
      {children}
    </p>
  ) : null;

/** 화면 아래에 붙어 있는 자리. 이 화면의 가장 중요한 버튼이 언제나 보인다. */
export const Dock = ({ children }: { children: ReactNode }) => (
  <div data-bar className="sticky bottom-0 z-10 -mx-1 mt-auto bg-linear-to-t from-white from-70% to-transparent px-1 pt-6 pb-5">
    <div className="flex max-w-208 flex-wrap items-center gap-x-4 gap-y-2 rounded-[1.375rem] bg-white py-3 pr-3 pl-5 shadow-[0_0_0_1px_var(--color-rim),var(--shadow-lift)]">
      {children}
    </div>
  </div>
);

export const Bar = ({ title, note, children }: { title: string; note?: ReactNode; children?: ReactNode }) => (
  <Dock>
    <div className="min-w-48 flex-1 leading-snug">
      <p className="font-semibold">{title}</p>
      {note && <div className="text-soft">{note}</div>}
    </div>
    {children && <div className="flex gap-2 phone:w-full phone:flex-wrap phone:*:flex-1">{children}</div>}
  </Dock>
);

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
            className="press flex min-h-11.5 min-w-fit flex-1 items-center justify-center rounded-xl px-3 font-semibold whitespace-nowrap inset-ring inset-ring-rim has-checked:bg-leaf-deep has-checked:inset-ring-button has-focus-visible:outline-3"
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
        <Together>
          {/* 읽는 동안에는 내용의 높이를 접어 두어, 창이 조금씩 커지지 않고 한 번에 펼쳐진다. */}
          <div className="relative has-[>.covered]:min-h-40 *:[.covered]:h-0 *:[.covered]:overflow-hidden">
            <Curtain>{children}</Curtain>
          </div>
        </Together>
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
        className="pointer-events-none fixed right-5.5 bottom-29 z-50 max-w-[min(24rem,calc(100vw-1.5rem))] phone:inset-x-3 phone:bottom-38 phone:mx-auto phone:[body:has([data-bar])_&]:bottom-60 phone:w-fit"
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

/** useAction과 같지만 실패한 이유를 알림 대신 그 자리에 남긴다. 고칠 칸이 있는 창과 적용 줄에서 쓴다. */
export function useAttempt() {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const attempt = async (work: () => Promise<void>) => {
    setBusy(true);
    setProblem(null);
    try {
      await work();
    } catch (error) {
      setProblem(messageOf(error));
    } finally {
      setBusy(false);
    }
  };
  /** 입력칸을 묶은 form의 onSubmit에 넣는다. */
  const submit = (work: () => Promise<void>) => (event: React.FormEvent) => {
    event.preventDefault();
    void attempt(work);
  };
  return { busy, problem, attempt, submit };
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
