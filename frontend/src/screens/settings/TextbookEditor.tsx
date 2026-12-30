import { useState } from "react";
import type { Page, Week } from "../../api";
import { IconButton } from "../../Stage";
import { Actions, Button, Choices, Dialog, Field, LinkButton, Picker, Section, useToast } from "../../ui";
import { useDraft } from "./drafts";

const KINDS: Record<Page["kind"], string> = {
  read: "함께 읽기",
  talk: "이야기 나누기",
  flip: "카드 넘기기",
  quiz: "퀴즈",
  mission: "미션",
  profile: "소개 카드",
  video: "영상",
  finish: "마무리",
};
const ITEM = { emoji: "🌱", text: "" };
/** 영상은 파일을 앱에 넣어야 해서 여기에서 새로 만들지 않는다. */
const BLANK: Record<Exclude<Page["kind"], "video">, Page> = {
  read: { kind: "read", tip: "", emoji: "🌱", title: "", lines: [{ who: "teacher", text: "" }] },
  talk: { kind: "talk", tip: "", title: "", ideas: [ITEM, ITEM] },
  flip: { kind: "flip", tip: "", title: "", cards: [{ ...ITEM, back: "" }] },
  quiz: { kind: "quiz", tip: "", question: "", choices: [0, 1, 2, 3].map((n) => ({ text: "", why: "", correct: n === 0 })) },
  mission: { kind: "mission", tip: "", title: "", spots: [ITEM] },
  profile: { kind: "profile", tip: "", title: "", picks: [{ label: "", options: [ITEM, ITEM] }] },
  finish: { kind: "finish", tip: "", title: "" },
};
const nameOf = (page: Page) => (page.kind === "quiz" ? page.question : page.title);

const swap = <T,>(list: T[], at: number, to: number) => {
  const next = [...list];
  [next[at], next[to]] = [next[to]!, next[at]!];
  return next;
};
const put = <T,>(list: T[], at: number, item: T) => list.map((each, index) => (index === at ? item : each));
const drop = <T,>(list: T[], at: number) => list.filter((_, index) => index !== at);

export function TextbookEditor() {
  const [{ weeks }, change] = useDraft("textbook");
  const [at, setAt] = useState(0);
  const [open, setOpen] = useState<{ page: Page; index: number | null } | null>(null);
  const [adding, setAdding] = useState(false);
  const toast = useToast();
  const week = weeks[at]!;
  const write = (next: Partial<Week>) => change({ weeks: put(weeks, at, { ...week, ...next }) });

  return (
    <div className="w-full max-w-184">
      <Choices label="주차" options={weeks.map((_, index) => ({ value: index, label: `${index + 1}주차` }))} value={at} onChange={setAt} />
      <div className="mt-5 space-y-4">
        <Field label="제목" value={week.title} onChange={(event) => write({ title: event.target.value })} />
        <Field label="선생님에게 보이는 할 일" value={week.guide} onChange={(event) => write({ guide: event.target.value })} />
        <Field label="꼭 전할 말" value={week.message} onChange={(event) => write({ message: event.target.value })} />
        <p className="text-soft">글 안의 {"{교회}"}와 {"{부서}"}는 설정한 이름으로 바뀝니다.</p>
      </div>
      <Section
        title={`화면 ${week.pages.length}장`}
        icon="book-open"
        action={
          <LinkButton tone="text" href={`#/textbook/${at + 1}/1`}>
            교재 열기
          </LinkButton>
        }
      >
        <ol className="divide-y divide-line border-y border-line">
          {week.pages.map((page, index) => (
            <li key={index} className="flex items-center gap-1 py-1.5">
              <span className="w-7 shrink-0 text-soft tabular-nums">{index + 1}</span>
              <button type="button" className="press min-h-12 flex-1 rounded-xl px-2 text-left leading-snug hover:bg-paper" onClick={() => setOpen({ page, index })}>
                <b className="block font-semibold">{nameOf(page) || "제목 없음"}</b>
                <span className="block text-soft">{KINDS[page.kind]}</span>
              </button>
              <IconButton icon="arrow-up" label={`${index + 1}번 화면 위로`} disabled={index === 0} onClick={() => write({ pages: swap(week.pages, index, index - 1) })} />
              <IconButton
                icon="arrow-down"
                label={`${index + 1}번 화면 아래로`}
                disabled={index === week.pages.length - 1}
                onClick={() => write({ pages: swap(week.pages, index, index + 1) })}
              />
            </li>
          ))}
        </ol>
        <Button tone="plain" icon="plus" className="mt-4" onClick={() => setAdding(true)}>
          화면 추가
        </Button>
      </Section>
      {adding && (
        <Dialog title="추가할 화면" onClose={() => setAdding(false)}>
          <div className="grid grid-cols-2 gap-2">
            {Object.entries(BLANK).map(([kind, page]) => (
              <Button
                key={kind}
                tone="plain"
                onClick={() => {
                  setAdding(false);
                  setOpen({ page, index: null });
                }}
              >
                {KINDS[page.kind]}
              </Button>
            ))}
          </div>
          <Actions>
            <Button tone="plain" onClick={() => setAdding(false)}>
              취소
            </Button>
          </Actions>
        </Dialog>
      )}
      {open && (
        <Dialog title={open.index === null ? `${KINDS[open.page.kind]} 추가` : `${open.index + 1}번 화면, ${KINDS[open.page.kind]}`} wide onClose={() => setOpen(null)}>
          <EditPage
            page={open.page}
            onClose={() => setOpen(null)}
            onDone={(page) => {
              write({ pages: open.index === null ? [...week.pages, page] : put(week.pages, open.index, page) });
              setOpen(null);
            }}
            onDelete={
              open.index === null || week.pages.length === 1
                ? undefined
                : () => {
                    const { index } = open;
                    write({ pages: drop(week.pages, index!) });
                    setOpen(null);
                    toast({ text: "화면을 뺐습니다. 적용을 눌러야 교재에 반영됩니다.", undo: () => change({ weeks }) });
                  }
            }
          />
        </Dialog>
      )}
    </div>
  );
}

function EditPage({ page: first, onDone, onDelete, onClose }: { page: Page; onDone: (page: Page) => void; onDelete?: () => void; onClose: () => void }) {
  const [page, setPage] = useState(first);
  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        onDone(page);
      }}
    >
      <PageFields page={page} onChange={setPage} />
      <Text label="선생님 도움말 (선택)" optional value={page.tip} onChange={(tip) => setPage({ ...page, tip })} />
      <Actions>
        {onDelete && (
          <Button tone="text" icon="trash-2" className="mr-auto" onClick={onDelete}>
            화면 삭제
          </Button>
        )}
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit">확인</Button>
      </Actions>
    </form>
  );
}

const Text = ({ label, value, optional, onChange }: { label: string; value: string; optional?: boolean; onChange: (value: string) => void }) => (
  <label className="block">
    <span className="font-semibold">{label}</span>
    <textarea rows={value.length > 40 ? 3 : 1} required={!optional} className="field mt-1" value={value} onChange={(event) => onChange(event.target.value)} />
  </label>
);

const WHO = [
  { value: "teacher" as const, label: "선생님" },
  { value: "friend" as const, label: "새 친구" },
  { value: "all" as const, label: "함께" },
];

function PageFields({ page, onChange }: { page: Page; onChange: (page: Page) => void }) {
  if (page.kind === "quiz")
    return (
      <>
        <Text label="질문" value={page.question} onChange={(question) => onChange({ ...page, question })} />
        <fieldset className="space-y-3">
          <legend className="font-semibold">보기 네 개. 정답 하나를 선택합니다.</legend>
          {page.choices.map((choice, index) => (
            <div key={index} className={`rounded-2xl p-3 ${choice.correct ? "bg-leaf" : "bg-paper"}`}>
              <label className="mb-2 flex min-h-11 items-center gap-2 font-medium">
                <input
                  type="radio"
                  name="answer"
                  className="size-6 accent-button"
                  checked={choice.correct}
                  onChange={() => onChange({ ...page, choices: page.choices.map((each, other) => ({ ...each, correct: other === index })) })}
                />
                {index + 1}번 보기{choice.correct && ", 정답"}
              </label>
              <input
                aria-label={`${index + 1}번 보기`}
                required
                className="field"
                value={choice.text}
                onChange={(event) => onChange({ ...page, choices: put(page.choices, index, { ...choice, text: event.target.value }) })}
              />
              <input
                aria-label={`${index + 1}번 보기 설명`}
                placeholder="골랐을 때 나오는 설명"
                className="field mt-2"
                value={choice.why}
                onChange={(event) => onChange({ ...page, choices: put(page.choices, index, { ...choice, why: event.target.value }) })}
              />
            </div>
          ))}
        </fieldset>
      </>
    );
  const title = <Text label="제목" value={page.title} onChange={(next) => onChange({ ...page, title: next })} />;
  switch (page.kind) {
    case "read":
      return (
        <>
          <div className="grid grid-cols-[5.5rem_1fr] gap-3">
            <Text label="그림" value={page.emoji} onChange={(emoji) => onChange({ ...page, emoji })} />
            {title}
          </div>
          <Rows label="읽을 글" rows={page.lines} blank={{ who: "all", text: "" }} onChange={(lines) => onChange({ ...page, lines })}>
            {(line, set) => (
              <>
                <div className="w-32">
                  <Picker label="읽는 사람" shown={false} options={WHO} value={line.who} onChange={(who) => set({ ...line, who })} />
                </div>
                <Words label="글" value={line.text} onChange={(text) => set({ ...line, text })} />
              </>
            )}
          </Rows>
        </>
      );
    case "talk":
      return (
        <>
          {title}
          <Items label="생각 카드" rows={page.ideas} onChange={(ideas) => onChange({ ...page, ideas })} />
        </>
      );
    case "mission":
      return (
        <>
          {title}
          <Items label="찾아갈 곳" rows={page.spots} onChange={(spots) => onChange({ ...page, spots })} />
        </>
      );
    case "flip":
      return (
        <>
          {title}
          <Rows label="카드" rows={page.cards} blank={{ ...ITEM, back: "" }} onChange={(cards) => onChange({ ...page, cards })}>
            {(card, set) => (
              <>
                <Emoji value={card.emoji} onChange={(emoji) => set({ ...card, emoji })} />
                <Words label="앞면" value={card.text} onChange={(text) => set({ ...card, text })} />
                <Words label="뒷면" value={card.back} onChange={(back) => set({ ...card, back })} />
              </>
            )}
          </Rows>
        </>
      );
    case "profile":
      return (
        <>
          {title}
          {page.picks.map((pick, index) => (
            <div key={index} className="rounded-2xl bg-paper p-3">
              <Text label={`${index + 1}번째 질문`} value={pick.label} onChange={(label) => onChange({ ...page, picks: put(page.picks, index, { ...pick, label }) })} />
              <div className="mt-3">
                <Items label="보기" rows={pick.options} onChange={(options) => onChange({ ...page, picks: put(page.picks, index, { ...pick, options }) })} />
              </div>
            </div>
          ))}
        </>
      );
    case "video":
      return (
        <>
          {title}
          <p className="text-soft">영상 파일은 앱에 들어 있는 {page.file}입니다. 여기에서는 제목만 바꿀 수 있습니다.</p>
        </>
      );
    case "finish":
      return title;
  }
}

/** 한 줄씩 추가하고 빼는 목록. */
function Rows<T>({
  label,
  rows,
  blank,
  onChange,
  children,
}: {
  label: string;
  rows: T[];
  blank: NoInfer<T>;
  onChange: (rows: T[]) => void;
  children: (row: T, set: (row: T) => void) => React.ReactNode;
}) {
  return (
    <fieldset>
      <legend className="mb-1 font-semibold">{label}</legend>
      <ul className="space-y-2">
        {rows.map((row, index) => (
          <li key={index} className="flex flex-wrap items-center gap-2">
            {children(row, (next) => onChange(put(rows, index, next)))}
            <IconButton icon="x" label={`${label} ${index + 1}번 삭제`} disabled={rows.length === 1} onClick={() => onChange(drop(rows, index))} />
          </li>
        ))}
      </ul>
      <Button tone="text" icon="plus" className="mt-1 -ml-2" onClick={() => onChange([...rows, blank])}>
        {label} 추가
      </Button>
    </fieldset>
  );
}

const Items = ({ label, rows, onChange }: { label: string; rows: (typeof ITEM)[]; onChange: (rows: (typeof ITEM)[]) => void }) => (
  <Rows label={label} rows={rows} blank={ITEM} onChange={onChange}>
    {(item, set) => (
      <>
        <Emoji value={item.emoji} onChange={(emoji) => set({ ...item, emoji })} />
        <Words label="글" value={item.text} onChange={(text) => set({ ...item, text })} />
      </>
    )}
  </Rows>
);

const Emoji = ({ value, onChange }: { value: string; onChange: (value: string) => void }) => (
  <input aria-label="그림" required className="field w-16 px-1 text-center text-xl" value={value} onChange={(event) => onChange(event.target.value)} />
);
const Words = ({ label, value, onChange }: { label: string; value: string; onChange: (value: string) => void }) => (
  <input aria-label={label} placeholder={label} required className="field min-w-32 flex-1" value={value} onChange={(event) => onChange(event.target.value)} />
);
