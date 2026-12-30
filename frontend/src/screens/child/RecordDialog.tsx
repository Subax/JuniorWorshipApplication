import { Actions, Button, Choices, Dialog, Field, TextInput, todayInKorea, useAction } from "../../ui";
import { RECORD_TYPES, type RecordType } from "./form";

interface Draft {
  type: RecordType;
  date: string;
  text: string;
  next: string;
}
/** 내용만 적으면 끝나도록 나머지를 미리 골라 둔다. */
export const blankRecord = (): Draft => ({ type: "일상", date: todayInKorea(), text: "", next: "" });

interface Props {
  draft: Draft;
  onDraft: (draft: Draft) => void;
  onAdd: () => Promise<void>;
  onClose: () => void;
}

export const RecordDialog = (props: Props) => (
  <Dialog title="기록 추가" onClose={props.onClose}>
    <RecordForm {...props} />
  </Dialog>
);

function RecordForm({ draft, onDraft, onAdd, onClose }: Props) {
  const { busy, run } = useAction();
  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        void run(onAdd);
      }}
    >
      <Choices
        label="종류"
        options={RECORD_TYPES.map((value) => ({ value, label: value }))}
        value={draft.type}
        onChange={(type) => onDraft({ ...draft, type })}
      />
      <Field
        label="날짜"
        type="date"
        required
        max={todayInKorea()}
        value={draft.date}
        onChange={(event) => onDraft({ ...draft, date: event.target.value })}
      />
      <label className="block">
        <span className="font-semibold">내용</span>
        <textarea
          autoFocus
          required
          rows={4}
          maxLength={4000}
          className="field mt-1 min-h-32 resize-y"
          value={draft.text}
          onChange={(event) => onDraft({ ...draft, text: event.target.value })}
        />
      </label>
      <label className="block">
        <span className="font-semibold">
          다음 할 일 <span className="font-normal text-soft">(선택)</span>
        </span>
        <TextInput
          className="field mt-1"
          maxLength={200}
          value={draft.next}
          onChange={(event) => onDraft({ ...draft, next: event.target.value })}
        />
      </label>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" icon="check" disabled={busy}>
          기록 저장
        </Button>
      </Actions>
    </form>
  );
}
