import { useRef } from "react";
import { get } from "../../api";
import { Icon } from "../../icons";
import { Button, useAttempt, useToast } from "../../ui";
import { Pictures } from "./Picture";
import { Checks, Clash, type Desk, NextBar, SaveBar, putSeen, savedText } from "./desk";
import { type Slide, type Week, checksAt, useUnsaved, weekPath } from "./week";

interface Words {
  body: string;
  note: string;
  video: boolean;
}
/** base는 고치기 시작할 때 저장되어 있던 글. 저장할 때 이 글이 그대로인지 확인한다. */
interface Draft {
  words: Words;
  base: Words;
}
const wordsOf = ({ body, note, video }: Slide): Words => ({ body, note, video });
const same = (one: Words, other: Words) => one.body === other.body && one.note === other.note && one.video === other.video;
const MOST = 20_000;
const MOST_NOTE = 500;

/** 말씀 자막 한 장. 위에서 화면에 나올 모습을 보고 아래에서 글을 고친다. */
export function SlidePane({ desk, at }: { desk: Desk; at: number }) {
  const { week, reload } = desk;
  const slide = week.slides[at]!;
  const saved = wordsOf(slide);
  const [draft, setDraft] = useUnsaved<Draft>(week.held_on, `slide-${at + 1}`);
  const { busy, problem, attempt } = useAttempt();
  const toast = useToast();
  const box = useRef<HTMLTextAreaElement>(null);
  const words = draft?.words ?? saved;
  const base = draft?.base ?? saved;
  const clash = draft !== null && !busy && !same(base, saved);
  const change = (next: Partial<Words>) => {
    const changed = { ...words, ...next };
    setDraft(same(changed, base) ? null : { words: changed, base });
  };

  /** 다른 자막만 바뀌었으면 그대로 저장하도록, 저장하기 바로 전에 다시 읽어 이 장의 글을 비교한다. */
  const put = async (next: Words, expected: Words): Promise<Week | null> => {
    const { slides, revision } = await get<Week>(weekPath(week.held_on));
    const now = slides[at];
    if (!now || !same(wordsOf(now), expected)) return null;
    return putSeen(desk, `/slides/${now.id}`, next, revision);
  };
  const store = () =>
    attempt(async () => {
      const after = await put(words, base);
      if (after === null) return reload();
      setDraft(null);
      const kept = after.slides[at]!;
      toast({
        text: savedText(week, after),
        undo: () =>
          void attempt(async () => {
            if ((await put(base, wordsOf(kept))) === null) toast({ text: "그사이 글이 바뀌어 되돌리지 않았습니다." });
          }),
      });
    });

  /** 고른 글자를 빨간 글씨 기호로 묶는다. 고른 글자가 없으면 커서 자리에 기호만 넣는다. */
  const paint = () => {
    const { selectionStart: from, selectionEnd: to } = box.current!;
    const { body } = words;
    change({ body: `${body.slice(0, from)}<${body.slice(from, to)}>${body.slice(to)}` });
    focusAt(from + 1, to + 1);
  };
  const cut = () => {
    const { selectionStart: at } = box.current!;
    change({ body: `${words.body.slice(0, at).trimEnd()}\n\n${words.body.slice(at).trimStart()}` });
    focusAt(words.body.slice(0, at).trimEnd().length + 2);
  };
  const focusAt = (from: number, to = from) =>
    requestAnimationFrame(() => {
      box.current?.focus();
      box.current?.setSelectionRange(from, to);
    });

  return (
    <>
      <div className="max-w-150 space-y-4">
        <h2 className="text-xl font-bold tracking-tight">{slide.name}</h2>
        <Pictures text={words.body} video={words.video} font={week.font} />
        {words.note && !week.can_edit && (
          <p className="text-soft">
            <b className="font-semibold">화면 지시</b> {words.note}
          </p>
        )}
        {clash && <Clash theirs={saved.video ? "영상 자리" : saved.body} onTheirs={() => setDraft(null)} onMine={() => setDraft({ words, base: saved })} />}
        {!draft && <Checks desk={desk} />}
        {week.can_edit && (
          <div className="space-y-4">
            {!words.video && (
              <div>
                <div className="mb-1.5 flex flex-wrap items-center gap-x-1">
                  <label htmlFor="body" className="mr-auto font-semibold">
                    자막 글
                  </label>
                  <Button tone="text" icon="pencil" onClick={paint}>
                    빨간 글씨
                  </Button>
                  <Button tone="text" icon="scissors" onClick={cut}>
                    장 나눔
                  </Button>
                </div>
                <textarea
                  ref={box}
                  id="body"
                  rows={4}
                  maxLength={MOST}
                  className="field field-sizing-content min-h-28 leading-relaxed"
                  value={words.body}
                  onChange={(event) => change({ body: event.target.value })}
                />
                <p className="mt-1 text-soft">&lt; &gt;로 묶은 말은 빨간 글씨로 나옵니다. 빈 줄을 넣으면 두 장으로 나뉩니다.</p>
              </div>
            )}
            <label className="block">
              <span className="font-semibold">화면 지시 메모</span>
              <input
                className="field mt-1"
                maxLength={MOST_NOTE}
                placeholder="예: 검은색 배경에 하얀 글씨"
                value={words.note}
                onChange={(event) => change({ note: event.target.value })}
              />
              <span className="mt-1 block text-base text-soft">자막에는 나오지 않고 방송반에게만 보입니다.</span>
            </label>
            <label className="flex min-h-11 items-center gap-3">
              <input type="checkbox" className="size-6 shrink-0 accent-button" checked={words.video} onChange={(event) => change({ video: event.target.checked })} />
              영상이 들어갈 자리
            </label>
          </div>
        )}
        <Source text={slide.source} open={checksAt(week, `slide-${at + 1}`).some((check) => check.kind === "added" && !check.done)} />
      </div>
      <div className="h-6 shrink-0" />
      {draft ? <SaveBar week={week} busy={busy || clash} problem={problem} onSave={store} onCancel={() => setDraft(null)} /> : <NextBar desk={desk} />}
    </>
  );
}

/** 받은 글과 견주어 볼 수 있도록 원고의 같은 부분을 그대로 보여 준다. */
const Source = ({ text, open }: { text: string; open: boolean }) => (
  <details open={open} className="group rounded-2xl bg-paper px-4">
    <summary className="flex min-h-12 cursor-pointer list-none items-center gap-2 font-semibold">
      <Icon name="scroll-text" className="size-5 text-button" />
      <span className="flex-1">받은 원고의 글</span>
      <Icon name="chevron-right" className="size-5 text-soft group-open:rotate-90" />
    </summary>
    <p className="pb-4 leading-relaxed whitespace-pre-line">{text || "빈 자료로 왔습니다."}</p>
  </details>
);
