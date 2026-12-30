import { type ReactNode, useEffect, useState } from "react";
import type { Church, Me, Student } from "../../api";
import { Avatar, IconButton, Stage } from "../../Stage";
import { matches } from "../../hangul";
import { Icon } from "../../icons";
import { useModule } from "../../modules";
import { Private, PrivateInput, useHidden } from "../../privacy";
import { useWidth } from "../../screen";
import { LinkButton, Loaded, Notice, useLoad } from "../../ui";
import { AddStudent } from "./AddStudent";
import { ChildDocument } from "./ChildDocument";
import { Consents } from "./Consents";
import { classOf, letterOf, needsFace } from "./student";

const NEW = "new";

export function ChildrenScreen({ church, me, open, tabs }: { church: Church; me: Me; open?: string; tabs: ReactNode }) {
  const [load, reload] = useLoad<Student[]>("/students");
  const { tight, phone } = useWidth();
  const safety = useModule("safety");
  /** 직접 열거나 닫지 않았으면 화면 너비에 따른다. */
  const [info, setInfo] = useState<boolean | null>(null);
  useEffect(() => setInfo(null), [open]);
  const infoOpen = info ?? !tight;
  const picked = load.state === "ready" ? load.data.find((student) => `${student.id}` === open) : undefined;
  const inside = phone && open !== undefined;

  return (
    <Stage
      title={inside ? open === NEW ? "학생 등록" : <Private>{picked?.name ?? "아이 문서"}</Private> : "아이들"}
      back={inside ? "#/children" : undefined}
      tabs={inside ? undefined : tabs}
      extra={picked?.can_open && <IconButton icon="panel-right" label="정보 칸" pressed={infoOpen} onClick={() => setInfo(!infoOpen)} />}
    >
      <Loaded load={load} retry={reload}>
        {(students) => (
          <>
            {!inside && <List students={students} me={me} open={open} />}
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
            ) : picked.can_open ? (
              <ChildDocument key={picked.id} student={picked} me={me} info={infoOpen} onInfo={setInfo} onChanged={reload} />
            ) : (
              <Scroll>
                <h2 className="text-[2rem] leading-tight font-bold tracking-tight">
                  <Private>{picked.name}</Private>
                </h2>
                <p className="text-soft">{classOf(picked)}</p>
                <p className="mt-5 flex items-center gap-3 rounded-2xl bg-paper p-4">
                  <Icon name="lock" className="size-5.5 text-button" />
                  담당 반의 선생님과 관리자만 열 수 있습니다.
                </p>
                {safety && picked.class_name && me.covering?.split(", ").includes(picked.class_name) && (
                  <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2">
                    <p className="min-w-48 flex-1">오늘 대타로 맡은 반입니다. 비상 연락처와 알레르기는 안전 카드에 있습니다.</p>
                    <LinkButton icon="shield-plus" href={`#/safety/${picked.id}`}>
                      안전 카드
                    </LinkButton>
                  </div>
                )}
                <div className="mt-7">
                  <Consents student={picked} me={me} onChanged={reload} />
                </div>
              </Scroll>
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

function List({ students, me, open }: { students: Student[]; me: Me; open?: string }) {
  const [text, setText] = useState("");
  const [onlyFaceless, setOnlyFaceless] = useState(false);
  const faceless = students.filter(needsFace).length;
  const shown = students.filter((student) => matches(student.name, text) && (!onlyFaceless || needsFace(student)));
  /** 담임에게는 맡은 반을 먼저 보여 준다. */
  const groups =
    me.role === "admin"
      ? [{ title: "", students: shown }]
      : [
          { title: "담당 반", students: shown.filter((student) => student.can_open) },
          { title: "다른 반", students: shown.filter((student) => !student.can_open) },
        ];
  return (
    <div className="flex w-65 shrink-0 flex-col border-r border-line bg-linear-to-b from-paper to-white to-60% rail:w-58 phone:w-full phone:border-0">
      <div className="space-y-2 p-3.5 pb-2">
        <PrivateInput type="search" aria-label="아이 찾기" placeholder="이름이나 초성" value={text} onChange={(e) => setText(e.target.value)} />
        <LinkButton href="#/children/new" icon="user-round-plus" className="w-full">
          학생 등록
        </LinkButton>
        {faceless > 0 && (
          <button
            type="button"
            aria-pressed={onlyFaceless}
            className="press flex min-h-11 w-full items-center justify-center gap-2 rounded-full px-3 font-medium inset-ring inset-ring-rim aria-pressed:bg-leaf-deep aria-pressed:font-semibold aria-pressed:inset-ring-0"
            onClick={() => setOnlyFaceless(!onlyFaceless)}
          >
            얼굴 등록 필요 {faceless}
          </button>
        )}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-4">
        {groups.map(
          (group) =>
            group.students.length > 0 && (
              <section key={group.title}>
                {group.title && <h2 className="px-3 pt-3 pb-1 text-base font-medium text-soft">{group.title}</h2>}
                <ul>
                  {group.students.map((student) => (
                    <Row key={student.id} student={student} current={`${student.id}` === open} />
                  ))}
                </ul>
              </section>
            ),
        )}
        {shown.length === 0 && (
          <p className="px-3 py-8 text-center text-soft">{students.length === 0 ? "아직 등록된 학생이 없습니다." : "찾는 이름이 없습니다."}</p>
        )}
      </div>
    </div>
  );
}

function Row({ student, current }: { student: Student; current: boolean }) {
  const hidden = useHidden();
  return (
    <li>
      <a
        href={`#/children/${student.id}`}
        aria-current={current ? "page" : undefined}
        className="press flex min-h-15 items-center gap-3 rounded-2xl px-3 py-1.5 leading-snug hover:bg-paper aria-[current]:bg-leaf"
      >
        <Avatar id={student.id} letter={hidden ? "" : letterOf(student.name)} />
        <span className="min-w-0 flex-1">
          <span className="block font-semibold">
            <Private>{student.name}</Private>
          </span>
          <span className="block text-base text-soft">{classOf(student)}</span>
        </span>
        {!student.can_open && <Icon name="lock" className="size-4.5 text-edge" />}
      </a>
    </li>
  );
}
