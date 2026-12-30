import { useState } from "react";
import { type Me, call, post } from "../../api";
import { Stage } from "../../Stage";
import { Icon } from "../../icons";
import { Bar, Button, Choices, Field, Loaded, Picker, Section, messageOf, useAttempt, useLoad, useToast } from "../../ui";
import { useKept } from "../discussion/talk";
import { TextBox, Trouble, Warning } from "../discussion/writing";
import { AddSentence, MOST } from "./AddSentence";
import { type Contents, KINDS, type Kind, type PageLink, type SavedPage, type Sentence, type Source, WIKI, type WikiPage } from "./data";

/** 아직 저장하지 않은 글. 뺀 문장은 저장할 때까지 남아 있어 다시 넣을 수 있다. */
interface Writing {
  title: string;
  sentences: (Sentence & { out?: boolean })[];
  links: PageLink[];
  /** 앱 기록의 날짜, 인원, 비용을 다시 채운다. */
  refresh: boolean;
}

const bodyOf = ({ title, sentences, links, refresh }: Writing) => ({
  title: title.trim(),
  sentences: sentences.filter((each) => !each.out).map(({ section, text, sources }) => ({ section, text: text.trim(), sources })),
  links: links.map((link) => link.id),
  refresh_facts: refresh,
});

/** 페이지를 직접 고친다. 고치기 전의 내용은 변경 기록에 남는다. */
export function EditScreen({ id, me, onUndone }: { id: string; me: Me; onUndone: () => void }) {
  const [load, reload] = useLoad<WikiPage>(`/wiki/pages/${id}`);
  const [warning, setWarning] = useState<string | null>(null);
  const toast = useToast();
  const here = `${WIKI}/${id}`;
  return (
    <Stage title="페이지 수정" back={WIKI} scrollKey={id}>
      <Warning text={warning} onClose={() => setWarning(null)} />
      <Loaded load={load} retry={reload}>
        {(page) => (
          <Form
            key={page.revision}
            keep={`wiki/${me.id}/page-${id}-${page.revision}`}
            first={{ title: page.title, sentences: page.sentences, links: page.links, refresh: false }}
            page={page}
            back={here}
            onSave={async (writing) => {
              const saved = await call<SavedPage>("PUT", `/wiki/pages/${id}`, { ...bodyOf(writing), revision: page.revision });
              toast({
                text: "페이지를 저장했습니다.",
                undo: () => void post(`/wiki/pages/${id}/restore`, { revision: page.revision }).then(onUndone, (error: unknown) => toast({ text: messageOf(error) })),
              });
              setWarning(saved.warning);
              // 이름일 수 있는 낱말이 있으면 바로 고칠 수 있도록 이 화면에 남는다.
              if (saved.warning) await reload();
              else location.hash = here;
            }}
          />
        )}
      </Loaded>
    </Stage>
  );
}

const NEW_KINDS: Kind[] = ["idea", "place", "supply", "lesson"];
const NEW_SECTIONS: Record<Exclude<Kind, "event">, string[]> = {
  idea: ["내용", "해 본 결과", "다음에 바꿀 점"],
  place: ["정보", "이용 기록"],
  supply: ["목록", "참고"],
  lesson: ["내용"],
};
const BLANK: Writing = { title: "", sentences: [], links: [], refresh: false };

/** 행사와 상관없이 직접 만드는 페이지. 행사 페이지는 행사 정리에서 만든다. */
export function NewPageScreen({ me }: { me: Me }) {
  const [kind, setKind] = useState<Exclude<Kind, "event">>("idea");
  const toast = useToast();
  return (
    <Stage title="새 페이지" back={WIKI} scrollKey="new">
      <Form
        key={kind}
        keep={`wiki/${me.id}/new-${kind}`}
        first={BLANK}
        page={{ sections: NEW_SECTIONS[kind], sources: [], event_id: null }}
        back={WIKI}
        onSave={async (writing) => {
          const saved = await post<SavedPage>("/wiki/pages", { ...bodyOf(writing), kind });
          toast({
            text: saved.warning ? `페이지를 만들었습니다. ${saved.warning.split(":")[0]}` : "페이지를 만들었습니다.",
            undo: () =>
              void post(`/wiki/pages/${saved.id}/restore`, { revision: 0 }).then(
                () => {
                  location.hash = WIKI;
                  toast({ text: "만든 페이지를 지웠습니다." });
                },
                (error: unknown) => toast({ text: messageOf(error) }),
              ),
          });
          location.hash = `${WIKI}/${saved.id}`;
        }}
      >
        <Choices
          label="종류"
          options={NEW_KINDS.map((value) => ({ value, label: KINDS[value].name }))}
          value={kind}
          onChange={(next) => setKind(next as Exclude<Kind, "event">)}
        />
      </Form>
    </Stage>
  );
}

function Form({
  keep,
  first,
  page,
  back,
  onSave,
  children,
}: {
  /** 다른 화면에 다녀와도 적던 글이 남는 자리. */
  keep: string;
  first: Writing;
  page: { id?: number; sections: string[]; sources: Source[]; event_id: number | null };
  back: string;
  onSave: (writing: Writing) => Promise<void>;
  children?: React.ReactNode;
}) {
  const [writing, setWriting] = useKept(keep, first);
  const [adding, setAdding] = useState(false);
  const { busy, problem, attempt } = useAttempt();
  const { title, sentences, links, refresh } = writing;
  const change = (at: number, next: Partial<Writing["sentences"][number]>) =>
    setWriting({ ...writing, sentences: sentences.map((each, index) => (index === at ? { ...each, ...next } : each)) });
  const blank = sentences.some((each) => !each.out && !each.text.trim());
  const changed = JSON.stringify(writing) !== JSON.stringify(first);
  return (
    <div className="mx-auto flex w-full max-w-208 flex-1 flex-col">
      <div className="space-y-5 pb-4">
        {children}
        <Field label="제목" required maxLength={80} value={title} onChange={(event) => setWriting({ ...writing, title: event.target.value })} />
        {page.sections.map((section) => {
          const here = sentences.map((each, at) => ({ ...each, at })).filter((each) => each.section === section);
          return (
            here.length > 0 && (
              <Section key={section} title={section}>
                <ul className="space-y-2">
                  {here.map(({ at, text, out }) => (
                    <li key={at} className="flex items-center gap-2">
                      {out ? (
                        <s className="min-w-0 flex-1 px-3.5 py-2 text-soft">{text}</s>
                      ) : (
                        <TextBox aria-label={`${section} 문장`} maxLength={MOST} className="field min-w-0 flex-1" value={text} onChange={(event) => change(at, { text: event.target.value })} />
                      )}
                      <Button tone="text" aria-label={`${text} ${out ? "복원" : "제외"}`} onClick={() => change(at, { out: !out })}>
                        {out ? "복원" : "제외"}
                      </Button>
                    </li>
                  ))}
                </ul>
              </Section>
            )
          );
        })}
        <Button tone="plain" icon="plus" onClick={() => setAdding(true)}>
          문장 추가
        </Button>
        <Links self={page.id} links={links} onChange={(next) => setWriting({ ...writing, links: next })} />
        {page.event_id !== null && (
          <label className="flex min-h-13 items-center gap-3 rounded-2xl bg-paper px-4 py-2 leading-snug">
            <input type="checkbox" className="size-6 shrink-0 accent-button" checked={refresh} onChange={(event) => setWriting({ ...writing, refresh: event.target.checked })} />
            <span>
              요약 상자를 지금의 앱 기록으로 다시 채우기
              <span className="block text-soft">날짜, 장소, 인원, 끼니, 비용이 바뀌었을 때 선택합니다.</span>
            </span>
          </label>
        )}
      </div>
      <Bar title={changed ? "아직 저장하지 않았습니다" : "고칠 곳을 눌러 바로 수정합니다"} note={problem ? <Trouble>{problem}</Trouble> : "누가 언제 바꿨는지 변경 기록에 남습니다."}>
        <Button
          tone="plain"
          disabled={busy}
          onClick={() => {
            setWriting(first);
            location.hash = back;
          }}
        >
          취소
        </Button>
        <Button
          icon="check"
          disabled={busy || !title.trim() || blank}
          onClick={() =>
            attempt(async () => {
              await onSave(writing);
              setWriting(first);
            })
          }
        >
          저장
        </Button>
      </Bar>
      {adding && (
        <AddSentence
          sections={page.sections}
          sources={page.sources}
          eventId={page.event_id}
          onAdd={(sentence) => setWriting({ ...writing, sentences: [...sentences, sentence] })}
          onClose={() => setAdding(false)}
        />
      )}
    </div>
  );
}

/** 이 페이지에서 바로 갈 수 있는 다른 페이지. */
function Links({ self, links, onChange }: { self?: number; links: PageLink[]; onChange: (links: PageLink[]) => void }) {
  const [load] = useLoad<Contents>("/wiki");
  const others = load.state === "ready" ? load.data.contents.flatMap((group) => group.pages).filter((page) => page.id !== self && !links.some((link) => link.id === page.id)) : [];
  return (
    <Section title="이어진 페이지">
      {links.length > 0 && (
        <ul className="mb-3 flex flex-wrap gap-2">
          {links.map((link) => (
            <li key={link.id} className="inline-flex items-center rounded-xl pl-4 inset-ring inset-ring-rim">
              <Icon name={KINDS[link.kind].icon} className="mr-2 size-4.5 text-button" />
              {link.title}
              <Button tone="text" aria-label={`${link.title} 연결 해제`} onClick={() => onChange(links.filter((each) => each !== link))}>
                해제
              </Button>
            </li>
          ))}
        </ul>
      )}
      {others.length > 0 && (
        <div className="max-w-96">
          <Picker
            label="연결할 페이지"
            shown={false}
            options={[{ value: 0, label: "연결할 페이지 선택" }, ...others.map((page) => ({ value: page.id, label: `${KINDS[page.kind].name}: ${page.title}` }))]}
            value={0}
            onChange={(id) => {
              const page = others.find((each) => each.id === id);
              if (page) onChange([...links, { id: page.id, kind: page.kind, title: page.title }]);
            }}
          />
        </div>
      )}
    </Section>
  );
}
