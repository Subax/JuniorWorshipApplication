import { useEffect, useState } from "react";
import { call, post } from "../../api";
import { useCopy } from "../../copy";
import { Icon } from "../../icons";
import { Button, Confirm, Field, Loaded, Section, momentOf, useAction, useLoad, useToast } from "../../ui";

/** 방송실 맥에서 실행하는 도우미. */
interface Studio {
  id: number;
  name: string;
  connected: boolean;
  /** 몇 분 안에 소식이 있었는지. */
  online: boolean;
  seen_at: string | null;
  propresenter: string | null;
  problem: string | null;
  library_at: string | null;
}
interface Issued {
  id: number;
  code: string;
  /** 처음 등록하는 맥. 연결되면 번호를 다 쓴 것이다. */
  first: boolean;
}

const CODE_MS = 10 * 60_000;
const WATCH_MS = 5_000;
const START = "방송실 맥의 'studio' 폴더에서 'start.command' 파일을 두 번 눌러 시작하고, 나온 창은 닫지 않고 둡니다.";

export function Studios() {
  const [load, reload] = useLoad<Studio[]>("/studio/devices");
  const [issued, setIssued] = useState<Issued | null>(null);
  const [removing, setRemoving] = useState<Studio | null>(null);
  const [name, setName] = useState("");
  const toast = useToast();
  const { busy, run } = useAction();

  // 번호가 보이는 동안에는 방송실 맥이 연결되는지 지켜보고, 쓸 수 없게 된 번호는 치운다.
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
      <p className="mb-5 text-soft">방송실 맥에 도우미 프로그램을 연결하면, 확인 완료한 자막이 자동으로 전달되고 글자까지 비교합니다. 연결하지 않아도 글 파일로 진행할 수 있습니다.</p>
      <Loaded load={load} retry={reload}>
        {(studios) => (
          <>
            {issued && <CodeCard issued={issued} studio={studios.find((studio) => studio.id === issued.id)} onHide={() => setIssued(null)} />}
            <Section title="등록한 방송실 맥" icon="plug">
              {studios.length === 0 ? (
                <p className="border-t border-line py-5 text-soft">등록한 방송실 맥이 없습니다.</p>
              ) : (
                <ul className="divide-y divide-line border-t border-line">
                  {studios.map((studio) => (
                    <li key={studio.id} className="flex flex-wrap items-center gap-2 py-3 leading-snug">
                      <span className="min-w-48 flex-1 phone:basis-full">
                        <b className="text-lg">{studio.name}</b>
                        <span className="flex flex-wrap items-center gap-x-3 text-soft">
                          <Status studio={studio} />
                          {studio.seen_at && <span>마지막 접속 {momentOf(studio.seen_at)}</span>}
                        </span>
                        {studio.connected && !studio.online && <span className="block text-soft">{START}</span>}
                        {studio.library_at && <span className="block text-soft">보관함의 곡 목록 {momentOf(studio.library_at)} 갱신</span>}
                        {studio.problem && (
                          <span className="mt-1 flex items-start gap-2 rounded-xl bg-sun px-3 py-2 font-medium text-sun-ink">
                            <Icon name="triangle-alert" className="mt-0.5 size-5" />
                            {studio.problem}
                          </span>
                        )}
                      </span>
                      <Button
                        tone="plain"
                        icon="refresh-cw"
                        disabled={busy}
                        onClick={() =>
                          run(async () => {
                            const { code } = await post<{ code: string }>(`/studio/devices/${studio.id}/code`);
                            setIssued({ id: studio.id, code, first: !studio.connected });
                          })
                        }
                      >
                        {studio.connected ? "번호 재발급" : "번호 발급"}
                      </Button>
                      <Button tone="danger" icon="unplug" onClick={() => setRemoving(studio)}>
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
      <Section title="방송실 맥 추가">
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            void run(async () => {
              const made = await post<{ id: number; code: string }>("/studio/devices", { name });
              await reload();
              setIssued({ ...made, first: true });
              setName("");
            });
          }}
        >
          <div className="min-w-56 flex-1">
            <Field label="이름" placeholder="예: 방송실 맥" required maxLength={40} value={name} onChange={(event) => setName(event.target.value)} />
          </div>
          <Button type="submit" icon="plus" disabled={busy}>
            방송실 맥 추가
          </Button>
        </form>
      </Section>
      {removing && (
        <Confirm
          title={`${removing.name} 연결 해제`}
          action="연결 해제"
          onClose={() => setRemoving(null)}
          onConfirm={async () => {
            await call("DELETE", `/studio/devices/${removing.id}`);
            if (issued?.id === removing.id) setIssued(null);
            await reload();
            setRemoving(null);
            toast({ text: "연결을 해제했습니다." });
          }}
        >
          <p>이 맥으로는 자막이 자동으로 전달되지 않습니다. ProPresenter에 이미 넣은 자막은 그대로 남습니다.</p>
        </Confirm>
      )}
    </div>
  );
}

const Status = ({ studio }: { studio: Studio }) => (
  <span className="inline-flex items-center gap-1.5">
    <Icon name={studio.online ? "circle-check" : "circle-dashed"} className={`size-4.5 ${studio.online ? "text-button" : ""}`} />
    {!studio.connected ? "등록 대기" : studio.online ? (studio.propresenter ?? "연결됨") : "지금은 꺼져 있음"}
  </span>
);

/** 방송실 맥의 '문서'에 복사한 도우미 폴더에서 실행할 글. */
const inHelper = (command: string) => `cd ~/Documents/studio && python3 ${command}`;

/** 터미널에 붙여 넣을 글 한 줄. */
export function Command({ run }: { run: string }) {
  const copy = useCopy();
  return (
    <span className="mt-1.5 flex flex-wrap items-center gap-2">
      <code className="min-w-0 rounded-xl bg-white px-3 py-2 wrap-break-word text-ink inset-ring inset-ring-line">{inHelper(run)}</code>
      <Button tone="plain" icon="copy" onClick={() => copy(inHelper(run), "붙여 넣을 글을")}>
        글 복사
      </Button>
    </span>
  );
}

function CodeCard({ issued: { code, first }, studio, onHide }: { issued: Issued; studio: Studio | undefined; onHide: () => void }) {
  const copy = useCopy();
  if (first && studio?.connected)
    return (
      <section aria-live="polite" className="mb-7 flex flex-wrap items-center gap-3 rounded-3xl bg-leaf p-6 phone:p-5">
        <Icon name="circle-check" className="size-8 text-button" />
        <div className="min-w-48 flex-1 leading-snug">
          <h2 className="text-xl leading-snug font-bold tracking-tight">{studio.online ? `${studio.name} 연결을 마쳤습니다` : `${studio.name} 등록을 마쳤습니다. 이제 도우미를 시작해 주세요`}</h2>
          <p>{studio.online ? "도우미 창은 닫지 않고 둡니다." : `${START} 연결되면 이곳에 표시됩니다.`}</p>
        </div>
        <Button tone="plain" onClick={onHide}>
          확인
        </Button>
      </section>
    );
  return (
    <section aria-live="polite" className="mb-7 rounded-3xl bg-leaf p-6 phone:p-5">
      <div className="flex flex-wrap items-center gap-x-3">
        <h2 className="mr-auto text-xl font-bold tracking-tight">{studio?.name} 등록 번호</h2>
        {studio && <Status studio={studio} />}
      </div>
      <p className="my-3 text-5xl font-bold tracking-wide whitespace-nowrap tabular-nums phone:text-4xl">
        {code.slice(0, 4)} {code.slice(4)}
      </p>
      <p>번호는 10분 동안 한 번만 쓸 수 있습니다. 시간이 지나면 아래 목록에서 다시 발급합니다.</p>
      <ol className="mt-3 list-decimal space-y-3 pl-6 leading-snug">
        <li>
          앱을 설치한 맥미니의 앱 폴더에서 'studio' 폴더를 방송실 맥의 '문서' 폴더로 복사합니다.
          <span className="block text-soft">폴더의 위치를 모르면 앱을 설치한 분께 요청해 주세요.</span>
        </li>
        <li>
          방송실 맥에서 '터미널' 앱을 열고, 아래 글을 붙여 넣은 뒤 Return 키를 누릅니다.
          <Command run="helper.py register" />
          <span className="mt-1.5 block text-soft">프로그램 설치 안내 창이 나오면 설치를 먼저 마치고, 번호를 다시 발급해 진행합니다.</span>
        </li>
        <li>
          터미널이 묻는 네 가지에 차례로 답합니다.
          <dl className="mt-1.5 grid grid-cols-[9rem_minmax(0,1fr)] gap-x-3 gap-y-1.5 rounded-2xl bg-white px-4 py-3 phone:grid-cols-1 phone:gap-y-0">
            <dt className="text-soft">교회 앱 주소</dt>
            <dd className="font-semibold break-all">{location.origin}</dd>
            <dt className="text-soft">등록 번호</dt>
            <dd className="font-semibold">위의 번호 8자리</dd>
            <dt className="text-soft">포트 번호</dt>
            <dd>ProPresenter의 설정, Network에서 네트워크를 켜면 보이는 숫자</dd>
            <dt className="text-soft">저장할 폴더</dt>
            <dd>비워 두고 Return 키. '문서'의 '주니어워십 자막' 폴더에 저장됩니다.</dd>
          </dl>
        </li>
        <li>{START}</li>
      </ol>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button tone="plain" icon="copy" onClick={() => copy(location.origin, "주소를")}>
          주소 복사
        </Button>
        <Button tone="plain" icon="eye-off" onClick={onHide}>
          번호 숨기기
        </Button>
      </div>
    </section>
  );
}
