import { useState } from "react";
import { post } from "../../api";
import { Icon } from "../../icons";
import { Actions, Button, Choices, Dialog, useAttempt } from "../../ui";
import { TextBox, Trouble } from "../discussion/writing";
import { withDays } from "./parts";
import { SOURCE_ICONS, type Sentence, type Source } from "./wiki";

export const MOST = 300;
/** 원본 대신 선생님이 직접 아는 내용을 근거로 삼는다. */
const KNOWN = 0;

interface Props {
  sections: string[];
  sources: (Source & { text?: string })[];
  eventId?: number | null;
  onAdd: (sentence: Sentence) => Promise<void> | void;
  onClose: () => void;
}

/** 문장 하나를 직접 쓴다. 어디에서 안 내용인지 함께 고른다. */
export const AddSentence = (props: Props) => (
  <Dialog title="문장 추가" wide onClose={props.onClose}>
    <Form {...props} />
  </Dialog>
);

function Form({ sections, sources, eventId = null, onAdd, onClose }: Props) {
  const [section, setSection] = useState(sections[0]!);
  const [text, setText] = useState("");
  const [source, setSource] = useState(KNOWN);
  const { busy, problem, submit } = useAttempt();
  const choice = "flex min-h-13 items-start gap-3 py-3 leading-snug has-checked:font-medium";
  return (
    <form
      className="space-y-5"
      onSubmit={submit(async () => {
        const written = text.trim();
        const basis =
          source === KNOWN ? (await post<{ id: number }>("/wiki/sources", { title: "선생님이 직접 아는 내용", text: written, event_id: eventId })).id : source;
        await onAdd({ section, text: written, sources: [basis] });
        onClose();
      })}
    >
      {sections.length > 1 && <Choices label="항목" options={sections.map((name) => ({ value: name, label: name }))} value={section} onChange={setSection} />}
      <label className="block">
        <span className="font-semibold">문장</span>
        <TextBox autoFocus required rows={2} maxLength={MOST} className="field mt-1 min-h-20" value={text} onChange={(event) => setText(event.target.value)} />
        <span className="mt-1 block text-soft">한 문장에 한 가지 내용만 적습니다. 아이 이름은 적지 않습니다.</span>
      </label>
      <Trouble>{problem}</Trouble>
      <fieldset>
        <legend className="font-semibold">근거</legend>
        <div className="mt-1 divide-y divide-line border-y border-line">
          <label className={choice}>
            <input type="radio" name="source" className="size-6 shrink-0 accent-button" checked={source === KNOWN} onChange={() => setSource(KNOWN)} />
            직접 아는 내용
          </label>
          {sources.filter((each) => each.kind !== "note").map((each) => (
            <label key={each.id} className={choice}>
              <input type="radio" name="source" className="size-6 shrink-0 accent-button" checked={source === each.id} onChange={() => setSource(each.id)} />
              <Icon name={SOURCE_ICONS[each.kind]} className="mt-0.5 size-5 text-button" />
              <span className="min-w-0 flex-1">
                {each.name}
                {each.text && <span className="line-clamp-2 font-normal text-soft">{withDays(each.text)}</span>}
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" disabled={busy || !text.trim()}>
          문장 추가
        </Button>
      </Actions>
    </form>
  );
}
