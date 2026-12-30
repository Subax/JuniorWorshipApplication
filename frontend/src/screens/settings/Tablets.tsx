import { useEffect, useState } from "react";
import { call, post } from "../../api";
import { Icon } from "../../icons";
import { Button, Confirm, Field, Loaded, Section, momentOf, useAction, useLoad, useToast } from "../../ui";

interface Device {
  id: number;
  name: string;
  connected: boolean;
  seen_at: string | null;
}
interface Issued {
  id: number;
  code: string;
}

const CODE_MS = 10 * 60_000;
const WATCH_MS = 5_000;

export function TabletsScreen() {
  const [load, reload] = useLoad<Device[]>("/devices");
  const [issued, setIssued] = useState<Issued | null>(null);
  const [removing, setRemoving] = useState<Device | null>(null);
  const [place, setPlace] = useState("");
  const toast = useToast();
  const { busy, run } = useAction();

  // 번호가 보이는 동안에는 태블릿이 연결되는지 지켜보고, 쓸 수 없게 된 번호는 치운다.
  useEffect(() => {
    if (!issued) return;
    const watch = setInterval(() => void reload(), WATCH_MS);
    const expire = setTimeout(() => setIssued(null), CODE_MS);
    return () => {
      clearInterval(watch);
      clearTimeout(expire);
    };
  }, [issued, reload]);

  return (
    <div className="mx-auto w-full max-w-180">
      <Loaded load={load} retry={reload}>
        {(devices) => (
          <>
            {issued && (
              <CodeCard code={issued.code} device={devices.find((device) => device.id === issued.id)} onHide={() => setIssued(null)} />
            )}
            <Section title="등록한 태블릿" icon="tablet">
              {devices.length === 0 ? (
                <p className="border-t border-line py-5 text-soft">등록한 태블릿이 없습니다.</p>
              ) : (
                <ul className="divide-y divide-line border-t border-line">
                  {devices.map((device) => (
                    <li key={device.id} className="flex flex-wrap items-center gap-2 py-3">
                      <span className="min-w-48 flex-1 phone:basis-full">
                        <b className="text-lg">{device.name}</b>
                        <span className="flex flex-wrap items-center gap-x-3 text-soft">
                          <Status connected={device.connected} />
                          {device.seen_at && <span>마지막 사용 {momentOf(device.seen_at)}</span>}
                        </span>
                      </span>
                      <Button
                        tone="plain"
                        icon="refresh-cw"
                        disabled={busy}
                        onClick={() =>
                          run(async () => {
                            const { code } = await post<{ code: string }>(`/devices/${device.id}/code`);
                            setIssued({ id: device.id, code });
                          })
                        }
                      >
                        번호 재발급
                      </Button>
                      <Button tone="danger" icon="unplug" onClick={() => setRemoving(device)}>
                        연결 해제
                      </Button>
                    </li>
                  ))}
                </ul>
              )}
            </Section>
          </>
        )}
      </Loaded>
      <Section title="태블릿 추가">
        <form
          className="flex items-end gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            void run(async () => {
              const made = await post<Issued>("/devices", { name: place });
              await reload();
              setIssued(made);
              setPlace("");
            });
          }}
        >
          <div className="flex-1">
            <Field label="놓을 곳" placeholder="입구" required maxLength={40} value={place} onChange={(e) => setPlace(e.target.value)} />
          </div>
          <Button type="submit" icon="plus" disabled={busy}>
            태블릿 추가
          </Button>
        </form>
      </Section>
      {removing && (
        <Confirm
          title={`${removing.name} 연결 해제`}
          action="연결 해제"
          onClose={() => setRemoving(null)}
          onConfirm={async () => {
            await call("DELETE", `/devices/${removing.id}`);
            if (issued?.id === removing.id) setIssued(null);
            await reload();
            setRemoving(null);
            toast({ text: "연결을 해제했습니다." });
          }}
        >
          <p>이 태블릿은 등록 화면으로 돌아갑니다. 출석과 달란트 기록은 그대로 남습니다.</p>
        </Confirm>
      )}
    </div>
  );
}

const Status = ({ connected }: { connected: boolean }) => (
  <span className="inline-flex items-center gap-1.5">
    <Icon name={connected ? "circle-check" : "circle-dashed"} className={`size-4.5 ${connected ? "text-button" : ""}`} />
    {connected ? "연결됨" : "등록 대기"}
  </span>
);

function CodeCard({ code, device, onHide }: { code: string; device: Device | undefined; onHide: () => void }) {
  const toast = useToast();
  const address = `${location.origin}/tablet.html`;
  return (
    <section aria-live="polite" className="mb-7 rounded-3xl bg-leaf p-6 phone:p-5">
      <div className="flex flex-wrap items-center gap-x-3">
        <h2 className="mr-auto text-xl font-bold tracking-tight">{device?.name} 태블릿 등록 번호</h2>
        {device && <Status connected={device.connected} />}
      </div>
      <p className="my-3 text-5xl font-bold tracking-wide whitespace-nowrap tabular-nums phone:text-4xl">
        {code.slice(0, 4)} {code.slice(4)}
      </p>
      <p>
        태블릿에서 <b className="break-all">{address}</b> 주소를 열고 이 번호를 입력합니다. 번호는 10분 동안 한 번만 쓸 수 있습니다.
      </p>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button
          tone="plain"
          icon="copy"
          onClick={async () => {
            await navigator.clipboard.writeText(address);
            toast({ text: "주소를 복사했습니다." });
          }}
        >
          주소 복사
        </Button>
        <Button tone="plain" icon="eye-off" onClick={onHide}>
          번호 숨김
        </Button>
      </div>
    </section>
  );
}
