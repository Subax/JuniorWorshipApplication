import { useState } from "react";
import { type ClassRoom, type Student, call, get, post } from "../../api";
import { matches } from "../../hangul";
import { Icon } from "../../icons";
import { Private, PrivateInput, useNameFor } from "../../privacy";
import { Actions, Bar, Button, Dialog, LinkButton, Loaded, Pill, Problem, Section, useAction, useAttempt, useLoad, useToast } from "../../ui";
import { classOf } from "../child/student";

/** 이름의 띄어쓰기만 다른 것도 같은 아이로 본다. */
const whoIs = (student: Student) => `${student.grade} ${student.name.replace(/\s/g, "")}`;

function twinsIn(students: Student[]): [Student, Student] | null {
  const seen = new Map<string, Student>();
  for (const student of students) {
    const other = seen.get(whoIs(student));
    if (other) return [other, student];
    seen.set(whoIs(student), student);
  }
  return null;
}

export function Roster({ grades }: { grades: number[] }) {
  const [students, reload] = useLoad<Student[]>("/students");
  const [rooms, reloadRooms] = useLoad<ClassRoom[]>("/classes");
  return (
    <Loaded load={students} retry={reload}>
      {(list) => (
        <Loaded load={rooms} retry={reloadRooms}>
          {(classes) => <Table students={list} classes={classes} grades={grades} reload={reload} />}
        </Loaded>
      )}
    </Loaded>
  );
}

const NO_CLASS = "none";
const COLUMNS = "grid grid-cols-[2.75rem_minmax(0,1fr)_7rem_11rem] items-center gap-2 tight:grid-cols-[2.75rem_minmax(0,1fr)_6.25rem_8.5rem] phone:grid-cols-[2.75rem_minmax(0,2fr)_minmax(0,3fr)]";

function Table({ students, classes, grades, reload }: { students: Student[]; classes: ClassRoom[]; grades: number[]; reload: () => Promise<void> }) {
  const [text, setText] = useState("");
  const [grade, setGrade] = useState<number | null>(null);
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [merging, setMerging] = useState<[Student, Student] | null>(null);
  const [twinsHidden, setTwinsHidden] = useState(false);
  const toast = useToast();
  const nameFor = useNameFor();
  const { busy, run } = useAction();

  const twins = twinsHidden ? null : twinsIn(students);
  const shown = students.filter((student) => matches(student.name, text) && (grade === null || student.grade === grade));
  const chosen = students.filter((student) => picked.has(student.id));
  const allPicked = shown.length > 0 && shown.every((student) => picked.has(student.id));
  const roomName = (id: number | null) => classes.find((room) => room.id === id)?.name ?? "반 미정";
  const count = (value: number) => students.filter((student) => student.grade === value).length;

  const toggle = (ids: number[], on: boolean) =>
    setPicked((now) => {
      const next = new Set(now);
      for (const id of ids) on ? next.add(id) : next.delete(id);
      return next;
    });
  const edit = (student: Student, name: string, nextGrade: number) =>
    run(async () => {
      await call("PUT", `/students/${student.id}`, { name, grade: nextGrade });
      await reload();
      toast({
        text: name === student.name ? `${nextGrade}학년으로 바꿨습니다.` : "이름을 바꿨습니다.",
        undo: () => void edit({ ...student, name, grade: nextGrade }, student.name, student.grade),
      });
    });
  const move = (moved: Student[], classId: number | null) =>
    run(async () => {
      await post("/students/move", { student_ids: moved.map((student) => student.id), class_id: classId });
      await reload();
      setPicked(new Set());
      toast({
        text: `${moved.length}명, ${roomName(classId)} 이동 완료`,
        undo: () =>
          void run(async () => {
            for (const from of new Set(moved.map((student) => student.class_id)))
              await post("/students/move", { student_ids: moved.filter((student) => student.class_id === from).map((student) => student.id), class_id: from });
            await reload();
          }),
      });
    });
  const archive = (gone: Student[]) =>
    run(async () => {
      const student_ids = gone.map((student) => student.id);
      await post("/students/archive", { student_ids });
      await reload();
      setPicked(new Set());
      toast({
        text: `${gone.length}명을 보관했습니다.`,
        undo: () =>
          void run(async () => {
            await post("/students/unarchive", { student_ids });
            await reload();
          }),
      });
    });

  return (
    <>
      <div className="w-full max-w-208">
        <h3 className="text-xl font-bold tracking-tight">학생 {students.length}명</h3>
        <p className="mb-4 text-soft">칸을 누르면 바로 고칠 수 있습니다. 여러 명을 선택하면 반을 한 번에 옮깁니다.</p>
        {twins && (
          <div className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl bg-sun p-4 text-sun-ink">
            <Icon name="triangle-alert" className="size-6" />
            <p className="min-w-52 flex-1 leading-snug">
              <b className="block font-semibold">같은 아이로 보이는 이름이 있습니다</b>
              <Private>{twins[0].name}</Private>, {twins[0].grade}학년에 두 번 있습니다.
            </p>
            <Button tone="plain" onClick={() => setMerging(twins)}>
              중복 확인
            </Button>
            <Button tone="text" className="text-sun-ink hover:bg-white/50" onClick={() => setTwinsHidden(true)}>
              알림 닫기
            </Button>
          </div>
        )}
        <div className="mb-3 flex flex-wrap gap-2">
          <div className="w-52 phone:w-full">
            <PrivateInput type="search" aria-label="학생 찾기" placeholder="이름이나 초성" value={text} onChange={(event) => setText(event.target.value)} />
          </div>
          <Pill pressed={grade === null} onClick={() => setGrade(null)}>
            전체 {students.length}
          </Pill>
          {grades.map((value) => (
            <Pill key={value} pressed={grade === value} onClick={() => setGrade(value)}>
              {value}학년 {count(value)}
            </Pill>
          ))}
        </div>
        <div className={`${COLUMNS} border-b border-line text-soft`}>
          <Check label="보이는 학생 모두 선택" checked={allPicked} onChange={(on) => toggle(shown.map((student) => student.id), on)} />
          <span className="phone:hidden">이름</span>
          <span className="phone:hidden">학년</span>
          <span className="phone:hidden">반</span>
          <span className="col-span-2 hidden phone:block">모두 선택</span>
        </div>
        <ul className="divide-y divide-line border-b border-line">
          {shown.map((student) => (
            <li key={student.id} className={`${COLUMNS} py-1.5 ${picked.has(student.id) ? "bg-leaf" : ""}`}>
              <Check label={`${nameFor(student.name)} 선택`} checked={picked.has(student.id)} onChange={(on) => toggle([student.id], on)} />
              <div className="phone:col-span-2">
                <NameCell key={student.name} label={`${nameFor(student.name)} 이름`} name={student.name} onSave={(name) => edit(student, name, student.grade)} />
              </div>
              <select
                aria-label={`${nameFor(student.name)} 학년`}
                className="field border-line phone:col-start-2"
                disabled={busy}
                value={student.grade}
                onChange={(event) => void edit(student, student.name, Number(event.target.value))}
              >
                {[...new Set([...grades, student.grade])].map((value) => (
                  <option key={value} value={value}>
                    {value}학년
                  </option>
                ))}
              </select>
              <ClassSelect
                label={`${nameFor(student.name)} 반`}
                classes={classes}
                className="border-line"
                disabled={busy}
                value={student.class_id === null ? NO_CLASS : `${student.class_id}`}
                onPick={(classId) => void move([student], classId)}
              />
            </li>
          ))}
        </ul>
        {shown.length === 0 && <p className="py-8 text-center text-soft">{students.length === 0 ? "등록한 학생이 없습니다." : "찾는 이름이 없습니다."}</p>}
      </div>
      {chosen.length > 0 ? (
        <Chosen
          chosen={chosen}
          classes={classes}
          busy={busy}
          onMove={(classId) => void move(chosen, classId)}
          onArchive={() => void archive(chosen)}
          onMerge={(pair) => setMerging(pair)}
          onClear={() => setPicked(new Set())}
        />
      ) : (
        <Bar title="한 명씩 등록할 수도 있습니다" note="사진과 얼굴 동의는 동의서를 받은 뒤 아이 문서에서 등록합니다.">
          <LinkButton tone="solid" icon="user-round-plus" href="#/children/new">
            학생 등록
          </LinkButton>
        </Bar>
      )}
      {merging && (
        <Dialog title="중복 학생 병합" wide onClose={() => setMerging(null)}>
          <Merge
            pair={merging}
            onClose={() => setMerging(null)}
            onMerged={async () => {
              await reload();
              setPicked(new Set());
              setMerging(null);
              toast({ text: "두 기록을 하나로 합쳤습니다." });
            }}
          />
        </Dialog>
      )}
    </>
  );
}

const Check = ({ label, checked, onChange }: { label: string; checked: boolean; onChange: (on: boolean) => void }) => (
  <label className="grid size-11 place-items-center">
    <input type="checkbox" aria-label={label} className="size-6 accent-button" checked={checked} onChange={(event) => onChange(event.target.checked)} />
  </label>
);

/** 다른 곳을 누르거나 엔터를 치면 저장하고, Esc를 누르면 원래 이름으로 돌아간다. */
function NameCell({ label, name, onSave }: { label: string; name: string; onSave: (name: string) => Promise<void> }) {
  const [text, setText] = useState(name);
  const save = async () => {
    const next = text.trim();
    if (next === "" || next === name) return setText(name);
    await onSave(next);
    // 저장하지 못했으면 이 칸이 그대로 남아 있으므로 원래 이름을 보여 준다.
    setText(name);
  };
  return (
    <PrivateInput
      aria-label={label}
      className="field border-line font-semibold"
      maxLength={40}
      value={text}
      onChange={(event) => setText(event.target.value)}
      onBlur={() => void save()}
      onKeyDown={(event) => {
        if (event.nativeEvent.isComposing) return;
        if (event.key === "Enter") event.currentTarget.blur();
        if (event.key === "Escape") setText(name);
      }}
    />
  );
}

export const ClassSelect = ({
  label,
  classes,
  value,
  empty,
  className = "",
  disabled,
  onPick,
}: {
  label: string;
  classes: ClassRoom[];
  /** 고르지 않았으면 빈 글자. */
  value: string;
  /** 아직 고르지 않았을 때 보이는 말. */
  empty?: string;
  className?: string;
  disabled?: boolean;
  onPick: (classId: number | null) => void;
}) => (
  <select
    aria-label={label}
    className={`field ${className}`}
    disabled={disabled}
    value={value}
    onChange={(event) => onPick(event.target.value === NO_CLASS ? null : Number(event.target.value))}
  >
    {empty && (
      <option value="" disabled>
        {empty}
      </option>
    )}
    <option value={NO_CLASS}>반 미정</option>
    {classes.map((room) => (
      <option key={room.id} value={room.id}>
        {room.name}
      </option>
    ))}
  </select>
);

/** 선택한 학생들에게 할 수 있는 일. */
function Chosen({
  chosen,
  classes,
  busy,
  onMove,
  onArchive,
  onMerge,
  onClear,
}: {
  chosen: Student[];
  classes: ClassRoom[];
  busy: boolean;
  onMove: (classId: number | null) => void;
  onArchive: () => void;
  onMerge: (pair: [Student, Student]) => void;
  onClear: () => void;
}) {
  const [room, setRoom] = useState<number | null | undefined>(undefined);
  const [first, second] = chosen;
  return (
    <Bar
      title={`${chosen.length}명 선택`}
      note={
        <span className="flex flex-wrap items-center">
          <Button tone="text" className="-ml-3" disabled={busy} onClick={onArchive}>
            보관
          </Button>
          {chosen.length === 2 && (
            <Button tone="text" disabled={busy} onClick={() => onMerge([first!, second!])}>
              병합
            </Button>
          )}
          <Button tone="text" onClick={onClear}>
            선택 해제
          </Button>
        </span>
      }
    >
      <ClassSelect
        label="옮길 반"
        classes={classes}
        empty="옮길 반"
        className="w-40"
        value={room === undefined ? "" : room === null ? NO_CLASS : `${room}`}
        onPick={setRoom}
      />
      <Button disabled={busy || room === undefined} onClick={() => onMove(room ?? null)}>
        반 이동
      </Button>
    </Bar>
  );
}

interface MergePreview {
  attendance: number;
  talents: number;
  photos: number;
  records: number;
  /** 두 문서에 서로 다른 값이 적힌 칸의 이름. */
  conflicts: string[];
}

/** 남길 학생을 고르면 다른 학생의 기록이 옮겨진다. 되돌릴 수 없어서 옮길 내용을 먼저 보여 준다. */
function Merge({ pair, onMerged, onClose }: { pair: [Student, Student]; onMerged: () => Promise<void>; onClose: () => void }) {
  const [keep, setKeep] = useState<Student | null>(null);
  const [preview, setPreview] = useState<MergePreview | null>(null);
  const { busy, problem, attempt } = useAttempt();
  const gone = pair.find((student) => student !== keep)!;

  const pick = (student: Student) =>
    attempt(async () => {
      setKeep(student);
      setPreview(null);
      const other = pair.find((each) => each !== student)!;
      setPreview(await get<MergePreview>(`/students/merge?keep_id=${student.id}&remove_id=${other.id}`));
    });
  const merge = () =>
    attempt(async () => {
      await post("/students/merge", { keep_id: keep!.id, remove_id: gone.id });
      await onMerged();
    });
  return (
    <>
      <p className="mb-3">같은 아이라면 명단에 남길 쪽을 선택해 주세요. 다른 아이라면 창을 닫아 주세요.</p>
      <div className="grid grid-cols-2 gap-3 phone:grid-cols-1">
        {pair.map((student) => (
          <button
            key={student.id}
            type="button"
            aria-pressed={student === keep}
            className="press rounded-2xl p-4 text-left leading-snug inset-ring inset-ring-rim aria-pressed:bg-leaf aria-pressed:inset-ring-2 aria-pressed:inset-ring-button"
            onClick={() => pick(student)}
          >
            <b className="block text-lg font-semibold">
              <Private>{student.name}</Private>
            </b>
            <span className="block text-soft">{classOf(student)}</span>
            <span className="block text-soft">학생 번호 {student.id}</span>
          </button>
        ))}
      </div>
      {preview && (
        <Section title="옮기는 내용">
          <p>
            출석 {preview.attendance}번, 달란트 {preview.talents}개, 사진 {preview.photos}장, 기록 {preview.records}건이 남는 학생에게 옮겨집니다.
          </p>
          {preview.conflicts.length > 0 && (
            <p className="mt-2">두 문서의 내용이 다른 칸은 남는 학생의 값을 씁니다: {preview.conflicts.join(", ")}</p>
          )}
          <p className="mt-2 font-semibold">합친 뒤에는 되돌릴 수 없습니다.</p>
        </Section>
      )}
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button tone="danger" disabled={busy || !preview} onClick={merge}>
          병합
        </Button>
      </Actions>
    </>
  );
}
