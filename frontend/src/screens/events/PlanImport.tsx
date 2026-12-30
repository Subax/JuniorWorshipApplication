import { useState } from "react";
import { ApiError, post } from "../../api";
import { Icon } from "../../icons";
import { Bar, Button, Dialog, Loaded, Problem, Section, momentOf, useAttempt, useLoad } from "../../ui";
import { AiWait } from "../AiWait";
import type { AiStatus } from "../wiki/data";
import { IMPORT } from "./plan";
import { tableText } from "./clipboard";

/** 연도를 알면 등록까지 끝난다. 모르면 읽은 표를 돌려받아 연도와 함께 다시 보낸다. */
type Answer = { needs_year: false; id: number } | { needs_year: true; years: number[]; text: string; unsure: number[]; scanned: boolean };
interface Past {
  id: number;
  year: number;
  title: string;
  created_at: string;
  undone_at: string | null;
  teacher: string | null;
  added: number;
}
const EXCEL = /\.xlsx$/i;
const MOST_FILES = 4;
/** 서버가 한 번에 받는 크기. app/guard.py의 UPLOAD보다 조금 작다. */
const MOST_BYTES = 24_000_000;

/** 일정표를 넣는 화면. 등록할 수 없는 선생님이 주소로 열면 이유만 나온다. */
export function PlanImport() {
  const [load, reload] = useLoad<Past[]>("/calendar/imports");
  return (
    <Loaded load={load} retry={reload}>
      {(past) => <Put past={past} />}
    </Loaded>
  );
}

/** 파일을 고르거나 표를 붙여 넣으면 캘린더에 바로 등록된다. */
function Put({ past }: { past: Past[] }) {
  const [files, setFiles] = useState<File[]>([]);
  const [text, setText] = useState("");
  const [asked, setAsked] = useState<(Answer & { needs_year: true }) | null>(null);
  const [ai] = useLoad<AiStatus>("/ai/status");
  const { busy, problem, attempt } = useAttempt();
  const reason = ai.state === "ready" && !ai.data.on ? (ai.data.reason ?? "AI를 쓸 수 없습니다.") : null;
  const scans = files.some((file) => !EXCEL.test(file.name));

  const add = (more: File[]) => {
    setText("");
    // 엑셀 파일은 하나만, 그림과 PDF는 여러 장을 함께 읽는다.
    const all = [...files, ...more];
    const excel = all.findLast((file) => EXCEL.test(file.name));
    setFiles(excel && EXCEL.test(more.at(-1)?.name ?? "") ? [excel] : all.filter((file) => !EXCEL.test(file.name)).slice(0, MOST_FILES));
  };
  const finish = (answer: Answer) => {
    if (answer.needs_year) setAsked(answer);
    else location.hash = `${IMPORT}/${answer.id}`;
  };
  const register = () =>
    attempt(async () => {
      if (files.reduce((sum, file) => sum + file.size, 0) > MOST_BYTES) throw new ApiError(413, "파일을 모두 합쳐 24MB까지 넣을 수 있습니다. 나누어 등록해 주세요.");
      if (files.length === 0) return finish(await post<Answer>("/calendar/imports/table", { text }));
      const body = new FormData();
      for (const file of files) body.append("files", file);
      finish(await post<Answer>("/calendar/imports/files", body));
    });
  const answer = (year: number) =>
    attempt(async () => {
      const { text: read, unsure, scanned } = asked!;
      setAsked(null);
      finish(await post<Answer>("/calendar/imports/table", { text: read, unsure, scanned, year }));
    });
  const paste = (event: React.ClipboardEvent) => {
    const table = tableText(event.clipboardData.getData("text/html"));
    const pictures = [...event.clipboardData.files];
    if (table) {
      event.preventDefault();
      setFiles([]);
      setText(table);
    } else if (pictures.length > 0 && !event.clipboardData.getData("text/plain")) {
      event.preventDefault();
      add(pictures);
    }
  };

  const ready = files.length > 0 || text.trim() !== "";
  const blocked = scans && reason !== null;
  return (
    <>
      <div className="w-full max-w-184 pb-2" onPaste={busy ? undefined : paste}>
        <p className="text-soft">한 해 일정표를 넣으면 날짜와 종류를 읽어 캘린더에 바로 등록합니다. 등록한 뒤에 확인하고, 한 번에 취소할 수 있습니다.</p>
        <Section title="파일 선택" icon="upload">
          <p className="mb-3 text-soft">일정표를 찍거나 저장한 그림, PDF, 엑셀 파일을 넣을 수 있습니다. 여러 쪽이면 함께 선택해 주세요. 한글 파일은 PDF로 저장하거나 표를 복사해 아래에 붙여 넣습니다.</p>
          <label className="press inline-flex min-h-11.5 items-center gap-2 rounded-xl px-4.5 font-semibold inset-ring inset-ring-rim hover:bg-paper has-focus-visible:outline-3">
            <Icon name="upload" className="size-4.5" />
            {files.length > 0 ? "파일 추가" : "그림, PDF, 엑셀 선택"}
            <input
              type="file"
              multiple
              accept="image/png,image/jpeg,application/pdf,.xlsx"
              className="sr-only"
              disabled={busy}
              onChange={(event) => {
                const picked = [...(event.target.files ?? [])];
                event.target.value = "";
                if (picked.length > 0) add(picked);
              }}
            />
          </label>
          {files.length > 0 && (
            <ul className="mt-3 divide-y divide-line border-y border-line">
              {files.map((file, index) => (
                <li key={`${index}-${file.name}`} className="flex min-h-13 items-center gap-3">
                  <Icon name={EXCEL.test(file.name) ? "file-spreadsheet" : file.type === "application/pdf" ? "file-text" : "image"} className="size-5.5 text-button" />
                  <span className="min-w-0 flex-1 leading-snug font-medium">{file.name}</span>
                  <Button tone="text" icon="x" className="-mr-3 font-normal text-soft" disabled={busy} aria-label={`${file.name} 빼기`} onClick={() => setFiles(files.filter((each) => each !== file))}>
                    빼기
                  </Button>
                </li>
              ))}
            </ul>
          )}
          {(scans || reason) && (
            <p className={`mt-3 flex items-start gap-2 rounded-2xl p-4 leading-snug ${scans ? "bg-sun text-sun-ink" : "bg-paper"}`}>
              <Icon name={reason ? "triangle-alert" : "shield-alert"} className="mt-0.5 size-5 shrink-0" />
              <span>
                {reason ? (
                  <>그림과 PDF는 AI로 읽습니다. {reason} 엑셀 파일과 표 붙여 넣기는 지금도 쓸 수 있습니다.</>
                ) : (
                  <>그림과 PDF는 구글 제미나이로 보내서 읽습니다. 아이 이름이나 연락처가 없는 일정표인지 먼저 확인해 주세요.</>
                )}
              </span>
            </p>
          )}
        </Section>
        {files.length === 0 && (
          <Section title="표 붙여 넣기" icon="copy">
            <label>
              <span className="mb-3 block text-soft">한글이나 엑셀에서 제목 줄부터 표 전체를 복사해 붙여 넣습니다. AI를 쓰지 않습니다.</span>
              <textarea
                aria-label="일정표"
                className="field min-h-40 leading-snug"
                maxLength={200_000}
                placeholder="여기를 누르고 붙여 넣어 주세요."
                value={text}
                disabled={busy}
                onChange={(event) => setText(event.target.value)}
              />
            </label>
          </Section>
        )}
        {past.length > 0 && <History past={past} />}
      </div>
      <Bar
        title={files.length > 0 ? `파일 ${files.length}개` : ready ? "붙여 넣은 표" : "파일을 선택하거나 표를 붙여 넣어 주세요"}
        note={busy && scans ? <AiWait /> : problem ? <Problem>{problem}</Problem> : blocked ? "지금은 그림과 PDF를 읽을 수 없습니다." : ready && "누르면 캘린더에 바로 등록합니다."}
      >
        <Button icon="calendar-days" disabled={busy || !ready || blocked} onClick={register}>
          {busy ? "읽는 중" : "일정 등록"}
        </Button>
      </Bar>
      {asked && (
        <Dialog title="몇 년 일정표인가요?" onClose={() => setAsked(null)}>
          <p className="mb-4 text-soft">표에서 연도를 찾지 못했습니다. 연도를 누르면 바로 등록합니다.</p>
          <div className="flex gap-2 *:flex-1">
            {asked.years.map((year) => (
              <Button key={year} tone="plain" onClick={() => answer(year)}>
                {year}년
              </Button>
            ))}
          </div>
        </Dialog>
      )}
    </>
  );
}

const History = ({ past }: { past: Past[] }) => (
  <Section title="등록한 일정표" icon="history">
    <ul className="divide-y divide-line border-y border-line">
      {past.map(({ id, year, title, created_at, undone_at, teacher, added }) => (
        <li key={id}>
          <a href={`${IMPORT}/${id}`} className="flex min-h-16 items-center gap-3 rounded-xl px-2 py-2.5 leading-snug hover:bg-paper">
            <span className="min-w-0 flex-1">
              <span className="block font-semibold">{title || `${year}년 일정표`}</span>
              <span className="block text-soft">
                {[momentOf(created_at), teacher, undone_at ? "등록 취소함" : added > 0 ? `일정 ${added}건` : "새 일정 없음"].filter(Boolean).join(", ")}
              </span>
            </span>
            <Icon name="chevron-right" className="size-5.5 text-edge" />
          </a>
        </li>
      ))}
    </ul>
  </Section>
);
