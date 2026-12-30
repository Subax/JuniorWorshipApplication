import { useState } from "react";
import { post } from "../../api";
import { Icon } from "../../icons";
import { Bar, Button, LinkButton, Problem, Section, useAttempt, useToast } from "../../ui";
import { useSettings } from "./drafts";

interface Found {
  /** 아이 문서의 칸은 같은 key로 여러 줄이 온다. */
  changes: { key: string; name: string }[];
}

/** 설정만 담은 파일을 만들고, 다른 교회에서 만든 파일을 골라서 적용한다. */
export function Bundle() {
  const { refresh } = useSettings();
  const [bundle, setBundle] = useState<unknown>(null);
  const [changes, setChanges] = useState<Found["changes"] | null>(null);
  const [skipped, setSkipped] = useState<Set<string>>(new Set());
  const { busy, problem, attempt } = useAttempt();
  const toast = useToast();
  const keys = [...new Set(changes?.map((change) => change.key))];
  const chosen = keys.filter((key) => !skipped.has(key));

  const read = (file: File) =>
    attempt(async () => {
      setChanges(null);
      setSkipped(new Set());
      const text = await file.text();
      let body: unknown;
      try {
        body = JSON.parse(text);
      } catch {
        body = null;
      }
      setBundle(body);
      setChanges((await post<Found>("/settings/import", { bundle: body, apply: false })).changes);
    });
  const apply = () =>
    attempt(async () => {
      await post("/settings/import", { bundle, only: chosen, apply: true });
      await refresh();
      setChanges(null);
      toast({ text: "가져온 설정을 적용했습니다. 변경 기록에서 이전으로 되돌릴 수 있습니다." });
    });

  return (
    <>
      <div className="w-full max-w-184">
        <Section title="설정 내보내기" icon="download">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="min-w-52 flex-1">교회 이름, 색, 배경, 문구, 기준, 교재를 파일로 만듭니다. 학생과 선생님 정보, 연결 키는 들어가지 않습니다.</p>
            <LinkButton href="/api/settings/export" download="주니어워십 설정.json" icon="download">
              파일 저장
            </LinkButton>
          </div>
        </Section>
        <Section title="설정 가져오기" icon="upload">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="min-w-52 flex-1">내보낸 파일을 선택하면 달라지는 항목을 먼저 보여 드립니다.</p>
            <label className="press inline-flex min-h-11.5 items-center gap-2 rounded-xl px-4.5 font-semibold inset-ring inset-ring-rim hover:bg-paper has-focus-visible:outline-3">
              <Icon name="upload" className="size-4.5" />
              파일 선택
              <input
                type="file"
                accept=".json,application/json"
                className="sr-only"
                disabled={busy}
                onChange={(event) => {
                  const [file] = event.target.files ?? [];
                  event.target.value = "";
                  if (file) void read(file);
                }}
              />
            </label>
          </div>
          {!changes && <Problem>{problem}</Problem>}
          {changes?.length === 0 && <p className="mt-4 rounded-2xl bg-paper p-4">지금 설정과 같습니다. 바뀌는 항목이 없습니다.</p>}
          {changes && changes.length > 0 && (
            <ul className="mt-4 divide-y divide-line border-y border-line">
              {keys.map((key) => (
                <li key={key}>
                  <label className="flex min-h-13 items-center gap-3 py-1.5 font-medium">
                    <input
                      type="checkbox"
                      className="size-6 shrink-0 accent-button"
                      checked={!skipped.has(key)}
                      onChange={(event) => {
                        const next = new Set(skipped);
                        event.target.checked ? next.delete(key) : next.add(key);
                        setSkipped(next);
                      }}
                    />
                    {changes.filter((change) => change.key === key).map((change) => change.name).join(", ")}
                  </label>
                </li>
              ))}
            </ul>
          )}
        </Section>
      </div>
      {changes && changes.length > 0 && (
        <Bar title={`${chosen.length}개 항목 적용`} note={problem ? <Problem>{problem}</Problem> : "선택하지 않은 항목은 지금 설정을 그대로 씁니다."}>
          <Button icon="check" disabled={busy || chosen.length === 0} onClick={apply}>
            가져온 설정 적용
          </Button>
        </Bar>
      )}
    </>
  );
}
