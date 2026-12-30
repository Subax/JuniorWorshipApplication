import { type ReactNode, useEffect, useState } from "react";
import type { Me } from "../../api";
import { Stage } from "../../Stage";
import { Icon } from "../../icons";
import { Pane } from "../../loading";
import { useWidth } from "../../screen";
import { LinkButton, Loaded, Notice, Pill, useLoad } from "../../ui";
import { Preview } from "./Preview";
import { type DriveFile, dayOf, iconOf, kindOf } from "./file";

interface Folder {
  path: { id: string; name: string }[];
  folders: { id: string; name: string }[];
  files: DriveFile[];
}
/** 주소에서 폴더 번호 대신 쓰는 말. */
const RECENT = "recent";
const TOP = "top";
const TYPING_MS = 400;
const hrefOf = (place: string, file?: string) => `#/drive/${encodeURIComponent(place)}${file ? `/${encodeURIComponent(file)}` : ""}`;

/** 왼쪽에서 폴더와 파일을 고르고 오른쪽에서 바로 본다. 휴대폰에서는 한 화면씩 나온다. */
export function DriveScreen({ me, place = RECENT, open, tabs }: { me: Me; place?: string; open?: string; tabs: ReactNode }) {
  const { phone } = useWidth();
  const [connection, retry] = useLoad<DriveFile[]>("/drive/recent");
  const inside = phone && open !== undefined;
  // 연결 전에는 서버가 503과 이 문구를 함께 보낸다. 잠시 멈춘 것과 달리 기다려도 열리지 않는다.
  const unplugged = connection.state === "failed" && connection.message.includes("아직 연결되지 않았습니다");
  return (
    <Stage title="문서" back={inside ? hrefOf(place) : undefined} tabs={inside ? undefined : tabs}>
      {unplugged ? (
        <Unplugged admin={me.role === "admin"} />
      ) : (
        <Loaded load={connection} retry={retry}>
          {(recent) => (
            <>
              {!inside && <Browser place={place} open={open} recent={recent} />}
              {open === undefined ? (
                !phone && <Notice icon="library" title="왼쪽에서 파일을 선택해 주세요." />
              ) : (
                <Pane turn={open}>
                  <Preview id={open} />
                </Pane>
              )}
            </>
          )}
        </Loaded>
      )}
    </Stage>
  );
}

const Unplugged = ({ admin }: { admin: boolean }) => (
  <Notice icon="unplug" title="교회의 구글 드라이브가 아직 연결되지 않았습니다.">
    {admin ? (
      <>
        <p className="-mt-2 max-w-md text-soft">설정에서 '행사 문서 폴더 번호'까지 등록하면 이 화면에서 바로 파일을 엽니다.</p>
        <LinkButton tone="solid" icon="plug" href="#/connections">
          연결 설정
        </LinkButton>
      </>
    ) : (
      <p className="-mt-2 max-w-md text-soft">관리자 선생님께 드라이브 연결을 부탁해 주세요.</p>
    )}
  </Notice>
);

function Browser({ place, open, recent }: { place: string; open?: string; recent: DriveFile[] }) {
  const [text, setText] = useState("");
  const [asked, setAsked] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setAsked(text.trim()), TYPING_MS);
    return () => clearTimeout(timer);
  }, [text]);
  const searching = text.trim() !== "" && asked !== "";
  return (
    <div className="flex w-84 shrink-0 flex-col border-r border-line bg-linear-to-b from-paper to-white to-60% tight:w-72 phone:w-full phone:border-0">
      <div className="space-y-2.5 p-3.5 pb-2">
        <input type="search" aria-label="파일 찾기" placeholder="파일 이름 찾기" className="field" value={text} onChange={(event) => setText(event.target.value)} />
        <div role="group" aria-label="보기" className="flex gap-2">
          <Go to={hrefOf(RECENT)} current={!searching && place === RECENT} onGo={() => setText("")}>
            최근 파일
          </Go>
          <Go to={hrefOf(TOP)} current={!searching && place !== RECENT} onGo={() => setText("")}>
            폴더
          </Go>
        </div>
      </div>
      <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-2 pb-3">
        {searching ? <Found text={asked} open={open} /> : place === RECENT ? <Files place={RECENT} files={recent} open={open} empty="아직 파일이 없습니다." /> : <Inside key={place} place={place} open={open} />}
      </div>
      <p className="flex items-start gap-2 border-t border-line px-4 py-3 leading-snug text-soft">
        <Icon name="lock" className="mt-0.5 size-5" />
        아이 이름과 연락처가 든 파일은 드라이브에 올리지 않습니다.
      </p>
    </div>
  );
}

const Go = ({ to, current, onGo, children }: { to: string; current: boolean; onGo: () => void; children: string }) => (
  <Pill
    pressed={current}
    className="flex-1 justify-center"
    onClick={() => {
      onGo();
      location.hash = to;
    }}
  >
    {children}
  </Pill>
);

function Found({ text, open }: { text: string; open?: string }) {
  const [load, reload] = useLoad<DriveFile[]>(`/drive/search?q=${encodeURIComponent(text)}`);
  return (
    <Loaded load={load} retry={reload}>
      {(files) => <Files place={RECENT} files={files} open={open} empty="찾는 파일이 없습니다. 다른 낱말로 찾아 주세요." />}
    </Loaded>
  );
}

function Inside({ place, open }: { place: string; open?: string }) {
  const [load, reload] = useLoad<Folder>(`/drive/folder${place === TOP ? "" : `?id=${encodeURIComponent(place)}`}`);
  return (
    <Loaded load={load} retry={reload}>
      {({ path, folders, files }) => {
        const above = path.at(-2);
        return (
          <>
            {path.length > 0 && (
              <a href={hrefOf(above?.id ?? TOP)} className="flex min-h-13 items-center gap-2 rounded-2xl px-3 leading-snug font-semibold text-button hover:bg-paper">
                <Icon name="chevron-left" />
                {above?.name ?? "모든 폴더"}
              </a>
            )}
            {path.length > 0 && <h2 className="px-3 pt-1 pb-2 text-lg leading-snug font-bold">{path.at(-1)!.name}</h2>}
            {folders.length > 0 && (
              <ul>
                {folders.map((folder) => (
                  <li key={folder.id}>
                    <a href={hrefOf(folder.id)} className="press flex min-h-13 items-center gap-3 rounded-2xl px-3 py-1.5 leading-snug hover:bg-paper">
                      <Icon name="folder" className="size-5.5 text-button" />
                      <span className="min-w-0 flex-1 font-semibold">{folder.name}</span>
                      <Icon name="chevron-right" className="size-5 text-edge" />
                    </a>
                  </li>
                ))}
              </ul>
            )}
            {(files.length > 0 || folders.length === 0) && <Files place={place} files={files} open={open} empty="이 폴더에는 파일이 없습니다." />}
          </>
        );
      }}
    </Loaded>
  );
}

function Files({ place, files, open, empty }: { place: string; files: DriveFile[]; open?: string; empty: string }) {
  if (files.length === 0) return <p className="px-3 py-8 text-center text-soft">{empty}</p>;
  return (
    <ul>
      {files.map((file) => (
        <li key={file.id}>
          <a
            href={hrefOf(place, file.id)}
            aria-current={file.id === open ? "page" : undefined}
            className="press flex min-h-16 items-center gap-3 rounded-2xl px-3 py-2 leading-snug hover:bg-paper aria-[current]:bg-leaf"
          >
            <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-leaf text-button">
              <Icon name={iconOf(file)} />
            </span>
            <span className="min-w-0 flex-1">
              <FileName file={file} className="block font-semibold" />
              <span className="block text-base text-soft">
                {kindOf(file)}, {dayOf(file.modified_at)}
              </span>
              {file.folder && <span className="block text-base text-soft">{file.folder}</span>}
              {file.has_student_name && (
                <span className="mt-1 inline-flex items-center gap-1.5 rounded-full bg-sun px-2.5 text-base leading-7 font-semibold text-sun-ink">
                  <Icon name="triangle-alert" className="size-4.5" />
                  이름 확인
                </span>
              )}
            </span>
          </a>
        </li>
      ))}
    </ul>
  );
}

/** 파일 이름에 아이 이름이 있으면 '이름 가림'을 따른다. */
export function FileName({ file, className }: { file: DriveFile; className: string }) {
  return <span className={className}>{file.name}</span>;
}
