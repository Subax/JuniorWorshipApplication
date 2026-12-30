import { useState } from "react";
import { flushSync } from "react-dom";
import { ApiError, type ClassRoom, type Me, type Student, call, post } from "../../api";
import { Icon, type IconName } from "../../icons";
import { Private, useHidden } from "../../privacy";
import { useWidth } from "../../screen";
import { Actions, Button, Dialog, Loaded, Section, plainDate, useAction, useLoad, useToast } from "../../ui";
import { Consents } from "./Consents";
import { CellEditor, FieldCell } from "./FieldCell";
import { History } from "./History";
import { InfoPane } from "./InfoPane";
import { JsonExport } from "./JsonExport";
import { PrintPaper } from "./PrintPaper";
import { RecordDialog, blankRecord } from "./RecordDialog";
import {
  type Cell,
  type ChildPage,
  RECORD_ICONS,
  RECORD_TYPES,
  type Value,
  cellsIn,
  draftOf,
  formWith,
  nextEmpty,
  sameCell,
  sameValue,
  textOf,
  valueFrom,
  valueOf,
} from "./form";
import { classOf } from "./student";

interface Props {
  student: Student;
  me: Me;
  info: boolean;
  onInfo: (open: boolean) => void;
  onChanged: () => Promise<void>;
}

export function ChildDocument(props: Props) {
  const [load, reload] = useLoad<ChildPage>(`/children/${props.student.id}`);
  return (
    <Loaded load={load} retry={reload}>
      {(page) => <Opened {...props} page={page} reload={reload} />}
    </Loaded>
  );
}

function Opened({ student, me, info, onInfo, onChanged, page, reload }: Props & { page: ChildPage; reload: () => Promise<void> }) {
  const path = `/children/${student.id}`;
  const { document } = page;
  const form = formWith(page.custom_fields);
  const cells = cellsIn(form);
  /** 고치는 중인 칸. before는 칸을 열 때 화면에 보이던 값이다. */
  const [editing, setEditing] = useState<{ cell: Cell; before: Value; draft: string } | null>(null);
  const [left, setLeft] = useState<Cell | null>(null);
  const [clash, setClash] = useState<{ cell: Cell; current: Value; mine: Value } | null>(null);
  const [record, setRecord] = useState(blankRecord);
  const [open, setOpen] = useState<"record" | "history" | "json" | "print" | null>(null);
  const [phoneShown, setPhoneShown] = useState(false);
  const hidden = useHidden();
  const { phone } = useWidth();
  const toast = useToast();
  const { busy, run } = useAction();

  const saved = async (revision: number, text: string) => {
    await reload();
    toast({ text, undo: () => void run(() => restore(revision - 1, revision, "실행을 취소했습니다.")) });
  };
  const restore = async (revision: number, seen: number, text: string) => {
    const made = await post<{ revision: number }>(`${path}/restore`, { revision, seen });
    await saved(made.revision, text);
  };

  const write = async (cell: Cell, before: Value, after: Value): Promise<boolean> => {
    if (sameValue(before, after)) return true;
    try {
      const { revision } = await call<{ revision: number }>("PUT", `${path}/fields/${cell.section}/${cell.key}`, { before, after });
      await saved(revision, `${cell.name} 저장 완료`);
      return true;
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 409)) throw error;
      setClash({ cell, current: error.current as Value, mine: after });
      return false;
    }
  };

  const edit = (cell: Cell | undefined) => {
    setLeft(editing?.cell ?? null);
    setEditing(cell ? { cell, before: valueOf(document, cell), draft: draftOf(cell, valueOf(document, cell)) } : null);
  };
  const save = (value?: Value) =>
    run(async () => {
      if (!editing) return;
      const { cell, before, draft } = editing;
      // 빈칸을 채울 때만 다음 빈칸으로 이어진다. 적힌 값을 고친 뒤에는 그 자리에서 마친다.
      if (await write(cell, before, value === undefined ? valueFrom(cell, draft) : value)) edit(before === null ? nextEmpty(cells, document, cell) : undefined);
    });
  /** 적던 칸이 있으면 먼저 저장하고 다음 칸을 연다. */
  const moveTo = (cell: Cell | undefined) =>
    run(async () => {
      if (!editing || (await write(editing.cell, editing.before, valueFrom(editing.cell, editing.draft)))) edit(cell);
    });

  const print = () =>
    run(async () => {
      await post(`${path}/exports`, { format: "pdf" });
      await reload();
      addEventListener("afterprint", () => setOpen(null), { once: true });
      flushSync(() => setOpen("print"));
      window.print();
    });

  const { child } = page;
  const blank = nextEmpty(cells, document, editing?.cell);
  return (
    <>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="min-h-0 flex-1 overflow-y-auto">
          <article className="mx-auto max-w-184 px-8 py-7 rail:px-6 phone:px-5 phone:py-5">
            <header className="flex items-start gap-2">
              <div className="min-w-0 flex-1">
                <h2 className="text-[2rem] leading-tight font-bold tracking-tight phone:text-[1.75rem]">
                  <Private>{child.name}</Private>
                </h2>
                <p className="mt-1 text-soft">
                  {classOf(child)}
                  {child.teachers.length > 0 && `, 담임 ${child.teachers.map((name) => `${name} 선생님`).join(", ")}`}
                </p>
                <p className="text-base text-soft">열람은 기록됩니다.</p>
              </div>
              {!hidden && (
                <DocumentMenu
                  items={[
                    { icon: "history", name: "변경 기록", onPick: () => setOpen("history") },
                    ...(me.role === "admin"
                      ? [
                          { icon: "braces" as const, name: "JSON 내보내기", onPick: () => setOpen("json") },
                          { icon: "download" as const, name: "PDF 저장", onPick: () => void print() },
                        ]
                      : []),
                  ]}
                />
              )}
            </header>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              {me.role === "admin" && (
                <ClassPicker
                  student={student}
                  onMoved={async () => {
                    await Promise.all([onChanged(), reload()]);
                  }}
                />
              )}
              {child.newcomer && (
                <a href="#/newcomers" className="press flex min-h-11 items-center gap-1.5 rounded-full bg-leaf px-3.5 font-medium">
                  <Icon name="sprout" className="size-4.5 text-button" />새 친구
                </a>
              )}
            </div>
            <div className="mt-3 flex min-h-11 flex-wrap items-center gap-x-3.5 gap-y-1 text-soft">
              <span role="img" aria-label={`${page.fields}칸 중 ${page.filled}칸 채움`} className="flex max-w-64 min-w-24 flex-1 gap-1">
                {cells.map((cell) => (
                  <span
                    key={`${cell.section}-${cell.key}`}
                    className={`h-2.5 flex-1 rounded-[0.1875rem_0.625rem] ${valueOf(document, cell) === null ? "inset-ring-[1.5px] inset-ring-edge" : "bg-main"}`}
                  />
                ))}
              </span>
              <span>
                {page.fields}칸 중 <b className="font-semibold text-ink">{page.filled}칸</b>
              </span>
              {blank && !hidden && page.can_edit && (
                <Button tone="text" className="ml-auto" disabled={busy} onClick={() => moveTo(blank)}>
                  다음 빈칸
                </Button>
              )}
            </div>

            {form.map(({ section, name, icon, cells: inside }) => (
              <Section
                key={section}
                title={name}
                icon={icon}
                action={
                  section === "basic" &&
                  !hidden && (
                    <Button tone="text" aria-pressed={phoneShown} onClick={() => setPhoneShown(!phoneShown)}>
                      {phoneShown ? "연락처 가림" : "연락처 표시"}
                    </Button>
                  )
                }
              >
                <div className="grid grid-cols-2 gap-x-6 border-t border-line tight:grid-cols-1">
                  {inside.map((cell) =>
                    editing && sameCell(editing.cell, cell) ? (
                      <CellEditor
                        key={cell.key}
                        {...editing}
                        busy={busy}
                        onDraft={(draft) => setEditing({ ...editing, draft })}
                        onSave={save}
                        onCancel={() => edit(undefined)}
                      />
                    ) : (
                      <FieldCell
                        key={cell.key}
                        cell={cell}
                        value={valueOf(document, cell)}
                        phoneShown={phoneShown}
                        focused={sameCell(left, cell) && editing === null}
                        onEdit={page.can_edit ? () => moveTo(cell) : undefined}
                      />
                    ),
                  )}
                </div>
              </Section>
            ))}

            <Section title="기록" icon="notebook-pen">
              {document.records.length === 0 ? (
                <p className="text-soft">아직 기록이 없습니다.</p>
              ) : (
                <ol className="divide-y divide-line border-t border-line">
                  {document.records.map((one) => (
                    <li key={one.id} className="flex gap-3.5 py-3.5">
                      <span className="grid size-10 shrink-0 place-items-center rounded-[0.875rem] bg-leaf text-button">
                        <Icon name={RECORD_ICONS[one.type]} />
                      </span>
                      <div className="min-w-0 flex-1">
                        <p className="flex flex-wrap gap-x-2.5">
                          <b className="font-semibold">{one.type}</b>
                          <span className="text-soft">
                            {plainDate(one.date)}, {one.author_name} 선생님
                          </span>
                        </p>
                        <p className="whitespace-pre-line">
                          <Private wide>{one.text}</Private>
                        </p>
                        {one.next && (
                          <p className="text-soft">
                            다음 할 일: <Private>{one.next}</Private>
                          </p>
                        )}
                      </div>
                    </li>
                  ))}
                </ol>
              )}
            </Section>

            <Consents student={student} me={me} onChanged={onChanged} />
          </article>
        </div>
        <div className="shrink-0 px-6 pt-2 pb-5 phone:px-3 phone:pt-1.5 phone:pb-2.5">
          <div className="mx-auto flex min-h-16 max-w-188 items-center gap-3 rounded-3xl bg-white p-2 pl-5 shadow-[0_0_0_1px_var(--color-rim),var(--shadow-lift)]">
            <p className="flex-1 leading-snug">
              <b className="font-semibold">기록 {document.records.length}건</b>
              <span className="block text-base text-soft">
                {page.can_edit ? RECORD_TYPES.toReversed().join(", ") : "수정과 기록 추가는 이 아이의 담임, 교역자, 관리자 선생님이 할 수 있습니다."}
              </span>
            </p>
            {page.can_edit && (
              <Button icon="plus" onClick={() => setOpen("record")}>
                기록 추가
              </Button>
            )}
          </div>
        </div>
      </div>

      {info && <InfoPane page={page} closable={phone} onClose={() => onInfo(false)} />}

      {open === "record" && (
        <RecordDialog
          draft={record}
          onDraft={setRecord}
          onAdd={async () => {
            const { revision } = await post<{ revision: number }>(`${path}/records`, { ...record, next: record.next || null });
            setOpen(null);
            setRecord(blankRecord());
            await saved(revision, "기록을 추가했습니다.");
          }}
          onClose={() => setOpen(null)}
        />
      )}
      {open === "history" && (
        <History
          path={path}
          page={page}
          onRestore={async (revision) => {
            await restore(revision, page.revision, "이전 내용으로 복구했습니다.");
            setOpen(null);
          }}
          onClose={() => setOpen(null)}
        />
      )}
      {open === "json" && <JsonExport path={path} onClose={() => setOpen(null)} />}
      {open === "print" && <PrintPaper page={page} />}
      {clash && (
        <Clash
          {...clash}
          onKeep={async () => {
            setClash(null);
            edit(undefined);
            await reload();
          }}
          onMine={async () => {
            if (await write(clash.cell, clash.current, clash.mine)) {
              setClash(null);
              edit(undefined);
            }
          }}
          onClose={() => setClash(null)}
        />
      )}
    </>
  );
}

interface ClashProps {
  cell: Cell;
  current: Value;
  mine: Value;
  onKeep: () => Promise<void>;
  onMine: () => Promise<void>;
}

/** 두 선생님이 같은 칸을 고쳤을 때 두 값을 모두 보여 준다. */
const Clash = ({ onClose, ...props }: ClashProps & { onClose: () => void }) => (
  <Dialog title={`${props.cell.name}, 다른 선생님이 먼저 고쳤습니다`} onClose={onClose}>
    <ClashBody {...props} />
  </Dialog>
);

function ClashBody({ cell, current, mine, onKeep, onMine }: ClashProps) {
  const { busy, run } = useAction();
  return (
    <>
      <dl className="grid grid-cols-2 gap-3">
        {[
          { name: "저장된 값", value: current },
          { name: "내가 적은 값", value: mine },
        ].map(({ name, value }) => (
          <div key={name} className="rounded-2xl bg-paper p-4">
            <dt className="text-soft">{name}</dt>
            <dd className="mt-1 text-lg font-semibold">
              <Private>{textOf(cell, value) || "미입력"}</Private>
            </dd>
          </div>
        ))}
      </dl>
      <Actions>
        <Button tone="plain" disabled={busy} onClick={() => run(onKeep)}>
          저장된 값 유지
        </Button>
        <Button disabled={busy} onClick={() => run(onMine)}>
          내 값 저장
        </Button>
      </Actions>
    </>
  );
}

function DocumentMenu({ items }: { items: { icon: IconName; name: string; onPick: () => void }[] }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="relative" onKeyDown={(event) => event.key === "Escape" && setOpen(false)}>
      <Button tone="text" icon="ellipsis" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}>
        문서 메뉴
      </Button>
      {open && (
        <>
          <div className="fixed inset-0 z-10" onClick={() => setOpen(false)} />
          <div role="menu" className="rise absolute top-full right-0 z-20 w-56 rounded-[1.25rem] bg-white p-2 shadow-[0_0_0_1px_var(--color-line),var(--shadow-float)]">
            {items.map(({ icon, name, onPick }) => (
              <button
                key={name}
                type="button"
                role="menuitem"
                className="flex min-h-11.5 w-full items-center gap-3 rounded-xl px-3 text-left hover:bg-paper"
                onClick={() => {
                  setOpen(false);
                  onPick();
                }}
              >
                <Icon name={icon} className="size-5.5 text-button" />
                {name}
              </button>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

function ClassPicker({ student, onMoved }: { student: Student; onMoved: () => Promise<void> }) {
  const [load] = useLoad<ClassRoom[]>("/classes");
  const toast = useToast();
  const { busy, run } = useAction();
  if (load.state !== "ready") return null;
  const name = (id: number | null) => load.data.find((room) => room.id === id)?.name ?? "반 미정";
  const move = (from: number | null, to: number | null) =>
    run(async () => {
      await call("PUT", `/students/${student.id}/class`, { class_id: to });
      await onMoved();
      toast({ text: `${name(to)} 이동 완료`, undo: () => void move(to, from) });
    });
  return (
    <label className="flex items-center gap-2">
      <span className="text-soft">반</span>
      <select
        className="field w-auto"
        disabled={busy}
        value={student.class_id ?? ""}
        onChange={(event) => void move(student.class_id, event.target.value ? Number(event.target.value) : null)}
      >
        <option value="">반 미정</option>
        {load.data.map((room) => (
          <option key={room.id} value={room.id}>
            {room.name}
          </option>
        ))}
      </select>
    </label>
  );
}
