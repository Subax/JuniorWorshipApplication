import { useState } from "react";
import { Button, Loaded, Section, momentOf, useLoad } from "../../ui";
import { JobPanel, StartDialog, useMaintenance } from "./maintenance";

interface Stored {
  backups: { name: string; taken_at: string }[];
  error: string | null;
  free_gb: number;
  total_gb: number;
}

export function Backups() {
  const [load, reload] = useLoad<Stored>("/maintenance/backups");
  const [asking, setAsking] = useState<"backup" | { name: string; taken_at: string } | null>(null);
  /** 복원하면 로그인 정보도 그때로 돌아가므로 다시 로그인해야 한다. */
  const [restored, setRestored] = useState(false);
  const { status, away, take } = useMaintenance((job) => {
    if (job.action === "backup") void reload();
    if (job.action === "restore" && job.state === "done") setRestored(true);
  });
  const job = status?.job;
  const running = job?.state === "running";
  return (
    <div className="w-full max-w-184">
      {job && (running || restored || job.action === "backup" || job.action === "restore") && (
        <JobPanel job={job} away={away}>
          {restored && (
            <Button className="mt-4" onClick={() => location.reload()}>
              다시 로그인
            </Button>
          )}
        </JobPanel>
      )}
      {!running && !restored && (
        <Loaded load={load} retry={reload}>
          {({ backups, error, free_gb, total_gb }) => (
            <>
              <Section
                title="백업"
                icon="database"
                action={
                  <Button tone="plain" icon="hard-drive" onClick={() => setAsking("backup")}>
                    지금 백업
                  </Button>
                }
              >
                <p className="mb-3 text-soft">매일 새벽에 자동으로 백업하고 14일 동안 보관합니다.</p>
                {error && (
                  <p role="alert" className="mb-3 rounded-2xl bg-sun p-4 text-sun-ink">
                    {error}
                  </p>
                )}
                {backups.length === 0 ? (
                  <p className="border-y border-line py-5 text-soft">아직 만든 백업이 없습니다.</p>
                ) : (
                  <ul className="divide-y divide-line border-y border-line">
                    {backups.map((each, index) => (
                      <li key={each.name} className="flex min-h-14 flex-wrap items-center gap-3 py-1.5">
                        <span className="flex-1">
                          {momentOf(each.taken_at)}
                          {index === 0 && <span className="ml-2 rounded-full bg-leaf px-3 py-0.5 font-medium">가장 최근</span>}
                        </span>
                        <Button tone="text" icon="history" onClick={() => setAsking(each)}>
                          복원
                        </Button>
                      </li>
                    ))}
                  </ul>
                )}
              </Section>
              <Section title="저장 공간" icon="hard-drive">
                <div role="img" aria-label={`${total_gb}GB 중 ${free_gb}GB 남음`} className="h-3 overflow-hidden rounded-full bg-line">
                  <div className="h-full rounded-full bg-main" style={{ width: `${((total_gb - free_gb) / total_gb) * 100}%` }} />
                </div>
                <p className="mt-2">
                  맥미니에 <b className="font-semibold">{free_gb}GB</b>가 남았습니다. <span className="text-soft">전체 {total_gb}GB</span>
                </p>
              </Section>
            </>
          )}
        </Loaded>
      )}
      {asking === "backup" && (
        <StartDialog title="지금 백업" action="백업 시작" body={{ action: "backup" }} onStarted={take} onClose={() => setAsking(null)}>
          <p>앱은 멈추지 않습니다. 자료의 크기에 따라 몇 분이 걸릴 수 있습니다.</p>
        </StartDialog>
      )}
      {asking && asking !== "backup" && (
        <StartDialog
          title={`${momentOf(asking.taken_at)} 백업으로 복원`}
          action="복원 시작"
          typed
          body={{ action: "restore", backup: asking.name }}
          onStarted={take}
          onClose={() => setAsking(null)}
        >
          <p>
            <b className="font-semibold">이 백업 이후에 입력한 출석, 달란트, 문서가 모두 사라집니다.</b> 되돌릴 수 없습니다.
          </p>
          <p>몇 분 동안 앱이 멈추고, 끝나면 모든 선생님이 다시 로그인해야 합니다.</p>
        </StartDialog>
      )}
    </div>
  );
}
