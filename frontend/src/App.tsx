import { useEffect, useState } from "react";
import type { By, Church, Me, Question } from "./api";
import { ApiError, get } from "./api";
import { AlbumScreen } from "./screens/Album";
import { AttendanceScreen } from "./screens/Attendance";
import { AwardsScreen } from "./screens/Awards";
import { EventsScreen } from "./screens/Events";
import { FamilyScreen } from "./screens/Family";
import { GalleryScreen, GroupScreen, isBy } from "./screens/Gallery";
import { HomeScreen } from "./screens/Home";
import { LoginScreen } from "./screens/Login";
import { MoreScreen } from "./screens/More";
import { NewcomersScreen } from "./screens/Newcomers";
import { ReviewScreen } from "./screens/Review";
import { SettingsScreen } from "./screens/Settings";
import { StudentsScreen } from "./screens/Students";
import { TabletScreen } from "./screens/Tablet";
import { TalentsScreen } from "./screens/Talents";
import { TextbookScreen } from "./screens/Textbook";
import { TodayScreen } from "./screens/Today";
import { UploadScreen } from "./screens/Upload";
import { Button, Notice, ToastHost, messageOf } from "./ui";

type Session = { state: "checking" } | { state: "out" } | { state: "failed"; message: string } | { state: "in"; me: Me };

const TABS = [
  { path: "today", emoji: "🏠", label: "오늘" },
  { path: "photos", emoji: "📷", label: "사진" },
  { path: "attendance", emoji: "🙋", label: "출석" },
  { path: "talents", emoji: "🎁", label: "달란트" },
  { path: "more", emoji: "☰", label: "더보기" },
];

const PARENT_TAB: Record<string, string> = {
  upload: "photos",
  review: "photos",
  album: "photos",
  events: "more",
  students: "more",
  newcomers: "more",
  awards: "more",
  settings: "more",
};

/** 보호자 화면은 교사 로그인 상태를 묻지 않는다. */
const NEVER = new Promise<Me>(() => undefined);

function useHashPath(): string[] {
  const read = () => location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
  const [path, setPath] = useState(read);
  useEffect(() => {
    const update = () => {
      setPath(read());
      scrollTo(0, 0);
    };
    addEventListener("hashchange", update);
    return () => removeEventListener("hashchange", update);
  }, []);
  return path;
}

export function App() {
  const [church, setChurch] = useState<Church | null>(null);
  const path = useHashPath();
  const [session, setSession] = useState<Session>({ state: "checking" });

  const family = path[0] === "family";
  const check = () => {
    setSession({ state: "checking" });
    get<Church>("/church")
      .then((found) => {
        for (const [name, color] of Object.entries(found.theme)) {
          document.documentElement.style.setProperty(`--church-${name}`, color);
        }
        document.title = found.ministry;
        setChurch(found);
        return family ? NEVER : get<Me>("/me");
      })
      .then(
        (me) => setSession({ state: "in", me }),
        (error: unknown) =>
          setSession(
            error instanceof ApiError && error.status === 401
              ? { state: "out" }
              : { state: "failed", message: messageOf(error) },
          ),
      );
  };
  useEffect(check, [family]);

  const [route, token] = path;
  if (route === "family" && token && church) return <FamilyScreen church={church} token={token} />;

  const enter = () => {
    if (route === "login") location.hash = "#/";
    check();
  };
  const open = (path: string) => {
    location.hash = path;
    check();
  };

  if (session.state === "failed")
    return (
      <Notice emoji="😥" title={session.message}>
        <Button onClick={check}>다시 시도</Button>
      </Notice>
    );
  if (session.state === "checking" || !church) return <Notice emoji="⏳" title="불러오는 중" />;
  if (session.state === "out") return <LoginScreen church={church} kakaoResult={route === "login" ? token : undefined} onLogin={enter} />;
  if (route === "textbook")
    return (
      <TextbookScreen
        church={church}
        week={Number(path[1] ?? 0)}
        page={Number(path[2] ?? 1)}
        home={session.me.role === "tablet" ? "#/" : "#/newcomers"}
      />
    );
  if (session.me.role === "tablet") return <TabletScreen church={church} onTeacher={() => open("#/")} />;
  return (
    <ToastHost>
      {route === undefined ? (
        <HomeScreen church={church} me={session.me} onStudentScreen={open} />
      ) : (
        <Shell church={church} me={session.me} onLogout={() => open("#/")} />
      )}
    </ToastHost>
  );
}

function Shell({ church, me, onLogout }: { church: Church; me: Me; onLogout: () => void }) {
  const [tab = "today", by = "date", key] = useHashPath();
  const [questions, setQuestions] = useState(0);
  useEffect(() => {
    get<Question[]>("/review").then((found) => setQuestions(found.length), () => undefined);
  }, [tab]);

  const activeTab = PARENT_TAB[tab] ?? tab;
  const view: By = isBy(by) ? by : "date";
  return (
    <div className="mx-auto min-h-dvh max-w-5xl pb-28">
      <header className="overflow-hidden bg-main px-4 pt-4 sm:rounded-b-3xl sm:px-6">
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="font-semibold">{church.name}</p>
            <p className="text-2xl font-extrabold">{church.ministry}</p>
          </div>
          <a href="#/" className="press flex min-h-12 items-center rounded-xl bg-white px-4 font-semibold whitespace-nowrap">
            🔄 화면 바꾸기
          </a>
        </div>
        <p
          aria-hidden
          lang="en"
          className="mt-2 -mb-1 min-h-4 text-[clamp(1.25rem,6.9vw,4.4rem)] leading-none font-black whitespace-nowrap text-white/40"
        >
          {church.motto}
        </p>
      </header>
      <main className="px-4 pt-6">
        {tab === "today" && <TodayScreen me={me} />}
        {tab === "more" && <MoreScreen />}
        {tab === "newcomers" && <NewcomersScreen />}
        {tab === "awards" && <AwardsScreen church={church} me={me} />}
        {tab === "events" && <EventsScreen />}
        {tab === "album" && <AlbumScreen key={by} studentId={Number(by)} />}
        {tab === "photos" && key === undefined && <GalleryScreen by={view} questions={questions} />}
        {tab === "photos" && key !== undefined && <GroupScreen key={`${view}/${key}`} by={view} groupKey={key} />}
        {tab === "attendance" && <AttendanceScreen />}
        {tab === "talents" && <TalentsScreen church={church} />}
        {tab === "upload" && <UploadScreen />}
        {tab === "review" && <ReviewScreen onCount={setQuestions} />}
        {tab === "students" && <StudentsScreen church={church} me={me} />}
        {tab === "settings" && <SettingsScreen church={church} me={me} kakaoResult={by} onLogout={onLogout} />}
      </main>
      <nav className="fixed inset-x-0 bottom-0 z-30 border-t border-line bg-white pb-[env(safe-area-inset-bottom)]">
        <ul className="mx-auto flex max-w-5xl">
          {TABS.map(({ path, emoji, label }) => (
            <li key={path} className="flex-1">
              <a
                href={`#/${path}`}
                aria-current={activeTab === path ? "page" : undefined}
                className="flex min-h-16 flex-col items-center justify-center text-sm font-semibold text-soft aria-[current]:bg-paper aria-[current]:text-ink"
              >
                <span aria-hidden className="text-xl">
                  {emoji}
                </span>
                {label}
              </a>
            </li>
          ))}
        </ul>
      </nav>
    </div>
  );
}
