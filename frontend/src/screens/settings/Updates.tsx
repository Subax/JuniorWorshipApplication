import { useEffect, useState } from "react";
import { get, post } from "../../api";
import { Icon } from "../../icons";
import { Bar, Button, Loaded, Section, momentOf, monthDay, useAction, useLoad, useToast } from "../../ui";
import { Closed, JobPanel, StartDialog, type Status, useMaintenance } from "./maintenance";

interface Commit {
  date: string;
  title: string;
}
interface Version {
  current: Commit | null;
  changes: Commit[];
  error: string | null;
}
const BACK_MS = 2_000;

type Asking = "night" | "now" | "restart";

export function Updates() {
  /** 설치가 끝나 새 화면으로 바꾸기를 기다리는 중. */
  const [renewing, setRenewing] = useState(false);
  const [asking, setAsking] = useState<Asking | null>(null);
  const { status, away, take, closed } = useMaintenance((job) => {
    if (job.state === "done" && (job.action === "update" || job.action === "restart")) setRenewing(true);
  });
  // 앱이 다시 답하면 새 버전의 화면을 읽어 온다.
  useEffect(() => {
    if (!renewing) return;
    const timer = setInterval(() => get("/church").then(() => location.reload(), () => undefined), BACK_MS);
    return () => clearInterval(timer);
  }, [renewing]);

  const { job } = status ?? { job: null };
  const running = job?.state === "running";
  if (closed) return <Closed>{closed}</Closed>;
  return (
    <>
      <div className="w-full max-w-184">
        {away && !running && <p role="status" className="mb-5 rounded-2xl bg-paper p-4">업데이트 도우미의 연결을 기다리고 있습니다. 자동으로 다시 연결됩니다.</p>}
        {job && (
          <JobPanel job={job} away={away}>
            {renewing && <p className="mt-2 font-semibold">새 화면을 불러오고 있습니다.</p>}
          </JobPanel>
        )}
      </div>
      {status && !running && !renewing && <News status={status} onStatus={take} onAsk={setAsking} />}
      {asking === "restart" ? (
        <StartDialog title="앱 다시 시작" action="다시 시작" body={{ action: "restart" }} onStarted={take} onClose={() => setAsking(null)}>
          <p>1분 정도 모든 화면이 멈춥니다. 자료는 그대로 남습니다.</p>
        </StartDialog>
      ) : (
        asking && (
          <StartDialog
            title={asking === "night" ? "새벽 3시 설치 예약" : "새 버전 설치"}
            action={asking === "night" ? "예약" : "설치 시작"}
            body={{ action: "update", when: asking }}
            onStarted={take}
            onClose={() => setAsking(null)}
          >
            <p>
              {asking === "night"
                ? "다음 새벽 3시에 설치합니다. 맥미니는 켜 두어야 합니다."
                : "몇 분 동안 모든 선생님의 화면과 태블릿이 멈춥니다. 아무도 쓰지 않을 때 시작해 주세요."}
            </p>
            <p>먼저 백업하고 설치합니다. 문제가 생기면 자동으로 이전 버전으로 돌아갑니다.</p>
          </StartDialog>
        )
      )}
    </>
  );
}

function News({ status, onStatus, onAsk }: { status: Status; onStatus: (status: Status) => void; onAsk: (asking: Asking) => void }) {
  const [load, reload] = useLoad<Version>("/maintenance/version");
  const toast = useToast();
  const { busy, run } = useAction();
  const { scheduled_at, install_blocked } = status;
  const cancel = () =>
    run(async () => {
      onStatus(await post<Status>("/maintenance/schedule/cancel"));
      toast({ text: "설치 예약을 취소했습니다." });
    });
  return (
    <Loaded load={load} retry={reload}>
      {({ current, changes, error }) => (
        <>
          <div className="w-full max-w-184">
            {current && (
              <p className="mb-4 text-soft">
                지금은 {monthDay(current.date)} 버전을 쓰고 있습니다.
              </p>
            )}
            {error ? (
              <p role="alert" className="flex gap-2.5 rounded-2xl bg-sun p-4 text-sun-ink">
                <Icon name="triangle-alert" className="size-6" />
                {error}
              </p>
            ) : changes.length === 0 ? (
              <p className="flex items-center gap-2.5 rounded-3xl bg-leaf p-6 text-lg font-semibold">
                <Icon name="circle-check" className="size-6 text-button" />
                가장 새로운 버전입니다
              </p>
            ) : (
              <section className="rounded-3xl bg-leaf p-6 phone:p-5">
                <h3 className="text-xl font-bold tracking-tight">새 버전의 바뀐 점 {changes.length}가지</h3>
                <ul className="mt-3 divide-y divide-line">
                  {changes.map((change) => (
                    <li key={`${change.date}-${change.title}`} className="flex gap-3 py-2.5">
                      <Icon name="sparkles" className="mt-0.5 size-5.5 text-button" />
                      <span className="flex-1">{change.title}</span>
                      <span className="text-soft">{monthDay(change.date)}</span>
                    </li>
                  ))}
                </ul>
                <p className="mt-3 flex gap-2.5 border-t border-line pt-3 text-soft">
                  <Icon name="shield-check" className="mt-0.5 size-5.5 text-button" />
                  먼저 백업하고 설치합니다. 문제가 생기면 자동으로 이전 버전으로 돌아갑니다.
                </p>
              </section>
            )}
            <Button tone="text" icon="refresh-cw" className="mt-3 -ml-2" onClick={() => void reload()}>
              새 버전 확인
            </Button>
            <Section title="앱 다시 시작" icon="power">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <p className="min-w-52 flex-1">화면이 자주 멈추거나 느려졌을 때 사용합니다.</p>
                <Button tone="plain" onClick={() => onAsk("restart")}>
                  다시 시작
                </Button>
              </div>
            </Section>
          </div>
          {scheduled_at ? (
            <Bar title={`${momentOf(scheduled_at)}에 설치합니다`} note="맥미니를 켜 두면 자동으로 설치합니다.">
              <Button tone="plain" disabled={busy} onClick={cancel}>
                예약 취소
              </Button>
            </Bar>
          ) : (
            changes.length > 0 && (
              <Bar
                title="새 버전을 설치할까요?"
                note={install_blocked ? "주일 오후 2시까지는 바로 설치할 수 없습니다. 새벽 설치는 예약할 수 있습니다." : "아무도 쓰지 않는 새벽을 권합니다."}
              >
                <Button tone="plain" disabled={install_blocked} onClick={() => onAsk("now")}>
                  지금 설치
                </Button>
                <Button icon="clock" onClick={() => onAsk("night")}>
                  새벽 3시 설치
                </Button>
              </Bar>
            )
          )}
        </>
      )}
    </Loaded>
  );
}
