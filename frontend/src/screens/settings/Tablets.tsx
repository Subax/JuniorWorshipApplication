import { useEffect, useState } from "react";
import { call, post } from "../../api";
import { useCopy } from "../../copy";
import { Icon } from "../../icons";
import { Actions, Button, Confirm, Dialog, Field, Loaded, Problem, Section, momentOf, useAction, useAttempt, useLoad, useToast } from "../../ui";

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
    <div className="w-full max-w-180">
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
      <SharedPin />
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

/** 학생용 화면에서 선생님 화면으로 돌아올 때 쓰는 숫자. 저장한 숫자는 다시 볼 수 없다. */
function SharedPin() {
  const [load, reload] = useLoad<{ set: boolean; set_at: string | null }>("/tablet-pin");
  const [open, setOpen] = useState<"choose" | "stop" | null>(null);
  const toast = useToast();
  const done = async (text: string) => {
    await reload();
    setOpen(null);
    toast({ text });
  };
  return (
    <Section title="태블릿 공용 비밀번호" icon="lock">
      <p className="mb-3 text-soft">태블릿 화면에서 선생님 화면으로 돌아올 때, 태블릿의 '선생님용 인원 확인'이나 '선생님용 완료 기록'을 열 때 입력하는 숫자입니다. 로그인에는 쓸 수 없습니다.</p>
      <Loaded load={load} retry={reload}>
        {({ set, set_at }) => (
          <div className="flex flex-wrap items-center gap-2 border-y border-line py-3">
            <span className="min-w-48 flex-1 leading-snug phone:basis-full">
              <b className="font-semibold">{set ? "사용 중" : "정하지 않음"}</b>
              <span className="block text-soft">{set ? `${momentOf(set_at!)}에 정함` : "선생님 본인의 비밀번호로 돌아옵니다."}</span>
            </span>
            <Button tone="plain" icon="pencil" onClick={() => setOpen("choose")}>
              {set ? "비밀번호 변경" : "비밀번호 등록"}
            </Button>
            {set && (
              <Button tone="plain" onClick={() => setOpen("stop")}>
                사용 중지
              </Button>
            )}
          </div>
        )}
      </Loaded>
      {open === "choose" && (
        <Dialog title="태블릿 공용 비밀번호" onClose={() => setOpen(null)}>
          <PinForm onClose={() => setOpen(null)} onSaved={() => done("공용 비밀번호를 저장했습니다. 선생님들에게 알려 주세요.")} />
        </Dialog>
      )}
      {open === "stop" && (
        <Confirm
          title="공용 비밀번호 사용 중지"
          action="사용 중지"
          onClose={() => setOpen(null)}
          onConfirm={async () => {
            await call("DELETE", "/tablet-pin");
            await done("공용 비밀번호 사용을 중지했습니다.");
          }}
        >
          <p>태블릿에서 선생님 화면으로 돌아올 때 선생님 본인의 비밀번호를 입력합니다. 다시 쓰려면 숫자를 새로 정해야 합니다.</p>
        </Confirm>
      )}
    </Section>
  );
}

function PinForm({ onSaved, onClose }: { onSaved: () => Promise<void>; onClose: () => void }) {
  const [pin, setPin] = useState("");
  const { busy, problem, submit } = useAttempt();
  return (
    <form
      onSubmit={submit(async () => {
        await call("PUT", "/tablet-pin", { pin });
        await onSaved();
      })}
    >
      <Field
        label="새 비밀번호"
        hint="숫자 4~8자리"
        inputMode="numeric"
        autoComplete="off"
        autoFocus
        required
        minLength={4}
        maxLength={8}
        value={pin}
        onChange={(event) => setPin(event.target.value.replace(/\D/g, ""))}
      />
      <p className="mt-2 text-soft">네 자리는 추측하기 쉬우므로 6자리 이상을 권장합니다. 저장한 뒤에는 다시 볼 수 없습니다.</p>
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" disabled={busy || pin.length < 4}>
          비밀번호 저장
        </Button>
      </Actions>
    </form>
  );
}

const Status = ({ connected }: { connected: boolean }) => (
  <span className="inline-flex items-center gap-1.5">
    <Icon name={connected ? "circle-check" : "circle-dashed"} className={`size-4.5 ${connected ? "text-button" : ""}`} />
    {connected ? "연결됨" : "등록 대기"}
  </span>
);

function CodeCard({ code, device, onHide }: { code: string; device: Device | undefined; onHide: () => void }) {
  const copy = useCopy();
  const address = `${location.origin}/tablet.html`;
  return (
    <section aria-live="polite" className="mb-7 rounded-3xl bg-leaf p-6 phone:p-5">
      <div className="flex flex-wrap items-center gap-x-3">
        <h2 className="mr-auto text-xl font-bold tracking-tight">{device?.name} 등록 번호</h2>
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
          onClick={() => copy(address, "주소를")}
        >
          주소 복사
        </Button>
        <Button tone="plain" icon="eye-off" onClick={onHide}>
          번호 숨기기
        </Button>
      </div>
    </section>
  );
}
