import { useEffect, useRef, useState } from "react";
import { get, post } from "../../api";
import { LinkTabs, Stage } from "../../Stage";
import { Icon } from "../../icons";
import { useWidth } from "../../screen";
import { Bar, Button, Dock, LinkButton, Loaded, Section, messageOf, momentOf, useAction, useLoad, useToast } from "../../ui";
import { BySection, PageLinks, Quote, Summary, withDays } from "./parts";
import { KINDS, type Sentence, SOURCE_ICONS, type SourceKind, WIKI, type WikiPage, dayOf } from "./data";

interface Original {
  id: number;
  kind: SourceKind;
  title: string;
  text: string;
}

/** 위키 한 쪽. 문장을 누르면 근거가 된 원본이 아래에 나온다. */
export function PageScreen({ id, log }: { id: string; log: boolean }) {
  const [load, reload] = useLoad<WikiPage>(`/wiki/pages/${id}`);
  const tabs = (
    <LinkTabs
      label="페이지 보기"
      tabs={[
        { href: `${WIKI}/${id}`, name: "본문", current: !log },
        { href: `${WIKI}/${id}/log`, name: "변경 기록", current: log },
      ]}
    />
  );
  return (
    <Stage title="주니어 위키" back={WIKI} tabs={tabs} scrollKey={`${id}/${log}`}>
      <Loaded load={load} retry={reload}>
        {(page) => (
          <div className="mx-auto flex w-full max-w-240 flex-1 flex-col">
            <header className="mb-5">
              <h2 className="text-[1.75rem] leading-snug font-bold tracking-tight phone:text-[1.4375rem]">{page.title}</h2>
              <p className="mt-1 flex items-center gap-1.5 text-soft">
                <Icon name={KINDS[page.kind].icon} className="size-4.5" />
                {KINDS[page.kind].name}, {dayOf(page.saved_at)} 저장
              </p>
            </header>
            {log ? <Log page={page} reload={reload} /> : <Body page={page} />}
          </div>
        )}
      </Loaded>
    </Stage>
  );
}

function Body({ page }: { page: WikiPage }) {
  const { tight } = useWidth();
  const [picked, setPicked] = useState<Sentence | null>(null);
  const pickedAt = useRef<HTMLButtonElement>(null);
  const summary = page.summary.length > 0 && <Summary rows={page.summary} className={tight ? "mb-6" : "w-76 shrink-0 self-start"} />;
  // 관련 페이지는 이 페이지가 가리키는 것과 이 페이지를 가리키는 것을 함께 보여 준다.
  const related = [...page.links, ...page.linked_from.filter((each) => !page.links.some((link) => link.id === each.id))];
  const numberOf = (source: number) => page.sources.findIndex((each) => each.id === source) + 1;
  return (
    <>
      <div className="flex items-start gap-8 tight:block">
        {tight && summary}
        <article className="min-w-0 flex-1 pb-4">
          {page.sentences.length === 0 && <p className="border-y border-line py-5 text-soft">아직 적은 문장이 없습니다.</p>}
          <BySection sections={page.sections} sentences={page.sentences}>
            {(sentence) => (
              <li key={`${sentence.section}/${sentence.text}`}>
                <button
                  ref={sentence === picked ? pickedAt : undefined}
                  type="button"
                  aria-pressed={sentence === picked}
                  className="-mx-3 block scroll-mb-84 min-h-11 w-[calc(100%+1.5rem)] rounded-xl px-3 py-2 text-left leading-relaxed hover:bg-paper aria-pressed:bg-leaf-deep"
                  onClick={() => setPicked(sentence === picked ? null : sentence)}
                >
                  {sentence.text}{" "}
                  <span className="font-semibold whitespace-nowrap text-button">{sentence.sources.map((source) => `[${numberOf(source)}]`).join("")}</span>
                </button>
              </li>
            )}
          </BySection>
          {related.length > 0 && (
            <Section title="관련 페이지">
              <PageLinks pages={related} />
            </Section>
          )}
          {page.sources.length > 0 && (
            <Section title="근거">
              <ol className="space-y-1.5 leading-snug">
                {page.sources.map((source, index) => (
                  <li key={source.id} className="flex items-start gap-2">
                    <b className="w-7 shrink-0 text-button tabular-nums">[{index + 1}]</b>
                    <Icon name={SOURCE_ICONS[source.kind]} className="mt-0.5 size-4.5 text-button" />
                    {source.name}
                  </li>
                ))}
              </ol>
            </Section>
          )}
        </article>
        {!tight && summary}
      </div>
      {picked ? (
        <Evidence
          key={picked.text}
          sources={picked.sources}
          numberOf={numberOf}
          onShown={() => pickedAt.current?.scrollIntoView({ block: "nearest", behavior: "smooth" })}
          onClose={() => setPicked(null)}
        />
      ) : (
        <Bar title="문장을 누르면 근거가 나옵니다" note="후기, 앱 기록, 토론, 드라이브 문서에서 가져왔습니다.">
          {page.can_edit && page.event_id !== null && <LinkButton href={`${WIKI}/wrap/${page.event_id}`}>다시 정리</LinkButton>}
          {page.can_edit && (
            <LinkButton icon="pencil" href={`${WIKI}/${page.id}/edit`}>
              페이지 수정
            </LinkButton>
          )}
        </Bar>
      )}
    </>
  );
}

interface EvidenceProps {
  sources: number[];
  numberOf: (source: number) => number;
  /** 원본이 나오면 막대가 높아진다. 고른 문장이 가려지지 않게 옮긴다. */
  onShown: () => void;
  onClose: () => void;
}

/** 고른 문장의 원본. 여러 개이면 아래로 이어진다. */
function Evidence({ sources, numberOf, onShown, onClose }: EvidenceProps) {
  const [found, setFound] = useState<Original[] | string | null>(null);
  useEffect(() => {
    Promise.all(sources.map((id) => get<Original>(`/wiki/sources/${id}`))).then(setFound, (error: unknown) => setFound(messageOf(error)));
  }, [sources]);
  useEffect(() => {
    if (found) onShown();
  }, [found]);
  return (
    <Dock>
      <div aria-live="polite" className="max-h-52 min-w-60 flex-1 space-y-3 overflow-y-auto py-1">
        {found === null ? (
          <p>원본을 불러오는 중</p>
        ) : typeof found === "string" ? (
          <p className="font-semibold text-danger">{found}</p>
        ) : (
          found.map((source) => <Quote key={source.id} source={{ ...source, name: `[${numberOf(source.id)}] ${source.title}` }} />)
        )}
      </div>
      <Button tone="plain" icon="x" className="phone:w-full" onClick={onClose}>
        근거 접기
      </Button>
    </Dock>
  );
}

interface Revision {
  revision: number;
  title: string;
  change: string;
  saved_at: string;
  teacher: string;
  body: string;
}

/** 저장할 때마다 남는 이전 판. 되돌려도 지금 판은 기록에 남는다. */
function Log({ page, reload }: { page: WikiPage; reload: () => Promise<void> }) {
  const [load, read] = useLoad<Revision[]>(`/wiki/pages/${page.id}/revisions`);
  const [open, setOpen] = useState<number | null>(null);
  const { busy, run } = useAction();
  const toast = useToast();
  const restore = (revision: number, text: string, undo?: () => void) =>
    run(async () => {
      await post(`/wiki/pages/${page.id}/restore`, { revision });
      setOpen(null);
      await Promise.all([reload(), read()]);
      toast({ text, undo });
    });
  return (
    <Loaded load={load} retry={read}>
      {(revisions) => (
        <ol className="max-w-208 divide-y divide-line border-y border-line">
          {revisions.map((each) => {
            const now = each.revision === page.revision;
            return (
              <li key={each.revision} className="py-3">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <p className="min-w-48 flex-1 leading-snug">
                    <b className="font-semibold">{each.change}</b>
                    {now && <span className="ml-2 inline-block rounded-full bg-leaf-deep px-2.5 text-base leading-7 font-semibold whitespace-nowrap">지금 내용</span>}
                    <span className="block text-soft">
                      {each.revision}번째 저장, {momentOf(each.saved_at)}, {each.teacher} 선생님
                    </span>
                  </p>
                  <Button tone="text" aria-expanded={open === each.revision} onClick={() => setOpen(open === each.revision ? null : each.revision)}>
                    {open === each.revision ? "내용 접기" : "내용 보기"}
                  </Button>
                  {!now && page.can_edit && (
                    <Button
                      tone="plain"
                      icon="undo-2"
                      disabled={busy}
                      onClick={() =>
                        restore(each.revision, `${momentOf(each.saved_at)}의 내용으로 되돌렸습니다.`, () => void restore(page.revision, "되돌리기를 취소했습니다."))
                      }
                    >
                      이 내용으로 복구
                    </Button>
                  )}
                </div>
                {open === each.revision && <Written revision={each} />}
              </li>
            );
          })}
        </ol>
      )}
    </Loaded>
  );
}

/** 저장된 본문은 마크다운이다. 제목과 문장만 골라 읽기 쉽게 보여 준다. */
function Written({ revision: { title, body } }: { revision: Revision }) {
  const lines = withDays(body)
    .split("\n")
    .slice(1)
    .filter((line) => line && !line.startsWith("[^") && !/^\| (항목|---)/.test(line))
    .map((line) => line.replace(/\s*\[\^\d+\]/g, "").replace(/\[(.+?)\]\(#.*?\)/g, "$1").replace("## 이어지는 페이지", "## 관련 페이지"));
  return (
    <div className="mt-2 rounded-2xl bg-paper p-5 leading-snug">
      <p className="text-lg font-bold">{title}</p>
      {lines.map((line, index) =>
        line.startsWith("## ") ? (
          <p key={index} className="mt-3 font-semibold">
            {line.slice(3)}
          </p>
        ) : (
          <p key={index} className="mt-1">
            {line.startsWith("|") ? line.split("|").slice(1, -1).map((cell) => cell.trim()).join(": ") : line.replace(/^- /, "")}
          </p>
        ),
      )}
    </div>
  );
}
