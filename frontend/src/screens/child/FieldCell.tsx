import { Icon } from "../../icons";
import { Private, PrivateInput, useHidden } from "../../privacy";
import { Button, todayInKorea } from "../../ui";
import { type Cell, type Value, hasPhone, maskPhone, sameValue, textOf } from "./form";

/** 양식의 한 칸. 누르면 그 자리에서 고친다. onEdit이 없으면 보기만 한다. */
export function FieldCell({
  cell,
  value,
  phoneShown,
  focused,
  onEdit,
}: {
  cell: Cell;
  value: Value;
  phoneShown: boolean;
  /** 고치기를 마치고 돌아온 칸. 키보드 위치를 이어 간다. */
  focused: boolean;
  onEdit?: () => void;
}) {
  const hidden = useHidden();
  const text = value === null ? "미입력" : hasPhone(cell) && !phoneShown ? maskPhone(textOf(cell, value)) : textOf(cell, value);
  const mustAsk = cell.key === "allergies" && value === null;
  const look = "-mx-2.5 grid min-h-12.5 grid-cols-[6.75rem_minmax(0,1fr)_auto] items-center gap-2 border-b border-line px-2.5 py-1 text-left leading-snug";
  const inside = (
    <>
      <span className="text-soft">{cell.name}</span>
      <Private>
        {mustAsk ? (
          <span className="w-fit rounded-full bg-sun px-3 py-0.5 text-base font-medium text-sun-ink">미입력</span>
        ) : (
          <span className={value === null ? "text-soft" : "font-medium"}>{text}</span>
        )}
      </Private>
    </>
  );
  if (!onEdit) return <div className={look}>{inside}</div>;
  return (
    <button
      type="button"
      autoFocus={focused}
      disabled={hidden}
      aria-label={`${cell.name}, ${hidden ? "가린 내용" : `${text}, 수정`}`}
      className={`${look} hover:bg-paper`}
      onClick={onEdit}
    >
      {inside}
      {!hidden && <Icon name="pencil" className="hidden size-4.5 text-edge tight:block" />}
    </button>
  );
}

export function CellEditor({
  cell,
  before,
  draft,
  busy,
  onDraft,
  onSave,
  onCancel,
}: {
  cell: Cell;
  before: Value;
  draft: string;
  busy: boolean;
  onDraft: (draft: string) => void;
  /** 값을 넘기면 적은 글 대신 그 값을 저장한다. */
  onSave: (value?: Value) => void;
  onCancel: () => void;
}) {
  const hidden = useHidden();
  return (
    <form
      className="col-span-full -mx-2.5 my-1 grid grid-cols-[6.75rem_minmax(0,1fr)] items-center gap-2 rounded-2xl bg-paper px-2.5 py-2.5 phone:grid-cols-1"
      onSubmit={(event) => {
        event.preventDefault();
        onSave();
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape" && !event.nativeEvent.isComposing) onCancel();
      }}
    >
      <label htmlFor="cell-editor" className="text-soft">
        {cell.name}
      </label>
      {cell.type === "choice" && !hidden ? (
        <select id="cell-editor" autoFocus className="field" value={draft} onChange={(event) => onDraft(event.target.value)}>
          <option value="">미입력</option>
          {/* 보기에서 빠진 뒤에도 이미 적은 값은 그대로 보인다. */}
          {[...new Set([...(cell.choices ?? []), ...(draft ? [draft] : [])])].map((choice) => (
            <option key={choice}>{choice}</option>
          ))}
        </select>
      ) : (
        <PrivateInput
          id="cell-editor"
          autoFocus
          type={cell.type === "date" || cell.type === "tel" ? cell.type : "text"}
          max={cell.type === "date" && cell.section !== "custom" ? todayInKorea() : undefined}
          placeholder={cell.example}
          value={draft}
          onChange={(event) => onDraft(event.target.value)}
        />
      )}
      <span className="col-start-2 flex flex-wrap gap-2 phone:col-start-1">
        <Button type="submit" tone="plain" icon="check" disabled={busy}>
          저장
        </Button>
        {cell.none !== undefined && !sameValue(before, cell.none) && (
          <Button tone="plain" disabled={busy} onClick={() => onSave(cell.none)}>
            없음
          </Button>
        )}
        <Button tone="text" onClick={onCancel}>
          취소
        </Button>
      </span>
    </form>
  );
}
