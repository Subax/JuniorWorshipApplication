import { useState } from "react";
import { type Me, post } from "../../api";
import { IconButton } from "../../Stage";
import { Icon } from "../../icons";
import { useWidth } from "../../screen";
import { Bar, Button, LinkButton, Loaded, Pill, Problem, plainDate, todayInKorea, useAttempt, useLoad } from "../../ui";
import { useKept } from "../discussion/talk";
import { type Contents, KINDS, type Kind, type PageLink, WIKI, dayOf, withoutYear } from "./wiki";

const RECENT = 6;
const EXAMPLES = ["작년 캠프에서 반응이 좋았던 것은?", "간식은 어디에서 준비했나요?", "비가 오면 무엇을 하나요?"];

interface Happening {
  id: number;
  name: string;
  held_on: string;
  ends_on: string | null;
}
/** 한 해의 줄기에 달리는 잎 하나. */
interface Leaf {
  key: string;
  name: string;
  day: string;
  href: string;
  /** 위키에 정리했는지. */
  done: boolean;
}

/** 묻고, 한 해의 행사를 훑고, 종류별로 찾는다. */
export function Home({ me }: { me: Me }) {
  const [load, reload] = useLoad<Contents>("/wiki");
  const [events] = useLoad<{ events: Happening[] }>("/events");
  return (
    <Loaded load={load} retry={reload}>
      {(wiki) => {
        const pages = wiki.contents.flatMap((group) => group.pages);
        const wrapped = pages.filter((page) => page.kind === "event" && page.starts_on);
        const today = todayInKorea();
        const waiting = !wiki.can_edit || events.state !== "ready" ? [] : events.data.events
          .filter(({ held_on, ends_on }) => (ends_on ?? held_on) < today)
          // 목차에는 행사 번호가 없으므로 시작한 날과 제목으로 이미 정리한 행사를 찾는다.
          .filter(({ held_on, name }) => !wrapped.some((page) => page.starts_on === held_on || page.title === `${held_on.slice(0, 4)} ${name}`))
          .map(({ id, name, held_on }): Leaf => {
            const draft = wiki.drafts.find((each) => each.event_id === id);
            return { key: `event-${id}`, name, day: held_on, href: draft ? `${WIKI}/drafts/${draft.id}` : `${WIKI}/wrap/${id}`, done: false };
          })
          .sort((a, b) => (a.day < b.day ? 1 : -1));
        const leaves = [
          ...wrapped.map((page): Leaf => ({ key: `page-${page.id}`, name: withoutYear(page.title), day: page.starts_on!, href: `${WIKI}/${page.id}`, done: true })),
          ...waiting,
        ];
        return (
          <>
            <div className="mx-auto w-full max-w-208 pb-4">
              <Ask me={me} />
              {leaves.length > 0 && <Year leaves={leaves} />}
              <Index wiki={wiki} />
            </div>
            {wiki.can_edit && <Next wiki={wiki} waiting={waiting} />}
          </>
        );
      }}
    </Loaded>
  );
}

/** 정리하는 선생님이 이어서 할 일. 확인하던 초안이 먼저다. */
function Next({ wiki, waiting }: { wiki: Contents; waiting: Leaf[] }) {
  const draft = wiki.drafts[0];
  const event = waiting[0];
  if (draft)
    return (
      <Centered>
        <Bar title={wiki.drafts.length > 1 ? `저장하지 않은 초안 ${wiki.drafts.length}건` : "저장하지 않은 초안이 있습니다"} note={draft.title}>
          <LinkButton href={`${WIKI}/drafts/${draft.id}`}>초안 확인</LinkButton>
        </Bar>
      </Centered>
    );
  if (event)
    return (
      <Centered>
        <Bar title={`정리할 행사 ${waiting.length}건`} note={`${event.name}, ${plainDate(event.day)}`}>
          <LinkButton href={event.href}>행사 정리</LinkButton>
        </Bar>
      </Centered>
    );
  return null;
}
/** 아래 줄을 가운데 본문과 같은 너비로 맞춘다. */
const Centered = ({ children }: { children: React.ReactNode }) => <div className="sticky bottom-0 z-10 mx-auto mt-auto w-full max-w-208">{children}</div>;

interface Answer {
  question: string;
  /** null은 AI를 쓸 수 없어서 페이지만 찾은 것. */
  answer: string | null;
  sentences: { text: string; pages: number[] }[];
  pages: PageLink[];
  note: string | null;
}

function Ask({ me }: { me: Me }) {
  const [text, setText] = useState("");
  // 근거 페이지를 보고 돌아와도 답이 남아 있다.
  const [found, setFound] = useKept<Answer | null>(`wiki/${me.id}/answer`, null);
  const { busy, problem, attempt } = useAttempt();
  const ask = (question: string) =>
    attempt(async () => {
      setFound(null);
      setText(question);
      setFound({ question, ...(await post<Omit<Answer, "question">>("/wiki/ask", { question })) });
      setText("");
    });
  return (
    <section aria-label="질문">
      <form
        className="flex items-center gap-2 rounded-[1.375rem] py-2 pr-2 pl-5 shadow-[0_0_0_1px_var(--color-rim),var(--shadow-lift)] focus-within:shadow-[0_0_0_2px_var(--color-button),var(--shadow-lift)]"
        onSubmit={(event) => {
          event.preventDefault();
          void ask(text.trim());
        }}
      >
        <input
          type="text"
          aria-label="위키에 물어볼 내용"
          placeholder="지난 행사 질문"
          required
          minLength={2}
          maxLength={300}
          readOnly={busy}
          className="min-h-11 min-w-0 flex-1 bg-transparent outline-none placeholder:text-soft placeholder:opacity-100"
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <Button type="submit" icon="search" disabled={busy}>
          질문
        </Button>
      </form>
      <Problem>{problem}</Problem>
      {busy ? (
        <p role="status" className="mt-3 rounded-3xl bg-paper p-5">
          위키에서 찾고 있습니다. 조금 걸릴 수 있습니다.
        </p>
      ) : found ? (
        <Found found={found} onClose={() => setFound(null)} />
      ) : (
        <div className="mt-3 flex flex-wrap gap-2">
          {EXAMPLES.map((example) => (
            <Pill key={example} pressed={false} onClick={() => ask(example)}>
              {example}
            </Pill>
          ))}
        </div>
      )}
    </section>
  );
}

function Found({ found: { question, answer, sentences, pages, note }, onClose }: { found: Answer; onClose: () => void }) {
  const numberOf = (id: number) => pages.findIndex((page) => page.id === id) + 1;
  return (
    <div aria-live="polite" className="rise mt-3 rounded-3xl bg-paper p-5">
      <p className="text-soft">{question}</p>
      {note ? (
        <>
          <p className="mt-1 text-lg leading-snug font-semibold">같은 낱말이 있는 페이지만 찾았습니다</p>
          <p className="text-soft">{note}</p>
        </>
      ) : sentences.length > 0 ? (
        <div className="mt-1 space-y-1">
          {sentences.map((sentence, index) => (
            <p key={index} className="text-lg leading-relaxed">
              {sentence.text} <span className="font-semibold whitespace-nowrap text-button">{sentence.pages.map((id) => `[${numberOf(id)}]`).join("")}</span>
            </p>
          ))}
        </div>
      ) : (
        <>
          <p className="mt-1 text-lg leading-snug font-semibold">위키에서 {answer}</p>
          <p className="text-soft">다른 낱말로 물어보거나 아래 목록에서 찾아 주세요.</p>
        </>
      )}
      {pages.length > 0 && (
        <ol className="mt-3 flex flex-wrap gap-2">
          {pages.map((page, index) => (
            <li key={page.id}>
              <LinkButton href={`${WIKI}/${page.id}`} className="font-medium whitespace-normal">
                {!note && <b className="text-button">{index + 1}</b>}
                <Icon name={KINDS[page.kind].icon} className="size-4.5 text-button" />
                {page.title}
              </LinkButton>
            </li>
          ))}
        </ol>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <p className="mr-auto flex items-center gap-1.5 text-soft">
          {sentences.length > 0 && (
            <>
              <Icon name="sparkles" className="size-4.5" />
              AI 답변, 근거 페이지 {pages.length}개
            </>
          )}
        </p>
        <Button tone="plain" icon="x" onClick={onClose}>
          답변 숨김
        </Button>
      </div>
    </div>
  );
}

const MONTHS = Array.from({ length: 12 }, (_, month) => month + 1);
const monthOf = ({ day }: Leaf) => Number(day.slice(5, 7));

/** 한 해의 행사. 넓은 화면에서는 달이 적힌 줄기의 잎으로, 휴대폰에서는 목록으로 보인다. */
function Year({ leaves }: { leaves: Leaf[] }) {
  const { phone } = useWidth();
  const years = [...new Set(leaves.map((leaf) => leaf.day.slice(0, 4)))].sort();
  const [year, setYear] = useState(() => years.at(-1)!);
  const now = years.includes(year) ? year : years.at(-1)!;
  const at = years.indexOf(now);
  const here = leaves.filter((leaf) => leaf.day.startsWith(now)).sort((a, b) => (a.day > b.day ? 1 : -1));
  return (
    <section className="mt-8">
      <div className="mb-3 flex min-h-11 items-center">
        <h2 className="mr-auto text-xl font-bold tracking-tight">{now}년의 기록</h2>
        {years.length > 1 && (
          <>
            <IconButton icon="chevron-left" label="이전 해" disabled={at === 0} onClick={() => setYear(years[at - 1]!)} />
            <IconButton icon="chevron-right" label="다음 해" disabled={at === years.length - 1} onClick={() => setYear(years[at + 1]!)} />
          </>
        )}
      </div>
      {phone ? (
        <ul className="divide-y divide-line border-y border-line">
          {here.map((leaf) => (
            <li key={leaf.key}>
              <a href={leaf.href} className="press flex min-h-13 items-center gap-3 px-1 py-2 leading-snug">
                <span className="w-12 shrink-0 text-soft">{monthOf(leaf)}월</span>
                <LeafMark done={leaf.done} className="size-6" />
                <b className="min-w-0 flex-1 font-semibold">{leaf.name}</b>
                {!leaf.done && <Before />}
              </a>
            </li>
          ))}
        </ul>
      ) : (
        <Stem leaves={here} />
      )}
    </section>
  );
}

const Before = () => <span className="inline-block shrink-0 rounded-full bg-sun px-2.5 text-base leading-7 font-semibold whitespace-nowrap text-sun-ink">정리 전</span>;

const LeafMark = ({ done, className }: { done: boolean; className: string }) => (
  <svg viewBox="0 0 40 40" aria-hidden className={`shrink-0 stroke-2 ${done ? "fill-main stroke-button" : "fill-none stroke-edge [stroke-dasharray:4_3]"} ${className}`}>
    <path d="M7 33C6 17 15 7 34 6c1 18-9 28-27 27Z" className={done ? "stroke-none" : ""} />
    {done && <path d="M8 33C13 24 19 18 26 13" className="fill-none" />}
  </svg>
);

/** 이름이 서로 겹치지 않도록 가까운 달의 행사는 다른 줄에 놓는다. 첫 줄은 줄기 위, 나머지는 아래다. */
function rowsOf(leaves: Leaf[]): Leaf[][] {
  const rows: Leaf[][] = [[]];
  for (const leaf of leaves) {
    const row = rows.find((each) => each.length === 0 || monthOf(leaf) - monthOf(each.at(-1)!) >= 2);
    if (row) row.push(leaf);
    else rows.push([leaf]);
  }
  return rows;
}

function Stem({ leaves }: { leaves: Leaf[] }) {
  const [above, ...below] = rowsOf(leaves);
  const row = (list: Leaf[], under: boolean) => (
    <ul className="grid grid-cols-12">
      {list.map((leaf) => (
        <li key={leaf.key} className="row-start-1 flex justify-center" style={{ gridColumn: monthOf(leaf) }}>
          <a
            href={leaf.href}
            className={`press flex min-h-16 w-28 shrink-0 items-center rounded-2xl px-1 text-center leading-tight font-semibold hover:bg-paper ${under ? "flex-col pt-1 pb-2" : "flex-col-reverse self-end pt-2"} ${monthOf(leaf) === 1 ? "ml-12" : monthOf(leaf) === 12 ? "mr-12" : ""}`}
          >
            <LeafMark done={leaf.done} className="size-10" />
            <span>
              {leaf.name}
              {!leaf.done && (
                <span className="mt-1 block">
                  <Before />
                </span>
              )}
            </span>
          </a>
        </li>
      ))}
    </ul>
  );
  return (
    <div>
      {row(above!, false)}
      <div className="h-1.5 rounded-full bg-linear-to-r from-leaf-deep to-main" />
      <ol aria-hidden className="grid grid-cols-12 pt-1 text-center text-base text-soft">
        {MONTHS.map((month) => (
          <li key={month}>{month}월</li>
        ))}
      </ol>
      {below.map((list, index) => (
        <div key={index}>{row(list, true)}</div>
      ))}
    </div>
  );
}

function Index({ wiki: { contents, can_edit } }: { wiki: Contents }) {
  const [kind, setKind] = useState<Kind | null>(null);
  const newest = contents.flatMap((group) => group.pages).sort((a, b) => (a.saved_at < b.saved_at ? 1 : -1));
  const pages = kind ? newest.filter((page) => page.kind === kind) : newest.slice(0, RECENT);
  return (
    <section className="mt-8">
      <div role="group" aria-label="목차" className="flex flex-wrap gap-2">
        <Pill pressed={kind === null} onClick={() => setKind(null)}>
          최근 변경
        </Pill>
        {contents.map((group) => (
          <Pill key={group.kind} pressed={kind === group.kind} onClick={() => setKind(group.kind)}>
            <Icon name={KINDS[group.kind].icon} className="size-4.5 text-button" />
            {group.name} <span className="text-soft tabular-nums">{group.pages.length}</span>
          </Pill>
        ))}
      </div>
      {pages.length === 0 ? (
        <p className="mt-3 border-y border-line py-5 text-soft">
          {kind ? "아직 이 종류의 페이지가 없습니다." : "아직 페이지가 없습니다. 끝난 행사를 정리하면 첫 페이지가 생깁니다."}
        </p>
      ) : (
        <ul className="mt-2">
          {pages.map((page) => (
            <li key={page.id}>
              <a href={`${WIKI}/${page.id}`} className="press flex min-h-16 items-center gap-4 rounded-2xl px-2 py-2 leading-snug hover:bg-paper">
                <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-leaf">
                  <Icon name={KINDS[page.kind].icon} className="size-5.5 text-button" />
                </span>
                <span className="min-w-0 flex-1">
                  <b className="block font-semibold">{page.title}</b>
                  <span className="text-soft">
                    {KINDS[page.kind].name}, {dayOf(page.saved_at)} 저장
                  </span>
                </span>
                <Icon name="chevron-right" className="size-5.5 text-edge" />
              </a>
            </li>
          ))}
        </ul>
      )}
      {can_edit && (
        <div className="mt-3 flex flex-wrap gap-2">
          <LinkButton icon="plus" href={`${WIKI}/new`}>
            새 페이지
          </LinkButton>
          <LinkButton icon="clipboard-check" href={`${WIKI}/check`}>
            위키 점검
          </LinkButton>
        </div>
      )}
    </section>
  );
}
