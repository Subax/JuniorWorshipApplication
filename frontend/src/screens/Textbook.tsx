import { type ReactNode, useEffect, useRef, useState } from "react";
import type { Church, Item, Page, Week } from "../api";
import { type Chime, chime } from "../chime";
import { KidsTitle, Meadow } from "../kids";
import { useStars } from "../stars";
import { Loaded, useLoad } from "../ui";
import { CompleteTablet } from "./CompleteTablet";
import { TeacherLink } from "./TeacherLock";

type Of<K extends Page["kind"]> = Extract<Page, { kind: K }>;

/** 한 쪽에서 누른 항목의 번호. 저장하지 않으며 교재를 닫으면 사라진다. */
type Marks = number[];

interface Play<K extends Page["kind"]> {
  page: Of<K>;
  marks: Marks;
  setMarks: (marks: Marks) => void;
  burst: (from: Element, count?: number) => void;
  play: (sound: Chime) => void;
}

const answerOf = (page: Of<"quiz">) => page.choices.findIndex((choice) => choice.correct);
const earned = (page: Page, marks: Marks) =>
  (page.kind === "quiz" && marks.includes(answerOf(page))) ||
  (page.kind === "mission" && marks.length === page.spots.length);
const toggled = (marks: Marks, n: number) => (marks.includes(n) ? marks.filter((m) => m !== n) : [...marks, n]);

const go = (href: string) => {
  location.hash = href;
};

interface Props {
  church: Church;
  /** 주차를 고르는 화면과 마지막 쪽에서 돌아갈 곳. */
  exit: string;
  /** 태블릿에서만 마지막 쪽에 완료 기록이 있다. 업무 화면에서는 '새 친구'로 돌아가 완료한다. */
  tablet?: { dedicated: boolean };
}

/** path는 주소 전체다. ["textbook", 주차, 쪽, "complete"]. 마지막 값은 완료 기록을 열었을 때만 있다. */
export function TextbookScreen({ path, ...rest }: Props & { path: string[] }) {
  const { church, exit } = rest;
  const [load, reload] = useLoad<Week[]>("/textbook");
  if (load.state !== "ready")
    return (
      <Meadow title={church.ministry} church={church} onBack={() => go(exit)}>
        {/* 연두 바탕에서 새싹과 막대가 묻히지 않게 흰 바탕에 놓는다. */}
        <div className="flex flex-1 [&_.sprouting]:rounded-[3rem] [&_.sprouting]:bg-white [&_.sprouting]:px-10 [&_.sprouting]:py-9 [&_.sprouting]:shadow-kids">
          <Loaded load={load} retry={reload}>
            {() => null}
          </Loaded>
        </div>
      </Meadow>
    );
  const number = Number(path[1]);
  const week = load.data[number - 1];
  if (!week) return <Shelf church={church} weeks={load.data} exit={exit} />;
  const at = Math.min(Math.max(Number(path[2]) || 1, 1), week.pages.length);
  return <Lesson key={number} week={week} number={number} at={at} completing={path[3] === "complete"} {...rest} />;
}

const WEEK_EMOJI = ["👋", "🎵", "⛪", "🎓"];

function Shelf({ church, weeks, exit }: { church: Church; weeks: Week[]; exit: string }) {
  return (
    <Meadow title={church.ministry} church={church} onBack={() => go(exit)}>
      <div className="mx-auto flex w-full max-w-240 flex-1 flex-col justify-center gap-6 px-5 pt-2 pb-10 sm:gap-9 sm:px-9">
        <KidsTitle>몇 주차를 함께 볼까요?</KidsTitle>
        <div className="grid gap-4 sm:gap-6 md:grid-cols-2">
          {weeks.map((week, index) => (
            <a
              key={week.title}
              href={`#/textbook/${index + 1}/1`}
              className="press flex min-h-32 items-center gap-6 rounded-[2.25rem] bg-white p-6 shadow-kids sm:min-h-44 sm:rounded-[3rem] sm:p-8"
            >
              <span aria-hidden className="text-6xl sm:text-7xl">
                {WEEK_EMOJI[index] ?? "🌱"}
              </span>
              <span>
                <span className="block text-soft">{index + 1}주차</span>
                <span className="block text-2xl leading-snug font-bold tracking-tight sm:text-3xl">{week.title}</span>
              </span>
            </a>
          ))}
        </div>
      </div>
    </Meadow>
  );
}

/** 위쪽 줄에 놓는 별, 도움말, 효과음. */
const TOOL = "press flex min-h-13 min-w-13 items-center justify-center rounded-full bg-white px-5 font-bold sm:min-h-16 sm:min-w-16";

function Lesson({ church, exit, tablet, week, number, at, completing }: Props & { week: Week; number: number; at: number; completing: boolean }) {
  const [all, setAll] = useState<Record<number, Marks>>({});
  const [sound, setSound] = useState(true);
  const [tipFor, setTipFor] = useState(0);
  const { sky, burst, shower } = useStars();
  const page = week.pages[at - 1]!;
  const marks = all[at] ?? [];
  const stars = week.pages.filter((each, index) => earned(each, all[index + 1] ?? [])).length;
  const starsToEarn = week.pages.filter((each) => each.kind === "quiz" || each.kind === "mission").length;
  const tipOpen = tipFor === at;
  const locked = page.kind === "quiz" && !earned(page, marks);

  const play = (name: Chime) => {
    if (sound) chime(name);
  };
  const latestPlay = useRef(play);
  latestPlay.current = play;
  useEffect(() => {
    if (page.kind !== "finish") return;
    shower();
    latestPlay.current("cheer");
  }, [page, shower]);

  const here = `#/textbook/${number}/${at}`;
  // 교재를 닫지 않아서, 돌아오면 모은 별이 그대로 있다.
  if (tablet && completing && page.kind === "finish") return <CompleteTablet taught={number} back={here} dedicated={tablet.dedicated} />;

  const shared = { marks, setMarks: (next: Marks) => setAll((now) => ({ ...now, [at]: next })), burst, play };
  return (
    <Meadow
      church={church}
      title={`${number}주차. ${week.title}`}
      onBack={() => go(at > 1 ? `#/textbook/${number}/${at - 1}` : "#/textbook")}
      tools={
        <>
          <p aria-label={`별 ${starsToEarn}개 중 ${stars}개`} className={TOOL}>
            ⭐ <span key={stars} className="pop-in ml-2 inline-block">{stars}</span>
            <span className="text-soft">&nbsp;/ {starsToEarn}</span>
          </p>
          {page.tip && (
            <button type="button" aria-expanded={tipOpen} className={TOOL} onClick={() => setTipFor(tipOpen ? 0 : at)}>
              💡 도움말
            </button>
          )}
          <button type="button" aria-pressed={sound} aria-label="효과음" className={TOOL} onClick={() => setSound(!sound)}>
            {sound ? "🔊" : "🔇"}
          </button>
        </>
      }
    >
      <section
        key={at}
        className="mx-4 mb-4 flex max-w-5xl flex-1 flex-col justify-center gap-6 rounded-[2.25rem] bg-white p-5 shadow-kids sm:rounded-[3rem] sm:p-8 lg:mx-auto lg:w-full"
      >
        {tipOpen && <p className="pop-in rounded-2xl bg-paper px-6 py-4 text-xl">{page.tip}</p>}
        {page.kind === "read" && <ReadPage page={page} {...shared} />}
        {page.kind === "talk" && <TalkPage page={page} {...shared} />}
        {page.kind === "flip" && <FlipPage page={page} {...shared} />}
        {page.kind === "quiz" && <QuizPage page={page} {...shared} />}
        {page.kind === "mission" && <MissionPage page={page} {...shared} />}
        {page.kind === "profile" && <ProfilePage page={page} {...shared} />}
        {page.kind === "video" && <VideoPage page={page} />}
        {page.kind === "finish" && (
          <div className="space-y-6 text-center">
            <Sprout mood="happy" className="mx-auto h-48" />
            <Title>{page.title}</Title>
            <p className="pop-in mx-auto max-w-3xl rounded-3xl bg-main p-8 text-2xl leading-snug font-bold sm:text-3xl">
              “{week.message}”
            </p>
            {stars > 0 && <p className="font-bold">⭐ 별을 {stars}개 모았어요!</p>}
            {tablet && <TeacherLink href={`${here}/complete`}>선생님용 완료 기록</TeacherLink>}
          </div>
        )}
      </section>

      <nav aria-label="쪽 이동" className="mx-auto grid w-full max-w-264 grid-cols-[1fr_1.2fr_1fr] items-center gap-3 px-4 pb-5 sm:gap-4">
        {at > 1 ? (
          <a href={`#/textbook/${number}/${at - 1}`} className={`${TURN} bg-white`}>
            👈 이전
          </a>
        ) : (
          <span />
        )}
        <div className="text-center font-bold">
          {locked ? "정답을 찾아봐요!" : `${at} / ${week.pages.length}`}
          <div aria-hidden className="mt-2 h-3 overflow-hidden rounded-full bg-white">
            <div className="h-full bg-button transition-all" style={{ width: `${(at / week.pages.length) * 100}%` }} />
          </div>
        </div>
        {locked ? (
          <span />
        ) : (
          <a
            href={at < week.pages.length ? `#/textbook/${number}/${at + 1}` : exit}
            className={`${TURN} bg-button text-white`}
          >
            {at < week.pages.length ? "다음 👉" : "마침 🎉"}
          </a>
        )}
      </nav>
      {sky}
    </Meadow>
  );
}

const TURN = "press flex min-h-18 items-center justify-center rounded-[2rem] text-xl font-bold whitespace-nowrap shadow-kids sm:min-h-22 sm:text-3xl";

const Title = ({ children }: { children: ReactNode }) => (
  <h1 className="text-center text-3xl leading-tight font-bold tracking-tight sm:text-4xl">{children}</h1>
);
const Hint = ({ children }: { children: ReactNode }) => <p className="-mt-3 text-center text-soft">{children}</p>;

const READERS = {
  teacher: { emoji: "🧑‍🏫", label: "선생님" },
  friend: { emoji: "🙂", label: "친구" },
  all: { emoji: "🙌", label: "다 같이" },
};

function ReadPage({ page, marks, setMarks, play }: Play<"read">) {
  return (
    <>
      <span aria-hidden className="text-center text-6xl leading-none">
        {page.emoji}
      </span>
      <Title>{page.title}</Title>
      <Hint>번갈아 읽어요. 읽을 줄을 누르면 색이 바뀌어요.</Hint>
      <ol className="space-y-3">
        {page.lines.map((line, n) => (
          <li key={line.text}>
            <button
              type="button"
              aria-pressed={marks.includes(n)}
              className="flex min-h-24 w-full items-center gap-5 rounded-3xl bg-paper px-5 py-3 text-left text-2xl leading-snug font-bold sm:text-3xl transition-colors aria-pressed:bg-main"
              onClick={() => {
                play("pop");
                setMarks([n]);
              }}
            >
              <span className="w-28 shrink-0 text-center text-xl">
                <span aria-hidden className="block text-4xl">
                  {READERS[line.who].emoji}
                </span>
                {READERS[line.who].label}
              </span>
              {line.text}
            </button>
          </li>
        ))}
      </ol>
    </>
  );
}

function TalkPage({ page, marks, setMarks, burst, play }: Play<"talk">) {
  return (
    <>
      <Title>{page.title}</Title>
      <Hint>정답은 없어요. 여러 개를 눌러도 좋아요!</Hint>
      <ul className="flex flex-wrap justify-center gap-4">
        {page.ideas.map((idea, n) => (
          <li key={idea.text} className="w-[calc(50%-0.5rem)] md:w-[calc(33.333%-0.7rem)]">
            <button
              type="button"
              aria-pressed={marks.includes(n)}
              className="h-full min-h-40 w-full rounded-3xl border-4 border-paper bg-paper p-4 font-bold transition-transform active:scale-95 aria-pressed:border-button aria-pressed:bg-main"
              onClick={(event) => {
                play("pop");
                if (!marks.includes(n)) burst(event.currentTarget, 8);
                setMarks(toggled(marks, n));
              }}
            >
              <span aria-hidden className="mb-2 block text-6xl">
                {idea.emoji}
              </span>
              {idea.text}
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}

function FlipPage({ page, marks, setMarks, burst, play }: Play<"flip">) {
  return (
    <>
      <Title>{page.title}</Title>
      <Hint>카드를 누르면 답이 보여요.</Hint>
      <ul className="flex flex-wrap justify-center gap-4">
        {page.cards.map((card, n) => {
          const open = marks.includes(n);
          return (
            <li key={card.text} className={`w-[calc(50%-0.5rem)] ${page.cards.length > 4 ? "md:w-[calc(33.333%-0.7rem)]" : ""}`}>
              <button
                key={String(open)}
                type="button"
                className={`flip-in flex min-h-48 w-full flex-col items-center justify-center rounded-3xl p-5 font-bold ${open ? "bg-main" : "border-4 border-dashed border-main bg-paper"}`}
                onClick={(event) => {
                  play("pop");
                  if (!open) burst(event.currentTarget, 8);
                  setMarks(toggled(marks, n));
                }}
              >
                {open ? (
                  <>
                    <span className="mb-2 text-xl">
                      {card.emoji} {card.text}
                    </span>
                    {card.back}
                  </>
                ) : (
                  <>
                    <span aria-hidden className="mb-2 text-6xl">
                      {card.emoji}
                    </span>
                    <span className="text-3xl">{card.text}</span>
                  </>
                )}
              </button>
            </li>
          );
        })}
      </ul>
    </>
  );
}

function QuizPage({ page, marks, setMarks, burst, play }: Play<"quiz">) {
  const last = marks.at(-1);
  const chosen = last === undefined ? undefined : page.choices[last];
  const solved = chosen?.correct ?? false;
  return (
    <>
      <Title>{page.question}</Title>
      <ul className="grid gap-4 md:grid-cols-2">
        {page.choices.map((choice, n) => {
          const tried = marks.includes(n);
          const look = !tried ? "border-main bg-white" : choice.correct ? "border-button bg-main" : "wiggle border-line bg-paper text-soft";
          return (
            <li key={choice.text}>
              <button
                type="button"
                disabled={tried || solved}
                className={`flex min-h-28 w-full items-center gap-4 rounded-3xl border-4 px-5 py-3 text-left text-2xl leading-snug font-bold sm:text-3xl ${look} ${solved && !tried ? "opacity-50" : ""}`}
                onClick={(event) => {
                  setMarks([...marks, n]);
                  play(choice.correct ? "right" : "wrong");
                  if (choice.correct) burst(event.currentTarget, 32);
                }}
              >
                <span aria-hidden className="grid size-14 shrink-0 place-items-center rounded-full bg-paper text-2xl text-ink">
                  {!tried ? n + 1 : choice.correct ? "⭕" : "❌"}
                </span>
                {choice.text}
              </button>
            </li>
          );
        })}
      </ul>
      <Says mood={solved ? "happy" : chosen ? "thinking" : "calm"} hop={solved}>
        {chosen ? (
          <>
            <b className="block text-3xl">{solved ? "딩동댕! 정답이에요 ⭐" : "아쉬워요! 다시 골라 볼까요?"}</b>
            {chosen.why}
          </>
        ) : (
          "함께 이야기하고 하나를 골라 봐요. 틀려도 괜찮아요!"
        )}
      </Says>
    </>
  );
}

function MissionPage({ page, marks, setMarks, burst, play }: Play<"mission">) {
  const complete = marks.length === page.spots.length;
  return (
    <>
      <Title>{page.title}</Title>
      <ul className="grid gap-4 md:grid-cols-2">
        {page.spots.map((spot, n) => {
          const found = marks.includes(n);
          return (
            <li key={spot.text}>
              <button
                type="button"
                aria-pressed={found}
                className="flex min-h-28 w-full items-center gap-4 rounded-3xl bg-paper px-5 py-3 text-left text-2xl leading-snug font-bold aria-pressed:bg-main"
                onClick={(event) => {
                  const next = toggled(marks, n);
                  const all = next.length === page.spots.length;
                  play(found ? "pop" : all ? "cheer" : "right");
                  if (!found) burst(event.currentTarget, all ? 36 : 14);
                  setMarks(next);
                }}
              >
                <span aria-hidden className="text-5xl">
                  {spot.emoji}
                </span>
                <span className="flex-1">{spot.text}</span>
                <span
                  aria-hidden
                  className="grid size-16 shrink-0 place-items-center rounded-full border-4 border-dashed border-main bg-white text-4xl"
                >
                  {found && <span className="pop-in">⭐</span>}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
      <Says mood={complete ? "happy" : "calm"} hop={complete}>
        {complete ? <b className="text-3xl">미션 성공! 정말 멋져요 🎉</b> : "해낸 일을 누르면 별 도장이 찍혀요."}
      </Says>
    </>
  );
}

function ProfilePage({ page, marks, setMarks, burst, play }: Play<"profile">) {
  const pick = page.picks[marks.length];
  if (pick)
    return (
      <>
        <Title>{page.title}</Title>
        <p className="text-center text-3xl font-bold">
          {marks.length + 1}. {pick.label}
        </p>
        <ul key={pick.label} className="pop-in flex flex-wrap justify-center gap-4">
          {pick.options.map((option, n) => (
            <li key={option.text} className="w-[calc(50%-0.5rem)] md:w-[calc(33.333%-0.7rem)]">
              <button
                type="button"
                className="min-h-40 w-full rounded-3xl bg-paper p-4 font-bold active:scale-95 active:bg-main"
                onClick={(event) => {
                  const done = marks.length + 1 === page.picks.length;
                  play(done ? "cheer" : "pop");
                  burst(event.currentTarget, done ? 36 : 10);
                  setMarks([...marks, n]);
                }}
              >
                <span aria-hidden className="mb-2 block text-6xl">
                  {option.emoji}
                </span>
                {option.text}
              </button>
            </li>
          ))}
        </ul>
      </>
    );
  const picked: { label: string; item: Item }[] = page.picks.map(({ label, options }, n) => ({
    label,
    item: options[marks[n]!]!,
  }));
  return (
    <>
      <Title>나는 이런 친구예요!</Title>
      <ul className="pop-in mx-auto grid w-full max-w-3xl grid-cols-2 gap-4 rounded-[2.5rem] bg-main p-5">
        {picked.map(({ label, item }) => (
          <li key={label} className="rounded-3xl bg-white p-3 text-center">
            <span className="text-xl text-soft">{label}</span>
            <span aria-hidden className="block text-5xl leading-tight">
              {item.emoji}
            </span>
            <b>{item.text}</b>
          </li>
        ))}
      </ul>
      <button
        type="button"
        className="mx-auto min-h-16 rounded-2xl border-2 border-line px-8 font-bold"
        onClick={() => setMarks([])}
      >
        🔄 다시 선택
      </button>
    </>
  );
}

function VideoPage({ page }: { page: Of<"video"> }) {
  return (
    <>
      <Title>{page.title}</Title>
      <video
        controls
        playsInline
        preload="auto"
        poster={`/videos/${page.file.replace(".mp4", ".jpg")}`}
        src={`/videos/${page.file}`}
        aria-label={page.title}
        className="mx-auto aspect-video w-[min(100%,95dvh)] rounded-3xl bg-ink"
      />
    </>
  );
}

function Says({ mood, hop, children }: { mood: Mood; hop: boolean; children: ReactNode }) {
  return (
    <div className="flex items-center gap-5">
      <div key={String(hop)} className={hop ? "hop" : ""}>
        <Sprout mood={mood} className="h-28" />
      </div>
      <p role="status" className="flex min-h-28 flex-1 flex-col justify-center rounded-3xl bg-paper px-6 py-4 leading-snug">
        {children}
      </p>
    </div>
  );
}

type Mood = "calm" | "thinking" | "happy";

/** 교재와 영상의 안내 친구, 새싹이. */
function Sprout({ mood, className }: { mood: Mood; className: string }) {
  return (
    <svg viewBox="0 0 120 140" aria-hidden className={`sway ${className}`}>
      <path d="M60 46 C60 34 60 28 60 22" stroke="var(--color-button)" strokeWidth="5" strokeLinecap="round" fill="none" />
      <path d="M60 26 C44 26 32 18 30 4 C48 2 60 10 60 26Z" fill="var(--color-main)" />
      <path d="M60 26 C76 26 88 18 90 4 C72 2 60 10 60 26Z" fill="var(--color-button)" />
      <ellipse cx="44" cy="132" rx="10" ry="6" fill="#d9a25f" />
      <ellipse cx="76" cy="132" rx="10" ry="6" fill="#d9a25f" />
      <path d="M60 42 C92 42 106 68 106 92 C106 118 86 132 60 132 C34 132 14 118 14 92 C14 68 28 42 60 42Z" fill="#ffe7b8" />
      <circle cx="32" cy="100" r="8" fill="#ffb3a1" />
      <circle cx="88" cy="100" r="8" fill="#ffb3a1" />
      {mood === "happy" ? (
        <g stroke="#3b2a1a" strokeWidth="5" strokeLinecap="round" fill="none">
          <path d="M36 88 Q43 78 50 88" />
          <path d="M70 88 Q77 78 84 88" />
        </g>
      ) : (
        <g fill="#3b2a1a">
          <circle cx={mood === "thinking" ? 47 : 43} cy={mood === "thinking" ? 82 : 86} r="6" />
          <circle cx={mood === "thinking" ? 81 : 77} cy={mood === "thinking" ? 82 : 86} r="6" />
        </g>
      )}
      {mood === "happy" && <path d="M48 100 Q60 118 72 100Z" fill="#c8553d" />}
      {mood === "calm" && <path d="M52 101 Q60 109 68 101" stroke="#3b2a1a" strokeWidth="4" strokeLinecap="round" fill="none" />}
      {mood === "thinking" && <circle cx="62" cy="104" r="4.5" fill="#3b2a1a" />}
    </svg>
  );
}
