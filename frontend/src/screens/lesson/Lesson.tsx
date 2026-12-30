import { type ReactNode, useState } from "react";
import type { Me } from "../../api";
import { Stage } from "../../Stage";
import { Icon } from "../../icons";
import { LinkButton, Loaded, Notice, shortDate, useLoad } from "../../ui";
import { NewSheet } from "./NewSheet";
import { SheetScreen } from "./SheetScreen";
import { LESSON, type SheetRow } from "./sheet";

/** 설교 원고로 만드는 학년별 나눔지. 목록, 작성, 한 장. */
export function LessonScreen({ me, open, tabs }: { me: Me; open?: string; tabs: ReactNode }) {
  const edits = me.role === "admin" || me.roles.includes("pastor") || me.roles.includes("homeroom");
  // 새로 만들 때 나온 이름 안내를 나눔지 화면에서 이어서 보여 준다.
  const [warning, setWarning] = useState<string | null>(null);
  if (open === "new" && edits) return <NewSheet me={me} onWarning={setWarning} />;
  if (open !== undefined && /^\d+$/.test(open)) return <SheetScreen key={open} id={open} me={me} warning={warning} onWarning={setWarning} />;
  return (
    <Stage title="예배" tabs={tabs} scrollKey="lesson">
      <List edits={edits} />
    </Stage>
  );
}

function List({ edits }: { edits: boolean }) {
  const [load, reload] = useLoad<SheetRow[]>("/lesson/sheets");
  const add = edits && (
    <LinkButton tone="solid" icon="plus" href={`${LESSON}/new`}>
      나눔지 작성
    </LinkButton>
  );
  return (
    <Loaded load={load} retry={reload}>
      {(sheets) =>
        sheets.length === 0 ? (
          <Notice icon="book-open" title="아직 만든 나눔지가 없습니다.">
            <p className="-mt-2 max-w-md text-soft">{edits ? "설교 원고를 불러오면 학년마다 나눔 질문을 준비할 수 있습니다." : "교역자나 담임 선생님이 만들면 여기에서 보고 인쇄합니다."}</p>
            {add}
          </Notice>
        ) : (
          <div className="mx-auto w-full max-w-180">
            <div className="mb-4 flex min-h-11 flex-wrap items-center gap-3">
              <h2 className="mr-auto text-[1.625rem] leading-tight font-bold tracking-tight">공과 나눔지</h2>
              {add}
            </div>
            <ul className="divide-y divide-line border-y border-line">
              {sheets.map((sheet) => (
                <li key={sheet.id}>
                  <a href={`${LESSON}/${sheet.id}`} className="press flex min-h-16 items-center gap-4 rounded-xl px-2 py-2 leading-snug hover:bg-paper">
                    <Icon name="book-open" className="size-6 text-button" />
                    <span className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-1.5">
                      <span className="min-w-36 flex-1">
                        <b className="block font-semibold">{sheet.title}</b>
                        <span className="text-soft">
                          {shortDate(sheet.held_on)}
                          {sheet.passage && `, ${sheet.passage}`}
                        </span>
                      </span>
                      <State confirmed={sheet.confirmed} />
                    </span>
                    <Icon name="chevron-right" className="size-5.5 text-edge" />
                  </a>
                </li>
              ))}
            </ul>
          </div>
        )
      }
    </Loaded>
  );
}

export const State = ({ confirmed }: { confirmed: boolean }) => (
  <span className={`inline-flex shrink-0 items-center gap-1.5 rounded-full px-3 text-base leading-8 font-medium whitespace-nowrap ${confirmed ? "bg-leaf" : "bg-sun text-sun-ink"}`}>
    <Icon name={confirmed ? "circle-check" : "triangle-alert"} className="size-4.5" />
    {confirmed ? "확정" : "확정 전"}
  </span>
);
