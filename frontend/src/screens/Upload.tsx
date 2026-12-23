import { useState } from "react";
import { type UploadInfo, post } from "../api";
import { Button, Field, LinkButton, Loaded, Notice, Section, useAction, useLoad, useToast } from "../ui";

export function UploadScreen() {
  const [load, reload] = useLoad<UploadInfo>("/upload");
  return (
    <Loaded load={load} retry={reload}>
      {(info) =>
        info.connected ? (
          <Connected info={info} reload={reload} />
        ) : (
          <Notice emoji="🔌" title="구글 드라이브가 아직 연결되지 않았습니다. 관리자의 설정이 필요합니다." />
        )
      }
    </Loaded>
  );
}

function Connected({ info, reload }: { info: UploadInfo; reload: () => void }) {
  const { busy, run } = useAction();
  const sunday = info.folders.find((folder) => folder.folder_name === info.sunday);
  const others = info.folders.filter((folder) => folder !== sunday);
  return (
    <div className="mx-auto max-w-2xl">
      {info.sync.error && (
        <p role="alert" className="mb-6 rounded-2xl bg-warn p-4 font-semibold">
          ⚠️ {info.sync.error}. 자동으로 다시 시도합니다.
        </p>
      )}
      <Section title="주일 사진">
        <div className="rounded-3xl bg-white p-5">
          <p className="text-3xl font-extrabold tabular-nums">{info.sunday}</p>
          <p className="mb-4 text-soft">폴더에 사진을 올리면 갤러리에 자동으로 나타납니다.</p>
          {sunday ? (
            <LinkButton href={sunday.drive_link}>📷 드라이브 폴더 열기</LinkButton>
          ) : (
            <p className="font-semibold">폴더를 준비하는 중입니다. 몇 분 후 다시 열어 주세요.</p>
          )}
        </div>
      </Section>
      <Section title="특별활동 사진">
        <NewActivity onCreated={reload} />
      </Section>
      {others.length > 0 && (
        <Section title="최근 폴더">
          <ul className="divide-y divide-line rounded-3xl bg-white px-5">
            {others.map((folder) => (
              <li key={folder.folder_name}>
                <a
                  href={folder.drive_link}
                  target="_blank"
                  rel="noreferrer"
                  className="flex min-h-14 items-center justify-between font-semibold"
                >
                  {folder.folder_name}
                  <span className="text-soft">열기</span>
                </a>
              </li>
            ))}
          </ul>
        </Section>
      )}
      {(info.counts.waiting > 0 || info.counts.failed > 0) && (
        <Section title="가져오는 중인 사진">
          {info.counts.waiting > 0 && <p>⏳ {info.counts.waiting}장을 가져오고 있습니다.</p>}
          {info.counts.failed > 0 && (
            <div className="flex flex-wrap items-center gap-3">
              <p>😥 {info.counts.failed}장을 열지 못했습니다.</p>
              <Button
                tone="plain"
                disabled={busy}
                onClick={() =>
                  run(async () => {
                    await post("/photos/retry-failed");
                    reload();
                  })
                }
              >
                다시 가져오기
              </Button>
            </div>
          )}
        </Section>
      )}
      {info.issues.length > 0 && (
        <Section title="확인이 필요한 파일">
          <ul className="space-y-2">
            {info.issues.map((issue) => (
              <li key={issue.name} className="rounded-2xl bg-warn p-4">
                <b>{issue.name}</b>
                <p>{issue.reason}</p>
                {issue.drive_link && (
                  <a href={issue.drive_link} target="_blank" rel="noreferrer" className="font-semibold underline">
                    드라이브에서 열기
                  </a>
                )}
              </li>
            ))}
          </ul>
        </Section>
      )}
    </div>
  );
}

const todayInKorea = () => new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Seoul" });

function NewActivity({ onCreated }: { onCreated: () => void }) {
  const [heldOn, setHeldOn] = useState(todayInKorea);
  const [name, setName] = useState("");
  const toast = useToast();
  const { busy, run } = useAction();
  const preview = `${heldOn.replaceAll("-", "").slice(2)}_${name.trim() || "활동 이름"}`;

  return (
    <form
      className="space-y-4 rounded-3xl bg-white p-5"
      onSubmit={(event) => {
        event.preventDefault();
        void run(async () => {
          const made = await post<{ folder_name: string }>("/activities", { held_on: heldOn, name });
          toast({ text: `${made.folder_name} 폴더를 만들었습니다.` });
          setName("");
          onCreated();
        });
      }}
    >
      <Field label="날짜" type="date" required value={heldOn} onChange={(e) => setHeldOn(e.target.value)} />
      <Field
        label="활동 이름"
        placeholder="달란트시장"
        required
        maxLength={40}
        value={name}
        onChange={(e) => setName(e.target.value)}
      />
      <p>
        폴더 이름: <b className="tabular-nums">{preview}</b>
      </p>
      <Button type="submit" disabled={busy}>
        🎪 폴더 만들기
      </Button>
    </form>
  );
}
