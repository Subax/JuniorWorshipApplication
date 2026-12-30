import { useEffect, useState } from "react";
import { call, get, post } from "../../api";
import { Stage } from "../../Stage";
import { Icon } from "../../icons";
import { useWidth } from "../../screen";
import { Bar, Button, Confirm, LinkButton, Loaded, Pill, messageOf, useAttempt, useLoad, useToast } from "../../ui";
import { TextBox, Trouble, Warning } from "../discussion/writing";
import { AddSentence, MOST } from "./AddSentence";
import { Steps } from "./Steps";
import { BySection, Quote, Summary } from "./parts";
import { type Draft, type DraftPage, type DraftSentence, KINDS, WIKI, type WikiPage } from "./wiki";

/** 확인할 이유마다 무엇을 보면 되는지. 이유의 이름은 서버가 보낸다. */
const HELP: Record<string, string> = {
  name: "'[이름]' 자리를 '한 어린이'처럼 바꾸면 읽기 쉽습니다.",
  number: "아래 원본과 숫자를 비교하고, 다르면 수정해 주세요.",
  single: "모두의 의견으로 적어도 되는지 확인해 주세요.",
  basis: "사실이면 '맞음'을, 모르는 내용이면 '제외'를 선택해 주세요.",
};

/** 방금 저장한 페이지와, 실행 취소하면 돌아갈 판. 0은 만들기 전이다. */
type SavedPage = WikiPage & { before: number };

/** 저장하기 전의 초안. 사람은 노란 문장만 차례로 확인한다. */
export function DraftScreen({ id }: { id: string }) {
  const [load, reload] = useLoad<Draft>(`/wiki/drafts/${id}`);
  const [saved, setSaved] = useState<SavedPage[] | null>(null);
  const ofEvent = load.state !== "ready" || load.data.event_id !== null;
  return (
    <Stage title={ofEvent ? "행사 정리" : "토론 정리"} back={WIKI} scrollKey={`${id}/${saved !== null}`}>
      {saved ? (
        <Done pages={saved} ofEvent={ofEvent} />
      ) : (
        <Loaded load={load} retry={reload}>
          {(first) => <Review first={first} onSaved={setSaved} />}
        </Loaded>
      )}
    </Stage>
  );
}

/** 화면에 보이는 순서대로, from 다음에 있는 확인할 문장. 뒤에 없으면 처음부터 찾는다. */
function nextOpen({ pages }: Draft, from: number | null): { page: number; sentence: number } | null {
  const all = pages.flatMap(({ sections, sentences }, page) =>
    sections.flatMap((section) => sentences.filter((each) => each.section === section)).map(({ id, state }) => ({ page, sentence: id, open: state === "open" })),
  );
  const start = all.findIndex((each) => each.sentence === from) + 1;
  const next = [...all.slice(start), ...all.slice(0, start)].find((each) => each.open);
  return next ? { page: next.page, sentence: next.sentence } : null;
}

function Review({ first, onSaved }: { first: Draft; onSaved: (pages: SavedPage[]) => void }) {
  const [draft, setDraft] = useState(first);
  const [warning, setWarning] = useState<string | null>(null);
  const [at, setAt] = useState<{ page: number; sentence: number | null }>(() => nextOpen(first, null) ?? { page: 0, sentence: null });
  const [adding, setAdding] = useState(false);
  const toast = useToast();
  const { busy, problem, attempt } = useAttempt();
  const page = draft.pages[at.page]!;
  const show = (sentence: number | null) =>
    sentence !== null && requestAnimationFrame(() => document.getElementById(`sentence-${sentence}`)?.scrollIntoView({ block: "center", behavior: "smooth" }));
  const goNext = (now: Draft, from: number | null) => {
    const next = nextOpen(now, from);
    if (!next) return;
    setAt(next);
    show(next.sentence);
  };
  const settle = async (sentence: DraftSentence, body: { keep: boolean; text?: string }) => {
    const next = await call<Draft>("PUT", `/wiki/drafts/${draft.id}/sentences/${sentence.id}`, body);
    setDraft(next);
    setWarning(next.warning);
    if (sentence.state !== "open") return;
    if (next.left > 0) goNext(next, sentence.id);
    else setAt({ ...at, sentence: null });
  };
  const save = () =>
    attempt(async () => {
      const { pages } = await post<{ pages: number[] }>(`/wiki/drafts/${draft.id}/save`);
      // 만들기를 취소했던 행사 페이지는 판 번호가 이어지므로 번호만으로는 새 페이지인지 알 수 없다.
      const newEvent = draft.pages.some((each) => each.kind === "event" && each.page_id === null);
      const done = await Promise.all(
        pages.map(async (id): Promise<SavedPage> => {
          const saved = await get<WikiPage>(`/wiki/pages/${id}`);
          return { ...saved, before: saved.kind === "event" && newEvent ? 0 : saved.revision - 1 };
        }),
      );
      onSaved(done);
      toast({
        text: "위키에 저장했습니다.",
        undo: () =>
          void (async () => {
            for (const { id, before } of done) await post(`/wiki/pages/${id}/restore`, { revision: before });
            location.hash = WIKI;
            toast({ text: "위키를 저장하기 전으로 돌렸습니다. 초안은 다시 만들어야 합니다." });
          })().catch((error: unknown) => toast({ text: messageOf(error) })),
      });
    });
  const written = draft.pages.some((each) => each.sentences.length > 0);
  const fresh = draft.pages.filter((each) => each.page_id === null).length;
  return (
    <div className="mx-auto flex w-full max-w-240 flex-1 flex-col">
      {draft.event_id !== null && <Steps now={1} />}
      <Warning text={warning} onClose={() => setWarning(null)} />
      <div className="flex flex-1 items-start gap-8 tight:block">
        {draft.pages.length > 1 && <Pages pages={draft.pages} now={at.page} onPick={(next) => setAt({ page: next, sentence: null })} />}
        <article key={at.page} className="min-w-0 flex-1 pb-4">
          <h2 className="text-[1.75rem] leading-snug font-bold tracking-tight phone:text-[1.4375rem]">{page.title}</h2>
          <p className="mt-1 mb-4 text-soft">
            {KINDS[page.kind].name}, {page.page_id === null ? "새 페이지입니다." : "이미 있는 페이지에 더합니다."}
            {draft.dropped > 0 && ` 근거를 찾지 못한 AI 문장 ${draft.dropped}개는 넣지 않았습니다.`}
          </p>
          {page.summary.length > 0 && (
            <>
              <Summary rows={page.summary} />
              <p className="mt-2 mb-6 flex items-center gap-1.5 text-soft">
                <Icon name="lock" className="size-4.5" />앱 기록에서 자동으로 넣은 숫자입니다.
              </p>
            </>
          )}
          <BySection sections={page.sections} sentences={page.sentences}>
            {(sentence) => (
              <Line
                key={sentence.id}
                sentence={sentence}
                draft={draft}
                open={at.sentence === sentence.id}
                onOpen={(open) => setAt({ ...at, sentence: open ? sentence.id : null })}
                onSettle={settle}
              />
            )}
          </BySection>
          <div className="mt-5 flex flex-wrap gap-2">
            <Button tone="plain" icon="plus" onClick={() => setAdding(true)}>
              문장 추가
            </Button>
            <Remove id={draft.id} />
          </div>
        </article>
      </div>
      {draft.left > 0 ? (
        <Bar title={`확인할 문장이 ${draft.left}개 남았습니다`} note="다른 문장도 누르면 수정하거나 제외할 수 있습니다.">
          <Button onClick={() => goNext(draft, at.sentence)}>다음 확인 문장</Button>
        </Bar>
      ) : (
        <Bar
          title={written ? "모두 확인했습니다" : "아직 적은 문장이 없습니다"}
          note={problem ? <Trouble>{problem}</Trouble> : written ? `새 페이지 ${fresh}개, 이미 있는 페이지 ${draft.pages.length - fresh}개를 저장합니다.` : "'문장 추가'로 좋았던 점과 바꿀 점을 적어 주세요."}
        >
          <Button tone={written ? "solid" : "plain"} icon="check" disabled={busy} onClick={save}>
            위키 저장
          </Button>
        </Bar>
      )}
      {adding && (
        <AddSentence
          sections={page.sections}
          sources={draft.sources}
          eventId={draft.event_id}
          onAdd={async (sentence) => {
            const next = await post<Draft>(`/wiki/drafts/${draft.id}/sentences`, { page: at.page, ...sentence });
            setDraft(next);
            setWarning(next.warning);
          }}
          onClose={() => setAdding(false)}
        />
      )}
    </div>
  );
}

const waitingIn = (page: DraftPage) => page.sentences.filter((each) => each.state === "open").length;

/** 이번에 바뀌는 페이지들. 확인할 문장의 수를 노란색으로 알린다. */
function Pages({ pages, now, onPick }: { pages: DraftPage[]; now: number; onPick: (at: number) => void }) {
  const { tight } = useWidth();
  const left = (page: DraftPage) =>
    waitingIn(page) > 0 ? (
      <span aria-label={`확인할 문장 ${waitingIn(page)}개`} className="grid size-7 shrink-0 place-items-center rounded-full bg-sun text-base font-semibold text-sun-ink tabular-nums">
        {waitingIn(page)}
      </span>
    ) : (
      <Icon name="check" className="size-4.5 text-button" />
    );
  if (tight)
    return (
      <nav aria-label="바뀌는 페이지" className="mb-5 flex flex-wrap gap-2">
        {pages.map((page, at) => (
          <Pill key={at} pressed={at === now} onClick={() => onPick(at)}>
            {page.title}
            {left(page)}
          </Pill>
        ))}
      </nav>
    );
  return (
    <nav aria-label="바뀌는 페이지" className="sticky top-0 w-66 shrink-0 space-y-1">
      {pages.map((page, at) => (
        <button
          key={at}
          type="button"
          aria-pressed={at === now}
          className="press flex min-h-15 w-full items-center gap-3 rounded-2xl px-3 py-2 text-left leading-snug hover:bg-paper aria-pressed:bg-leaf"
          onClick={() => onPick(at)}
        >
          <Icon name={KINDS[page.kind].icon} className="size-5.5 text-button" />
          <span className="min-w-0 flex-1">
            <b className="block font-semibold">{page.title}</b>
            <span className="text-soft">{page.page_id === null ? "새 페이지" : "추가"}</span>
          </span>
          {left(page)}
        </button>
      ))}
    </nav>
  );
}

const LOOKS: Record<DraftSentence["state"], string> = {
  open: "bg-sun text-ink",
  ok: "hover:bg-paper",
  done: "hover:bg-paper",
  out: "text-soft",
};

function Line({
  sentence,
  draft,
  open,
  onOpen,
  onSettle,
}: {
  sentence: DraftSentence;
  draft: Draft;
  open: boolean;
  onOpen: (open: boolean) => void;
  onSettle: (sentence: DraftSentence, body: { keep: boolean; text?: string }) => Promise<void>;
}) {
  const { text, old, reasons, state, by_ai } = sentence;
  const [editing, setEditing] = useState(false);
  const [written, setWritten] = useState(text);
  const { busy, problem, attempt } = useAttempt();
  useEffect(() => setEditing(false), [open]);
  const settle = (keep: boolean, next?: string) =>
    attempt(async () => {
      await onSettle(sentence, { keep, text: next });
      setEditing(false);
    });
  const waiting = state === "open";
  return (
    <li id={`sentence-${sentence.id}`} className={`-mx-3 rounded-2xl ${LOOKS[state]} ${open && !waiting ? "bg-paper" : ""}`}>
      <button type="button" aria-expanded={open} className="flex min-h-11 w-full flex-wrap items-center gap-x-3 gap-y-1 rounded-2xl px-3 py-2 text-left leading-relaxed" onClick={() => onOpen(!open)}>
        <span className="min-w-56 flex-1">
          {old && <s className="block text-soft">{old}</s>}
          {state === "out" ? <s>{text}</s> : text}
        </span>
        <span className="flex flex-wrap gap-1.5">
          {by_ai && <Tag>AI 초안</Tag>}
          {waiting && <Tag>확인 필요</Tag>}
          {state === "done" && <Tag>확인함</Tag>}
          {state === "out" && <Tag>제외함</Tag>}
        </span>
      </button>
      {open && (
        <div className="space-y-3 px-3 pt-1 pb-3">
          {waiting &&
            reasons.map((reason) => (
              <p key={reason} className="flex items-start gap-2 leading-snug text-sun-ink">
                <Icon name="triangle-alert" className="mt-0.5 size-5" />
                <span>
                  <b className="font-semibold">{draft.reason_names[reason]}.</b> {HELP[reason]}
                </span>
              </p>
            ))}
          <div className="max-h-72 space-y-3 overflow-y-auto rounded-2xl bg-white p-4 inset-ring inset-ring-line">
            {draft.sources.filter((source) => sentence.sources.includes(source.id)).map((source) => (
              <Quote key={source.id} source={source} />
            ))}
          </div>
          {editing && (
            <TextBox autoFocus aria-label="문장 수정" rows={2} maxLength={MOST} className="field min-h-20" value={written} onChange={(event) => setWritten(event.target.value)} />
          )}
          <Trouble>{problem}</Trouble>
          <div className="flex flex-wrap justify-end gap-2">
            {editing ? (
              <>
                <Button tone="plain" disabled={busy} onClick={() => setEditing(false)}>
                  취소
                </Button>
                <Button tone="plain" icon="check" disabled={busy || !written.trim()} onClick={() => settle(true, written.trim())}>
                  수정 완료
                </Button>
              </>
            ) : state === "out" ? (
              <Button tone="plain" icon="undo-2" disabled={busy} onClick={() => settle(true)}>
                복원
              </Button>
            ) : (
              <>
                <Button tone="plain" disabled={busy} onClick={() => settle(false)}>
                  제외
                </Button>
                <Button
                  tone="plain"
                  icon="pencil"
                  disabled={busy}
                  onClick={() => {
                    setWritten(text);
                    setEditing(true);
                  }}
                >
                  수정
                </Button>
                {waiting && (
                  <Button tone="plain" icon="check" disabled={busy} onClick={() => settle(true)}>
                    맞음
                  </Button>
                )}
              </>
            )}
          </div>
        </div>
      )}
    </li>
  );
}

const Tag = ({ children }: { children: string }) => (
  <span className="rounded-full bg-white px-2.5 text-base leading-7 font-medium whitespace-nowrap text-ink inset-ring inset-ring-rim">{children}</span>
);

/** 지운 초안은 되살릴 수 없으므로 확인을 받는다. */
function Remove({ id }: { id: number }) {
  const [asking, setAsking] = useState(false);
  return (
    <>
      <Button tone="text" icon="trash-2" className="font-normal text-soft" onClick={() => setAsking(true)}>
        초안 삭제
      </Button>
      {asking && (
        <Confirm
          title="이 초안을 삭제할까요?"
          action="초안 삭제"
          onClose={() => setAsking(false)}
          onConfirm={async () => {
            await call("DELETE", `/wiki/drafts/${id}`);
            location.hash = WIKI;
          }}
        >
          <p>확인하고 고친 문장이 모두 지워집니다. 위키의 페이지와 원래 자료는 그대로 남습니다.</p>
        </Confirm>
      )}
    </>
  );
}

const Done = ({ pages, ofEvent }: { pages: SavedPage[]; ofEvent: boolean }) => (
  <div className="mx-auto flex w-full max-w-208 flex-1 flex-col">
    {ofEvent && <Steps now={3} />}
    <h2 className="flex items-center gap-3 text-[1.75rem] leading-snug font-bold tracking-tight phone:text-[1.4375rem]">
      <Icon name="circle-check" className="size-8 text-button" />
      위키에 저장했습니다
    </h2>
    <p className="mt-1 mb-4 text-soft">{ofEvent ? "비슷한 행사를 준비할 때 배운 점이 다시 나옵니다." : "위키의 질문 칸에서 이 내용을 찾을 수 있습니다."}</p>
    <ul className="divide-y divide-line border-y border-line">
      {pages.map((page) => (
        <li key={page.id}>
          <a href={`${WIKI}/${page.id}`} className="press flex min-h-15 items-center gap-4 px-2 py-2 leading-snug hover:bg-paper">
            <Icon name={KINDS[page.kind].icon} className="size-6 text-button" />
            <span className="min-w-0 flex-1">
              <b className="block font-semibold">{page.title}</b>
              <span className="text-soft">
                {KINDS[page.kind].name}, {page.before === 0 ? "새 페이지" : "내용 추가"}
              </span>
            </span>
            <Icon name="chevron-right" className="size-5.5 text-edge" />
          </a>
        </li>
      ))}
    </ul>
    <div className="mt-5">
      <LinkButton tone="solid" href={WIKI}>
        위키 목록
      </LinkButton>
    </div>
  </div>
);
