import { type ReactNode, useState } from "react";
import type { Church, Today } from "../../api";
import { matches } from "../../hangul";
import { Icon } from "../../icons";
import { Pane } from "../../loading";
import { type Page, type Part, type Visit, hrefOf, partsOf } from "../../menu";
import { useWidth } from "../../screen";
import { LinkTabs, Stage } from "../../Stage";
import { Bar, Button, Loaded, Problem, useAttempt, useLoad } from "../../ui";
import { SavedSettings, type Settings, useDraftKeys, useDrafts, useSettings } from "./drafts";

interface FrameProps {
  /** 이 선생님이 열 수 있는 묶음. 관리자가 아니면 내 설정 하나뿐이다. */
  pages: Page[];
  page: Page;
  visit: Visit;
}

/** 설정의 틀. 왼쪽에서 묶음을 고르고 가운데에서 바꾸고 오른쪽에서 미리 본다. */
export function SettingsFrame({ pages, page, visit }: FrameProps) {
  const { phone } = useWidth();
  const parts = partsOf(page, visit.church);
  const part = parts.find((each) => each.route === (visit.rest[0] ?? "")) ?? parts[0]!;
  const tabs = parts.length > 1 && (
    <LinkTabs label={`${page.name} 화면`} tabs={parts.map((each) => ({ href: hrefOf(page, each), name: each.name, current: each === part }))} />
  );
  return (
    <Stage title={phone ? page.name : "설정"} back={phone ? "#/more" : undefined} tabs={phone && tabs}>
      {!phone && pages.length > 1 && <Groups pages={pages} current={page} church={visit.church} />}
      <div className="flex min-w-0 flex-1 flex-col">
        {!phone && pages.length > 1 && (
          <header className="flex shrink-0 flex-wrap items-center gap-x-6 gap-y-2 px-7 pt-5 pb-1">
            <h2 className="text-[1.625rem] leading-tight font-bold tracking-tight">{page.name}</h2>
            {tabs}
          </header>
        )}
        <Pane keep turn={hrefOf(page, part)}>
          {page.admin ? (
            <AdminPart page={page} parts={parts} part={part} visit={visit} />
          ) : (
            <Body>
              <div className={pages.length > 1 ? "" : "mx-auto w-full max-w-160"}>{part.render(visit)}</div>
            </Body>
          )}
        </Pane>
      </div>
    </Stage>
  );
}

/** 설정 묶음의 목록. 적은 말이 있으면 묶음 안의 화면까지 찾아 준다. */
function Groups({ pages, current, church }: { pages: Page[]; current: Page; church: Church }) {
  const { tight } = useWidth();
  const [text, setText] = useState("");
  const [todos] = useLoad<Today["todos"]>("/todos");
  const drafts = useDraftKeys();
  const waiting = (page: Page) => page.parts?.some((part) => part.keys?.some((key) => drafts.includes(key)));
  const asked = (page: Page) => todos.state === "ready" && todos.data.some((todo) => todo.href === hrefOf(page));
  const found = pages.flatMap((page) =>
    partsOf(page, church)
      .filter((part) => matches(part.name, text) || matches(page.name, text) || (part.words ?? "").includes(text.trim()))
      .map((part) => ({ page, part })),
  );
  const look = "press flex min-h-13 items-center gap-3 rounded-xl px-3 py-1.5 leading-snug hover:bg-leaf aria-[current]:bg-leaf-deep";
  return (
    <nav aria-label="설정 메뉴" className="flex w-66 shrink-0 flex-col gap-0.5 overflow-y-auto border-r border-line bg-linear-to-b from-paper to-white p-3 tight:w-52">
      <input
        type="search"
        aria-label="설정 찾기"
        placeholder={tight ? "설정 찾기" : "설정 찾기, 예: 배경"}
        className="field mb-2"
        value={text}
        onChange={(event) => setText(event.target.value)}
      />
      {text.trim() ? (
        <>
          {found.map(({ page, part }) => (
            <a key={hrefOf(page, part)} href={hrefOf(page, part)} className={look} onClick={() => setText("")}>
              <span>
                <span className="block font-semibold">{part.name}</span>
                <span className="block text-base text-soft">{page.name}</span>
              </span>
            </a>
          ))}
          {found.length === 0 && <p className="px-3 py-2 text-soft">찾는 설정이 없습니다.</p>}
        </>
      ) : (
        pages.map((page) => (
          <a key={page.route} href={hrefOf(page)} aria-current={page === current ? "page" : undefined} className={look}>
            <Icon name={page.icon} className="size-5.5 text-button" />
            <span className="min-w-0 flex-1">
              <span className="block font-semibold">{page.name}</span>
              {!tight && page.note && <span className="block text-base text-soft">{page.note}</span>}
            </span>
            {(waiting(page) || asked(page)) && (
              <span className="flex shrink-0 flex-col items-end gap-1">
                {waiting(page) && <Tag>적용 전</Tag>}
                {asked(page) && <Tag>확인</Tag>}
              </span>
            )}
          </a>
        ))
      )}
    </nav>
  );
}

const Tag = ({ children }: { children: string }) => (
  <span className="shrink-0 rounded-full bg-sun px-2.5 text-base leading-7 font-semibold text-sun-ink">{children}</span>
);

const Body = ({ aside, children }: { aside?: ReactNode; children: ReactNode }) => (
  <div className="flex min-h-0 flex-1 tight:block tight:overflow-y-auto">
    {aside && <aside className="order-last w-76 shrink-0 overflow-y-auto border-l border-line p-6 tight:w-full tight:border-l-0 tight:px-7 tight:pb-0 phone:px-5">{aside}</aside>}
    <div className="flex min-w-0 flex-1 flex-col overflow-y-auto overscroll-contain px-7 pt-5 pb-5 has-[[data-bar]]:pb-0 tight:min-h-full tight:overflow-visible phone:px-5">{children}</div>
  </div>
);

function AdminPart({ page, parts, part, visit }: { page: Page; parts: Part[]; part: Part; visit: Visit }) {
  const [load, reload] = useLoad<Settings>("/settings");
  const refresh = async () => {
    await Promise.all([reload(), visit.onChurch()]);
  };
  return (
    <Loaded load={load} retry={reload}>
      {(settings) => (
        <SavedSettings value={{ settings, refresh }}>
          <Body key={hrefOf(page, part)} aside={part.aside?.(visit)}>
            {part.render(visit)}
            <ApplyBar always={part.keys !== undefined} keys={parts.flatMap((each) => each.keys ?? [])} />
          </Body>
        </SavedSettings>
      )}
    </Loaded>
  );
}

function ApplyBar({ always, keys }: { always: boolean; keys: Part["keys"] }) {
  const { changed, drop, apply } = useDrafts(keys);
  const { settings } = useSettings();
  const { busy, problem, attempt } = useAttempt();
  const { phone } = useWidth();
  // 휴대폰에서는 화면이 좁으므로 바꾼 것이 있을 때만 나온다.
  if (changed.length === 0 && (!always || phone)) return null;
  if (changed.length === 0) return <Bar title="지금 쓰고 있는 설정입니다" note="바꾼 내용은 적용을 눌러야 모두에게 반영됩니다." />;
  return (
    <Bar
      title="아직 적용하지 않았습니다"
      note={
        <>
          {changed.map((key) => settings.names[key]).join(", ")}
          <Problem>{problem}</Problem>
        </>
      }
    >
      <Button tone="plain" disabled={busy} onClick={() => attempt(async () => drop())}>
        변경 취소
      </Button>
      {/* 다른 탭에서는 그 탭의 버튼('선생님 추가' 등)만 채운다. */}
      <Button tone={always ? "solid" : "plain"} icon="check" disabled={busy} onClick={() => attempt(apply)}>
        적용
      </Button>
    </Bar>
  );
}
