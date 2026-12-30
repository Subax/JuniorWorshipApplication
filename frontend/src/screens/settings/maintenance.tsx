import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { ApiError, get, isAway, post } from "../../api";
import { Icon } from "../../icons";
import { Actions, Button, Dialog, Field, Problem, momentOf, useAttempt } from "../../ui";

interface Job {
  action: "update" | "backup" | "restore" | "restart" | "recover";
  label: string;
  state: "running" | "done" | "failed";
  steps: { title: string; at: string }[];
  message: string | null;
  started_at: string;
  finished_at: string | null;
}
export interface Status {
  job: Job | null;
  /** 예약한 설치 시각. */
  scheduled_at: string | null;
  /** 주일 0시부터 오후 2시까지는 설치를 막는다. */
  install_blocked: boolean;
}

const BUSY_MS = 2_000;
const IDLE_MS = 15_000;

/**
 * 업데이트 도우미의 상태를 계속 읽는다. 설치하는 동안 앱이 멈춰도 도우미는 답하고, 잠깐 끊겨도 다시 묻는다.
 * watched는 이 화면에서 진행을 지켜본 작업이 끝났을 때 한 번 불린다.
 */
export function useMaintenance(watched: (job: Job) => void) {
  const [status, setStatus] = useState<Status | null>(null);
  const [away, setAway] = useState(false);
  /** 화면에서 할 수 없는 서버의 안내 문구. */
  const [closed, setClosed] = useState<string | null>(null);
  const running = useRef(false);
  const onDone = useRef(watched);
  onDone.current = watched;

  const take = useCallback((next: Status) => {
    setAway(false);
    setStatus(next);
    const { job } = next;
    if (running.current && job && job.state !== "running") onDone.current(job);
    running.current = job?.state === "running";
  }, []);
  const read = useCallback(() => get<Status>("/maintenance/status").then(take, (error: unknown) => {
    if (error instanceof ApiError && error.status === 501) return setClosed(error.message);
    // 앱이 멈춘 동안에는 작업을 시작한 관리자에게만 진행이 보인다. 다른 관리자의 화면은 끝날 때까지 기다린다.
    setAway(isAway(error) || (running.current && error instanceof ApiError && error.status === 403));
  }), [take]);

  const busy = away || status?.job?.state === "running";
  useEffect(() => {
    if (closed) return;
    void read();
    const timer = setInterval(() => void read(), busy ? BUSY_MS : IDLE_MS);
    return () => clearInterval(timer);
  }, [busy, closed, read]);
  return { status, away, take, closed };
}

export const Closed = ({ children }: { children: ReactNode }) => (
  <p role="status" className="flex w-full max-w-184 gap-2.5 rounded-2xl bg-paper p-4">
    <Icon name="shield-check" className="mt-0.5 size-5.5" />
    {children}
  </p>
);

/** 진행 중인 작업의 단계. 끝난 뒤에는 결과를 남긴다. */
export function JobPanel({ job, away, children }: { job: Job; away: boolean; children?: ReactNode }) {
  const running = job.state === "running";
  return (
    <section
      aria-live="polite"
      className={`mb-6 rounded-3xl p-6 phone:p-5 ${job.state === "failed" ? "bg-sun text-sun-ink" : "bg-leaf"}`}
    >
      <h3 className="flex items-center gap-2.5 text-xl font-bold tracking-tight">
        <Icon name={running ? "refresh-cw" : job.state === "done" ? "circle-check" : "triangle-alert"} className={`size-6 ${running ? "animate-spin [animation-duration:2.4s]" : ""}`} />
        {job.label} {running ? "진행 중" : job.state === "done" ? "완료" : "실패"}
      </h3>
      {running && job.steps.length > 0 && (
        <ol className="mt-4 space-y-2">
          {job.steps.map((step, index) => {
            const last = index === job.steps.length - 1;
            return (
              <li key={`${step.at}-${step.title}`} className={`flex items-center gap-2.5 ${last ? "font-semibold" : "text-soft"}`}>
                <Icon name={last ? "circle-dashed" : "check"} className="size-5" />
                {step.title}
              </li>
            );
          })}
        </ol>
      )}
      {!running && job.message && <p className="mt-2">{job.message}</p>}
      <p className={`mt-3 ${job.state === "failed" ? "" : "text-soft"}`}>
        {running
          ? away
            ? "연결을 기다리고 있습니다. 자동으로 다시 연결됩니다."
            : "이 화면을 열어 두면 끝날 때까지 자동으로 이어집니다."
          : job.finished_at && momentOf(job.finished_at)}
      </p>
      {children}
    </section>
  );
}

interface StartProps {
  body: { action: Exclude<Job["action"], "recover">; when?: "now" | "night"; backup?: string };
  action: string;
  /** 되돌릴 수 없는 복원만 '복원'을 직접 입력한다. */
  typed?: true;
  onStarted: (status: Status) => void;
  onClose: () => void;
  children: ReactNode;
}

/** 앱을 멈추거나 자료를 바꾸는 일은 시작하기 전에 비밀번호를 확인한다. */
export const StartDialog = ({ title, ...rest }: StartProps & { title: string }) => (
  <Dialog title={title} onClose={rest.onClose}>
    <StartForm {...rest} />
  </Dialog>
);

function StartForm({ body, action, typed, onStarted, onClose, children }: StartProps) {
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const { busy, problem, submit } = useAttempt();
  return (
    <form
      className="space-y-4"
      onSubmit={submit(async () => {
        onStarted(await post<Status>("/maintenance/jobs", { ...body, password, confirm }));
        onClose();
      })}
    >
      <div className="space-y-2">{children}</div>
      {typed && (
        <Field label="아래 칸에 '복원'을 직접 입력해 주세요" required pattern="\s*복원\s*" autoComplete="off" value={confirm} onChange={(event) => setConfirm(event.target.value)} />
      )}
      <Field label="내 비밀번호" type="password" autoComplete="current-password" required value={password} onChange={(event) => setPassword(event.target.value)} />
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" tone={typed ? "danger" : "solid"} disabled={busy || (typed && confirm.trim() !== "복원")}>
          {action}
        </Button>
      </Actions>
    </form>
  );
}
