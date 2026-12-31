import { type ReactNode, useEffect, useState } from "react";
import { ApiError } from "../../api";
import { Icon } from "../../icons";
import { Loading } from "../../loading";
import { Player } from "../../player";
import { useWidth } from "../../screen";
import { Failed, LinkButton, Loaded, Notice, Pill, useLoad } from "../../ui";
import { FileName } from "./Drive";
import { type DriveFile, dayOf, driveUrl, kindOf } from "./file";

export function Preview({ id }: { id: string }) {
  const [load, reload] = useLoad<DriveFile>(`/drive/file?id=${encodeURIComponent(id)}`);
  // 구글에서 고치고 돌아오면 바뀐 내용을 다시 읽는다.
  useEffect(() => {
    const back = () => document.visibilityState === "visible" && void reload();
    document.addEventListener("visibilitychange", back);
    return () => document.removeEventListener("visibilitychange", back);
  }, [reload]);
  return (
    <section aria-label="미리보기" className="flex min-w-0 flex-1 flex-col">
      <Loaded load={load} retry={reload}>
        {(file) => (
          <>
            <Header file={file} />
            <Body key={file.modified_at} file={file} />
          </>
        )}
      </Loaded>
    </section>
  );
}

function Header({ file }: { file: DriveFile }) {
  const shown = file.view === "pdf" || file.view === "image";
  return (
    <header className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-2 border-b border-line px-5 py-3">
      <div className="min-w-44 flex-1 leading-snug">
        <h2>
          <FileName file={file} className="text-lg font-bold" />
        </h2>
        <p className="text-soft">
          {kindOf(file)}, {dayOf(file.modified_at)}
          {file.editor && `, ${file.editor} 선생님`}
        </p>
      </div>
      <div className="flex flex-wrap gap-2">
        {shown && (
          <LinkButton icon="external-link" href={`/api${driveUrl("view", file.id)}`} newTab className="px-3.5 phone:px-2.5">
            새 창
          </LinkButton>
        )}
        {file.view !== "link" && file.view !== "download" && (
          <LinkButton icon="download" href={`/api${driveUrl("download", file.id)}`} className="px-3.5 phone:px-2.5">
            내려받기
          </LinkButton>
        )}
        {file.link && (
          <LinkButton icon="pencil" href={file.link} className="px-3.5 phone:px-2.5">
            구글 편집
          </LinkButton>
        )}
      </div>
      {file.has_student_name && (
        <p className="flex w-full items-start gap-2 rounded-2xl bg-sun px-4 py-2.5 leading-snug font-medium text-sun-ink">
          <Icon name="triangle-alert" className="mt-0.5 size-5" />
          파일 이름에 아이 이름이 있습니다. '구글 편집'을 눌러 이름을 바꿔 주세요.
        </p>
      )}
    </header>
  );
}

function Body({ file }: { file: DriveFile }) {
  const { phone } = useWidth();
  switch (file.view) {
    case "table":
      return <Tables id={file.id} />;
    case "pdf":
      return (
        <Opened path={driveUrl("view", file.id)}>
          {(url) => (
            <>
              <iframe title="문서 내용" src={`${url}#navpanes=0&view=FitH`} className="min-h-0 w-full flex-1 bg-paper" />
              {phone && <p className="border-t border-line px-5 py-2.5 leading-snug text-soft">첫 쪽만 보이면 '새 창'을 눌러 주세요.</p>}
            </>
          )}
        </Opened>
      );
    case "image":
      return (
        <Opened path={driveUrl("view", file.id)}>
          {(url) => (
            <div className="min-h-0 flex-1 overflow-auto bg-paper p-5">
              <img src={url} alt="" className="mx-auto max-h-full max-w-full rounded-2xl object-contain" />
            </div>
          )}
        </Opened>
      );
    case "video":
      return (
        <div className="grid min-h-0 flex-1 place-items-center overflow-auto bg-paper p-5 phone:p-3">
          <Player
            src={`/api${driveUrl("video", file.id)}`}
            title={file.name}
            className="aspect-video max-h-full w-full max-w-5xl"
            fallback={
              <Notice icon="film" title="이 브라우저에서 열 수 없는 동영상입니다. 내려받아 열어 주세요.">
                <LinkButton tone="solid" icon="download" href={`/api${driveUrl("download", file.id)}`}>
                  내려받기
                </LinkButton>
              </Notice>
            }
          />
        </div>
      );
    case "download":
      return (
        <Notice icon="file" title={`${kindOf(file)}은 앱 안에서 볼 수 없습니다. 내려받아 열어 주세요.`}>
          <LinkButton tone="solid" icon="download" href={`/api${driveUrl("download", file.id)}`}>
            내려받기
          </LinkButton>
        </Notice>
      );
    case "link":
      return <Notice icon="external-link" title="구글에서만 열리는 파일입니다. '구글 편집'을 눌러 주세요." />;
  }
}

/** 먼저 열리는지 확인한다. 문제가 있으면 빈 칸 대신 이유를 보여 준다. 파일은 맥미니에 잠깐 남아 있어 두 번째는 바로 열린다. */
function Opened({ path, children }: { path: string; children: (url: string) => ReactNode }) {
  const [trouble, setTrouble] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    const stop = new AbortController();
    setTrouble(null);
    fetch(`/api${path}`, { signal: stop.signal })
      .then(async (response) => {
        if (!response.ok) {
          const problem = (await response.json().catch(() => null)) as { detail?: unknown } | null;
          throw new ApiError(response.status, typeof problem?.detail === "string" ? problem.detail : "파일을 열지 못했습니다. 잠시 후 다시 시도해 주세요.");
        }
        setReady(true);
        stop.abort();
      })
      .catch((error: unknown) => stop.signal.aborted || setTrouble(error instanceof ApiError ? error.message : "연결할 수 없습니다. 와이파이나 인터넷 연결을 확인해 주세요."));
    return () => stop.abort();
  }, [path, turn]);
  if (trouble) return <Failed message={trouble} away={false} retry={() => setTurn(turn + 1)} />;
  return ready ? children(`/api${path}`) : <Loading text="파일을 여는 중" slow />;
}

interface Sheet {
  name: string;
  rows: string[][];
  /** 너무 커서 앞부분만 온 표. */
  cut: boolean;
}
const NUMBER = /^-?[\d,]+(\.\d+)?%?$/;
/** 0은 A, 26은 AA. */
const letters = (at: number): string => (at < 26 ? "" : letters(Math.floor(at / 26) - 1)) + String.fromCharCode(65 + (at % 26));

function Tables({ id }: { id: string }) {
  const [load, reload] = useLoad<{ sheets: Sheet[] }>(driveUrl("table", id));
  const [at, setAt] = useState(0);
  return (
    <Loaded load={load} retry={reload}>
      {({ sheets }) => {
        const sheet = sheets[at];
        if (!sheet || sheet.rows.length === 0) return <Notice icon="file-spreadsheet" title="표에 적힌 내용이 없습니다." />;
        return (
          <>
            {sheets.length > 1 && (
              <div role="group" aria-label="시트" className="flex shrink-0 flex-wrap gap-2 px-5 pt-3">
                {sheets.map((each, index) => (
                  <Pill key={index} pressed={index === at} onClick={() => setAt(index)}>
                    {each.name}
                  </Pill>
                ))}
              </div>
            )}
            {sheet.cut && <p className="px-5 pt-3 leading-snug text-soft">표가 커서 앞부분만 보입니다. 전체는 '내려받기'로 확인해 주세요.</p>}
            <div className="min-h-0 flex-1 overflow-auto bg-paper p-5">
              <Grid rows={sheet.rows} />
            </div>
          </>
        );
      }}
    </Loaded>
  );
}

const CELL = "border-r border-b border-line px-3.5 py-2 leading-snug";

const Grid = ({ rows }: { rows: string[][] }) => (
  <table className="border-separate border-spacing-0 overflow-hidden rounded-xl border-t border-l border-line bg-white shadow-lift">
    <thead>
      <tr className="bg-paper text-soft">
        <th className={CELL}>
          <span className="sr-only">줄</span>
        </th>
        {rows[0]!.map((_, at) => (
          <th key={at} scope="col" className={`${CELL} font-medium`}>
            {letters(at)}
          </th>
        ))}
      </tr>
    </thead>
    <tbody>
      {rows.map((row, at) => (
        <tr key={at} className={at === 0 ? "bg-leaf font-semibold" : ""}>
          <th scope="row" className={`${CELL} bg-paper font-medium text-soft tabular-nums`}>
            {at + 1}
          </th>
          {row.map((text, column) => (
            <td key={column} className={`${CELL} min-w-20 ${NUMBER.test(text) ? "text-right whitespace-nowrap tabular-nums" : ""}`}>
              {text}
            </td>
          ))}
        </tr>
      ))}
    </tbody>
  </table>
);
