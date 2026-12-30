import { type ReactNode, useEffect, useState } from "react";
import type { Church, Me, Student } from "../../api";
import { Avatar, IconButton, Stage } from "../../Stage";
import { Icon } from "../../icons";
import { matches } from "../../hangul";
import { Pane } from "../../loading";
import { useWidth } from "../../screen";
import { LinkButton, Loaded, Notice, useLoad, TextInput } from "../../ui";
import { AddStudent } from "./AddStudent";
import { ChildDocument } from "./ChildDocument";
import { ClassSwitch } from "./ClassSwitch";
import { classOf, letterOf, needsFace } from "./student";

const NEW = "new";

export function ChildrenScreen({ church, me, open, tabs }: { church: Church; me: Me; open?: string; tabs: ReactNode }) {
  const [load, reload] = useLoad<Student[]>("/students");
  const { tight, phone } = useWidth();
  /** 직접 열거나 닫지 않았으면 화면 너비에 따른다. */
  const [info, setInfo] = useState<boolean | null>(null);
  const [everyone, setEveryone] = useState(false);
  useEffect(() => setInfo(null), [open]);
  const infoOpen = info ?? !tight;
  const picked = load.state === "ready" ? load.data.find((student) => `${student.id}` === open) : undefined;
  const inside = phone && open !== undefined;

  return (
    <Stage
      title={inside ? open === NEW ? "학생 등록" : picked?.name ?? "아이 문서" : "아이들"}
      back={inside ? "#/children" : undefined}
      tabs={inside ? undefined : tabs}
      extra={picked && <IconButton icon="panel-right" label="정보 칸" pressed={infoOpen} onClick={() => setInfo(!infoOpen)} />}
    >
      <Loaded load={load} retry={reload}>
        {(students) => (
          <>
            {!inside && <List students={students} open={open} everyone={everyone} onEveryone={setEveryone} />}
            {open === undefined ? (
              !phone && <Notice icon="file-text" title="왼쪽에서 아이를 선택해 주세요." />
            ) : open === NEW ? (
              <Scroll>
                <h2 className="mb-4 text-[1.75rem] font-bold tracking-tight phone:hidden">학생 등록</h2>
                <AddStudent
                  grades={church.grades}
                  onAdded={async (id) => {
                    await reload();
                    location.hash = `#/children/${id}`;
                  }}
                />
              </Scroll>
            ) : picked === undefined ? (
              <Notice icon="triangle-alert" title="학생을 찾을 수 없습니다." />
            ) : (
              <Pane turn={`${picked.id}`}>
                <ChildDocument student={picked} me={me} info={infoOpen} onInfo={setInfo} onChanged={reload} />
              </Pane>
            )}
          </>
        )}
      </Loaded>
    </Stage>
  );
}

const Scroll = ({ children }: { children: ReactNode }) => (
  <div className="min-w-0 flex-1 overflow-y-auto">
    <div className="mx-auto max-w-184 px-8 py-7 rail:px-6 phone:px-5 phone:py-5">{children}</div>
  </div>
);

function List({ students, open, everyone, onEveryone }: { students: Student[]; open?: string; everyone: boolean; onEveryone: (everyone: boolean) => void }) {
  const [text, setText] = useState("");
  const [onlyFaceless, setOnlyFaceless] = useState(false);
  const mine = students.filter((student) => student.mine);
  // 이름으로 찾을 때는 반을 바꾸지 않아도 모든 아이에서 찾는다.
  const among = text || everyone || mine.length === 0 ? students : mine;
  const faceless = among.filter(needsFace).length;
  const shown = among.filter((student) => matches(student.name, text) && (!onlyFaceless || needsFace(student)));
  return (
    <div className="flex w-65 shrink-0 flex-col border-r border-line bg-linear-to-b from-paper to-white to-60% rail:w-58 phone:w-full phone:border-0">
      <div className="space-y-2 p-3.5 pb-2">
        <TextInput type="search" aria-label="아이 찾기" placeholder="이름이나 초성" value={text} onChange={(e) => setText(e.target.value)} />
        <ClassSwitch mine={mine.length} all={students.length} everyone={everyone || text !== ""} onChange={onEveryone} />
        <LinkButton href="#/children/new" icon="user-round-plus" className="w-full">
          학생 등록
        </LinkButton>
        {(faceless > 0 || onlyFaceless) && (
          <button
            type="button"
            aria-pressed={onlyFaceless}
            className="press flex min-h-11 w-full items-center justify-center gap-2 rounded-full px-3 font-medium inset-ring inset-ring-rim aria-pressed:bg-leaf-deep aria-pressed:font-semibold aria-pressed:inset-ring-0"
            onClick={() => setOnlyFaceless(!onlyFaceless)}
          >
            얼굴 촬영 필요 {faceless}
          </button>
        )}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-4">
        <ul>
          {shown.map((student) => (
            <Row key={student.id} student={student} current={`${student.id}` === open} />
          ))}
        </ul>
        {shown.length === 0 && (
          <p className="px-3 py-8 text-center text-soft">{students.length === 0 ? "아직 등록된 학생이 없습니다." : "찾는 이름이 없습니다."}</p>
        )}
      </div>
    </div>
  );
}

function Row({ student, current }: { student: Student; current: boolean }) {
  return (
    <li>
      <a
        href={`#/children/${student.id}`}
        aria-current={current ? "page" : undefined}
        className="press flex min-h-15 items-center gap-3 rounded-2xl px-3 py-1.5 leading-snug hover:bg-paper aria-[current]:bg-leaf"
      >
        <Avatar id={student.id} letter={letterOf(student.name)} />
        <span className="min-w-0 flex-1">
          <span className="block font-semibold">
            {student.name}
          </span>
          <span className="block text-base text-soft">{classOf(student)}</span>
          {needsFace(student) && (
            <span className="flex items-center gap-1 text-base text-soft">
              <Icon name="scan-face" className="size-4.5" />
              {student.faces === 0 ? "얼굴 등록 전" : "얼굴 재촬영 권장"}
            </span>
          )}
        </span>
      </a>
    </li>
  );
}
