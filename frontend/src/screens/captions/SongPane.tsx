import { useEffect, useState } from "react";
import { get } from "../../api";
import { Icon } from "../../icons";
import { Button, Choices, Loaded, Section, momentOf, useAction, useAttempt, useLoad, useToast } from "../../ui";
import { Pictures } from "./Picture";
import { Checks, Clash, type Desk, NextBar, SaveBar, putSeen, savedText } from "./desk";
import { type Song, type StudioState, type Title, type Week, useUnsaved, weekPath } from "./week";

/** 저장하지 않은 가사. base는 고치기 시작할 때 저장되어 있던 가사. */
interface Draft {
  text: string;
  /** 한 장의 줄 수. null이면 빈 줄에서만 나눈다. */
  lines: number | null;
  base: string | null;
}
const MOST = 20_000;
const TYPING_MS = 400;
const LINES = [
  { value: 0, label: "빈 줄마다" },
  { value: 2, label: "2줄" },
  { value: 3, label: "3줄" },
  { value: 4, label: "4줄" },
];

/** 찬양 한 곡. 방송실 보관함의 곡과 연결하거나, 없으면 받은 가사로 자막을 만든다. */
export function SongPane({ desk, at }: { desk: Desk; at: number }) {
  const { week } = desk;
  const song = week.songs[at]!;
  const [draft, setDraft] = useUnsaved<Draft>(week.held_on, `song-${at + 1}`);
  const [writing, setWriting] = useState(draft !== null);
  const [changing, setChanging] = useState(false);
  const { busy, run } = useAction();
  const toast = useToast();

  const put = (body: { uuid?: string; by_hand?: boolean }, revision: number) => putSeen(desk, `/songs/${song.id}`, body, revision);
  /** 고치기 전의 곡으로 되돌린다. after는 고친 뒤의 한 주. */
  const restore = ({ how, linked, lyrics }: Song, after: Week) =>
    how === "lyrics"
      ? putSeen(desk, `/songs/${song.id}/lyrics`, { text: lyrics }, after.revision)
      : put({ uuid: linked?.uuid, by_hand: how === "by_hand" }, after.revision);
  const link = (body: { uuid?: string; by_hand?: boolean }, text: string) =>
    run(async () => {
      const after = await put(body, week.revision);
      setChanging(false);
      toast({ text, undo: () => void run(async () => void (await restore(song, after))) });
    });

  const editing = week.can_edit && (writing || draft !== null);
  const choosing = week.can_edit && !editing && (song.how === "missing" || changing);
  return (
    <>
      <div className="max-w-150 space-y-4">
        <div>
          <h2 className="text-xl font-bold tracking-tight">{song.title}</h2>
          {(song.marks.length > 0 || song.note) && <p className="text-soft">송리스트의 표기: {[...song.marks, song.note].filter(Boolean).join(", ")}</p>}
        </div>
        {!editing && <Checks desk={desk} />}
        {!editing && song.how !== "missing" && (
          <Linked song={song} font={week.font}>
            {week.can_edit && (
              <>
                {song.how === "lyrics" && (
                  <Button tone="plain" icon="pencil" onClick={() => setWriting(true)}>
                    가사 수정
                  </Button>
                )}
                <Button tone="plain" icon="refresh-cw" aria-expanded={changing} onClick={() => setChanging(!changing)}>
                  {changing ? "변경 취소" : "연결 변경"}
                </Button>
              </>
            )}
          </Linked>
        )}
        {choosing && <Finder song={song} studio={week.studio} busy={busy} onPick={(title) => link({ uuid: title.uuid }, `보관함의 '${title.title}' 곡과 연결했습니다.`)} />}
        {choosing && (
          <Section title="보관함에 없는 곡이면" icon="captions">
            <div className="flex flex-wrap gap-2">
              <Button tone="plain" icon="pencil" onClick={() => setWriting(true)}>
                가사 등록
              </Button>
              <Button tone="plain" icon="check" disabled={busy} onClick={() => link({ by_hand: true }, "방송실에서 확인한 곡으로 표시했습니다.")}>
                직접 확인
              </Button>
            </div>
            <p className="mt-2 text-soft">'직접 확인'은 방송실 맥에 이 곡의 자막이 있는 것을 눈으로 보았을 때 누릅니다.</p>
          </Section>
        )}
      </div>
      {editing ? (
        <Lyrics
          desk={desk}
          song={song}
          at={at}
          draft={draft}
          onDraft={setDraft}
          onClose={() => {
            setDraft(null);
            setWriting(false);
            setChanging(false);
          }}
          restore={(after) => restore(song, after)}
        />
      ) : (
        <>
          <div className="h-6 shrink-0" />
          <NextBar desk={desk} />
        </>
      )}
    </>
  );
}

const HOW = {
  library: (song: Song) => `보관함의 '${song.linked!.title}' 곡을 사용합니다`,
  by_hand: () => "방송실에 있는 것을 직접 확인한 곡입니다",
  lyrics: () => "등록한 가사로 자막을 만듭니다",
};

function Linked({ song, font, children }: { song: Song; font: string; children: React.ReactNode }) {
  if (song.how === "missing") return null;
  return (
    <div className="space-y-3">
      <p className="flex items-start gap-2 text-lg leading-snug font-semibold">
        <Icon name="circle-check" className="mt-0.5 size-5.5 text-button" />
        {HOW[song.how](song)}
      </p>
      {song.lyrics && <Pictures text={song.lyrics} font={font} />}
      <div className="flex flex-wrap gap-2">{children}</div>
    </div>
  );
}

/** 방송실 맥이 알려 준 보관함의 제목에서만 찾는다. 인터넷에서는 찾지 않는다. */
function Finder({ song, studio: { library_at, library_songs }, busy, onPick }: { song: Song; studio: StudioState; busy: boolean; onPick: (title: Title) => void }) {
  // 뒤에 붙은 괄호는 음이나 다른 제목일 때가 많아 빼고 찾는다.
  const [title] = useState(() => song.title.replace(/\s*\([^)]*\)$/, "") || song.title);
  const [text, setText] = useState(title);
  const [asked, setAsked] = useState(title);
  useEffect(() => {
    const timer = setTimeout(() => setAsked(text.trim()), TYPING_MS);
    return () => clearTimeout(timer);
  }, [text]);
  const [load, reload] = useLoad<Title[]>(`/captions/library?title=${encodeURIComponent(asked)}`);
  return (
    <Section title="방송실 보관함에서 찾기" icon="search">
      <input type="search" aria-label="곡 제목" placeholder="곡 제목의 일부" maxLength={100} className="field" value={text} onChange={(event) => setText(event.target.value)} />
      <p className="mt-1 text-soft">
        {library_at ? `${momentOf(library_at)}에 받은 곡 목록 ${library_songs.toLocaleString("ko-KR")}곡에서 찾습니다.` : "방송실 맥에서 받은 곡 목록이 아직 없습니다. 방송실 맥을 연결하면 여기에서 찾습니다."}
      </p>
      <Loaded load={load} retry={reload}>
        {(titles) =>
          titles.length === 0 ? (
            <p className="py-4 text-soft">비슷한 제목이 없습니다. 제목의 일부를 두 글자 이상 적어 다시 찾거나, 아래에서 가사를 등록해 주세요.</p>
          ) : (
            <ul className="mt-2 divide-y divide-line border-b border-line">
              {titles.map((title) => (
                <li key={title.uuid} className="flex min-h-16 items-center gap-3 py-2 leading-snug">
                  <span className="min-w-0 flex-1">
                    <b className="font-semibold">{title.title}</b>
                    <span className="block text-soft">
                      {title.library}
                      {title.exact && ", 제목이 같음"}
                    </span>
                  </span>
                  {title.uuid === song.linked?.uuid ? (
                    <span className="px-3 text-soft">지금 연결한 곡</span>
                  ) : (
                    <Button tone="plain" icon="link" disabled={busy} aria-label={`${title.title} 연결`} onClick={() => onPick(title)}>
                      연결
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          )
        }
      </Loaded>
    </Section>
  );
}

function Lyrics({
  desk,
  song,
  at,
  draft,
  onDraft,
  onClose,
  restore,
}: {
  desk: Desk;
  song: Song;
  at: number;
  draft: Draft | null;
  onDraft: (next: Draft | null) => void;
  onClose: () => void;
  restore: (after: Week) => Promise<Week>;
}) {
  const { week, reload } = desk;
  const { busy, problem, attempt } = useAttempt();
  const toast = useToast();
  const { text, lines, base } = draft ?? { text: song.lyrics ?? "", lines: null, base: song.lyrics };
  const change = (next: Partial<Draft>) => {
    const changed = { text, lines, base, ...next };
    onDraft(changed.text === (base ?? "") && changed.lines === null ? null : changed);
  };
  const clash = !busy && base !== song.lyrics;
  const store = () =>
    attempt(async () => {
      const { songs, revision } = await get<Week>(weekPath(week.held_on));
      const now = songs[at];
      if (!now || now.title !== song.title || now.lyrics !== base) return reload();
      const after = await putSeen(desk, `/songs/${now.id}/lyrics`, { text, lines }, revision);
      onClose();
      toast({ text: savedText(week, after), undo: () => void attempt(async () => void (await restore(after))) });
    });
  return (
    <>
      <div className="mt-4 max-w-150 space-y-4">
        {clash && <Clash theirs={song.lyrics ?? "가사 없음"} onTheirs={onClose} onMine={() => onDraft({ text, lines, base: song.lyrics })} />}
        <div>
          <label htmlFor="lyrics" className="font-semibold">
            가사
          </label>
          <textarea
            id="lyrics"
            autoFocus
            maxLength={MOST}
            className="field mt-1 min-h-60 leading-relaxed"
            placeholder="받은 가사를 붙여 넣어 주세요"
            value={text}
            onChange={(event) => change({ text: event.target.value })}
          />
          <p className="mt-1 text-soft">가사를 자막으로 쓰려면 교회의 이용 허락이 필요합니다.</p>
        </div>
        <Choices label="한 장에 넣을 줄 수" options={LINES} value={lines ?? 0} onChange={(value) => change({ lines: value || null })} />
        <p className="-mt-2 text-soft">빈 줄에서는 언제나 다음 장으로 넘어갑니다. 빈 줄을 지우면 두 장이 합쳐집니다.</p>
        {text.trim() && <Pictures text={text} lines={lines} font={week.font} />}
      </div>
      <div className="h-6 shrink-0" />
      <SaveBar week={week} busy={busy || clash || !text.trim()} problem={problem} onSave={store} onCancel={onClose} />
    </>
  );
}
