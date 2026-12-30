import { useState } from "react";
import { call } from "../../api";
import { Icon } from "../../icons";
import { Button, Confirm, LinkButton, Section, momentOf, useAction, useToast } from "../../ui";
import { Checks, type Desk, NextBar } from "./desk";
import { KINDS, type Paper, hrefTo } from "./week";

/** 카톡으로 받은 글 그대로와, 자막에 넣지 않은 전달 사항. */
export function Papers({ desk }: { desk: Desk }) {
  const { week, save, reload } = desk;
  const [removing, setRemoving] = useState<Paper | null>(null);
  const toast = useToast();
  const { busy, run } = useAction();
  const { manuscripts, notes } = week;
  const latest = manuscripts.filter((paper, at) => manuscripts.findIndex((other) => other.kind === paper.kind) === at);
  const older = manuscripts.filter((paper) => !latest.includes(paper));
  const again = (paper: Paper) =>
    run(async () => {
      const body = new FormData();
      body.append("text", paper.text);
      body.append("kind", paper.kind);
      body.append("held_on", week.held_on);
      await save("POST", "/manuscripts", body);
      toast({ text: `${momentOf(paper.received_at)}에 받은 ${KINDS[paper.kind]}로 되돌렸습니다.` });
    });
  return (
    <>
      <div className="max-w-150">
        <div className="mb-4 flex flex-wrap items-center gap-2">
          <h2 className="mr-auto text-xl font-bold tracking-tight">받은 원고</h2>
          {week.can_edit && (
            <LinkButton icon="plus" href={hrefTo(week.held_on, "add")}>
              원고 등록
            </LinkButton>
          )}
        </div>
        <Checks desk={desk} />
        <dl className="mt-4 grid grid-cols-[5rem_minmax(0,1fr)] gap-y-1">
          <dt className="text-soft">제목</dt>
          <dd className="font-medium">{week.title ?? "없음"}</dd>
          <dt className="text-soft">본문</dt>
          <dd className="font-medium">{week.passage ?? "없음"}</dd>
        </dl>
        {notes.length > 0 && (
          <Section title="전달 사항" icon="megaphone">
            <p className="mb-1 text-soft">원고에 함께 적혀 온 말입니다. 자막에는 넣지 않습니다.</p>
            <ul className="divide-y divide-line border-y border-line">
              {notes.map((note, at) => (
                <li key={at} className="py-2.5 leading-snug">
                  {note}
                </li>
              ))}
            </ul>
          </Section>
        )}
        {latest.map((paper) => (
          <Section key={paper.id} title={KINDS[paper.kind]} icon="scroll-text">
            <p className="mb-2 text-soft">{fromText(paper)}</p>
            <p className="rounded-2xl bg-paper px-4 py-3.5 leading-relaxed whitespace-pre-line">{paper.text}</p>
            {week.can_edit && (
              <Button tone="text" icon="trash-2" className="mt-1 -ml-3 text-danger" onClick={() => setRemoving(paper)}>
                등록 취소
              </Button>
            )}
          </Section>
        ))}
        {older.length > 0 && (
          <Section title="이전 원고" icon="history">
            <ul className="space-y-2">
              {older.map((paper) => (
                <li key={paper.id}>
                  <details className="group rounded-2xl bg-paper px-4">
                    <summary className="flex min-h-14 cursor-pointer list-none items-center gap-3 leading-snug">
                      <span className="flex-1">
                        <b className="font-semibold">{KINDS[paper.kind]}</b>
                        <span className="block text-soft">{fromText(paper)}</span>
                      </span>
                      <Icon name="chevron-right" className="size-5 text-soft group-open:rotate-90" />
                    </summary>
                    <p className="pb-3 leading-relaxed whitespace-pre-line">{paper.text}</p>
                    {week.can_edit && (
                      <div className="flex flex-wrap gap-2 pb-4">
                        <Button tone="plain" icon="undo-2" disabled={busy} onClick={() => again(paper)}>
                          이 원고로 되돌리기
                        </Button>
                        <Button tone="text" icon="trash-2" className="text-danger" onClick={() => setRemoving(paper)}>
                          등록 취소
                        </Button>
                      </div>
                    )}
                  </details>
                </li>
              ))}
            </ul>
          </Section>
        )}
      </div>
      <div className="h-6 shrink-0" />
      <NextBar desk={desk} />
      {removing && (
        <Confirm
          title={`${KINDS[removing.kind]} 등록 취소`}
          action="원고 삭제"
          onClose={() => setRemoving(null)}
          onConfirm={async () => {
            await call("DELETE", `/captions/manuscripts/${removing.id}`);
            setRemoving(null);
            await reload();
            toast({ text: "원고 등록을 취소했습니다." });
          }}
        >
          <p>{fromText(removing)}에 받은 원고를 지웁니다. 지운 원고는 되돌릴 수 없습니다.</p>
          <p className="mt-2">
            {latest.includes(removing)
              ? "자막은 이 원고를 등록하기 전으로 돌아갑니다. 그 뒤에 고친 글과 곡 연결도 함께 사라집니다."
              : "지금 자막은 그 뒤에 받은 원고로 만든 것이므로 바뀌지 않습니다."}
          </p>
        </Confirm>
      )}
    </>
  );
}

const fromText = (paper: Paper) => `${paper.sender}, ${momentOf(paper.received_at)}`;
