import { useState } from "react";
import { get } from "../../api";
import { Icon } from "../../icons";
import { Private } from "../../privacy";
import { Actions, Button, Dialog, Loaded, momentOf, useAction, useLoad } from "../../ui";
import { type Cell, type ChildForm, type ChildPage, cellsIn, formWith, sameValue, textOf, valueOf } from "./form";

interface Change {
  revision: number;
  change: string;
  teacher: string;
  saved_at: string;
}

interface Props {
  path: string;
  page: ChildPage;
  onRestore: (revision: number) => Promise<void>;
  onClose: () => void;
}

/** 누가 언제 무엇을 바꿨는지 보여 주고, 고른 때의 내용으로 복구한다. 고칠 수 없는 선생님에게는 목록만 보여 준다. */
export const History = (props: Props) => (
  <Dialog title="변경 기록" wide onClose={props.onClose}>
    <Changes {...props} />
  </Dialog>
);

function Changes({ path, page, onRestore, onClose }: Props) {
  const [load, reload] = useLoad<Change[]>(`${path}/history`);
  const [chosen, setChosen] = useState<{ revision: number; document: ChildForm } | null>(null);
  const { busy, run } = useAction();
  const choose = (revision: number) =>
    run(async () => setChosen({ revision, document: await get<ChildForm>(`${path}/history/${revision}`) }));
  return (
    <>
      <Loaded load={load} retry={reload}>
        {(changes) => (
          <ol className="divide-y divide-line border-y border-line">
            {[...changes, null].map((change) => {
              const revision = change?.revision ?? 0;
              return (
                <li key={revision} className="py-2.5">
                  <div className="flex items-center gap-3">
                    <p className="flex-1 leading-snug">
                      <b className="font-semibold">{change?.change ?? "처음 상태"}</b>
                      <span className="block text-base text-soft">
                        {change ? `${change.teacher} 선생님, ${momentOf(change.saved_at)}` : "모든 칸이 미입력"}
                      </span>
                    </p>
                    {revision === page.revision ? (
                      <span className="px-3 text-soft">지금 내용</span>
                    ) : (
                      page.can_edit &&
                      chosen?.revision !== revision && (
                        <Button tone="plain" disabled={busy} onClick={() => choose(revision)}>
                          복구
                        </Button>
                      )
                    )}
                  </div>
                  {chosen?.revision === revision && (
                    <div className="mt-2 rounded-2xl bg-paper p-4">
                      <Difference all={cellsIn(formWith(page.custom_fields))} now={page.document} then={chosen.document} />
                      <div className="mt-3 flex flex-wrap gap-2">
                        <Button icon="history" disabled={busy} onClick={() => run(() => onRestore(revision))}>
                          이 내용으로 복구
                        </Button>
                        <Button tone="plain" autoFocus onClick={() => setChosen(null)}>
                          취소
                        </Button>
                      </div>
                    </div>
                  )}
                </li>
              );
            })}
          </ol>
        )}
      </Loaded>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
      </Actions>
    </>
  );
}

/** 복구하면 달라지는 것만 보여 준다. */
function Difference({ all, now, then }: { all: Cell[]; now: ChildForm; then: ChildForm }) {
  const cells = all.filter((cell) => !sameValue(valueOf(now, cell), valueOf(then, cell)));
  const kept = new Set(then.records.map((record) => record.id));
  const lost = now.records.filter((record) => !kept.has(record.id)).length;
  const back = then.records.length - (now.records.length - lost);
  if (cells.length === 0 && lost === 0 && back === 0) return <p>지금 내용과 같습니다.</p>;
  return (
    <ul className="space-y-1">
      {cells.map((cell) => (
        <li key={cell.key}>
          <span className="text-soft">{cell.name}:</span> <Private>{textOf(cell, valueOf(now, cell)) || "미입력"}</Private>
          <Icon name="arrow-right" className="mx-1.5 inline size-4 text-soft" />
          <span className="sr-only">대신 </span>
          <b className="font-semibold">
            <Private>{textOf(cell, valueOf(then, cell)) || "미입력"}</Private>
          </b>
        </li>
      ))}
      {lost > 0 && <li>기록 {lost}건 제외</li>}
      {back > 0 && <li>기록 {back}건 다시 추가</li>}
    </ul>
  );
}
