import { Fragment, type ReactNode, useState } from "react";
import { Actions, Button, Dialog, Field, Picker, TextInput, plainDate, todayInKorea } from "../../ui";
import { type Edit, type Found, type Row, changedIn, nameOf } from "./rosterTable";

const DATES = ["birthday", "first_visit"];
const ISO = /^\d{4}-\d\d-\d\d$/;
const said = (value: string) => (ISO.test(value) ? plainDate(value) : value);

/** 명단의 한 줄. 확신이 낮은 값은 노란 바탕으로 표시한다. */
export function RosterLine({ row, fields, onOpen, children }: { row: Row; fields: Found["fields"]; onOpen: () => void; children?: ReactNode }) {
  const value = (key: string, text: string, missing = false) => (
    <span key={key} className={missing || row.unsure.includes(key) ? "rounded bg-sun px-1 font-medium text-sun-ink" : ""}>
      {text}
    </span>
  );
  const dropped = row.dropped.map((each) => each.key);
  const parts = [
    value("grade", row.grade === null ? "학년 없음" : `${row.grade}학년`, row.grade === null),
    value("class", row.class_name || "반 미정", row.missing.includes("class")),
    value("signed", row.consent_signed_on ? `동의서 ${plainDate(row.consent_signed_on)}` : "동의서 날짜 없음", !row.consent_signed_on),
  ];
  const details = Object.entries(row.details)
    .filter(([key]) => !dropped.includes(key))
    .map(([key, text]) => value(key, `${nameOf(fields, key)} ${said(text)}`));
  /** 여러 줄을 한 번에 채우는 것은 노란 표시로 충분하다. */
  const problems = row.problems.length > row.missing.length ? row.problems : [];
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 py-2.5">
      <span className="min-w-52 flex-1 leading-normal">
        <b className={`font-semibold ${row.unsure.includes("name") ? "rounded bg-sun px-1 text-sun-ink" : ""}`}>{row.name || "이름 없음"}</b> <List parts={parts} />
        {details.length > 0 && (
          <span className="block text-soft">
            <List parts={details} />
          </span>
        )}
        {problems.map((text) => (
          <span key={text} className="block font-medium text-danger">
            {text}
          </span>
        ))}
        {[...row.notes, ...row.hints].map((text) => (
          <span key={text} className="block">
            {text}
          </span>
        ))}
        {row.dropped.map((each) => (
          <span key={each.key} className="block">
            넣지 않는 내용: {each.text}
          </span>
        ))}
        <span className="block text-soft">{row.where}</span>
      </span>
      <span className="flex flex-wrap gap-2">
        {children}
        <Button tone={children ? "text" : "plain"} icon="pencil" aria-label={`${row.name || row.where} 수정`} onClick={onOpen}>
          수정
        </Button>
      </span>
    </li>
  );
}

const List = ({ parts }: { parts: ReactNode[] }) =>
  parts.map((part, index) => (
    <Fragment key={index}>
      {index > 0 && ", "}
      {part}
    </Fragment>
  ));

/** 한 줄을 고치거나 뺀다. 파일은 바뀌지 않는다. */
export function RosterRowDialog({
  row,
  fields,
  keys,
  classes,
  grades,
  onClose,
  onRemove,
  onSave,
}: {
  row: Row;
  fields: Found["fields"];
  /** 이 파일에 있는 아이 문서의 칸. */
  keys: string[];
  classes: string[];
  grades: number[];
  onClose: () => void;
  onRemove: () => void;
  onSave: (edit: Edit) => void;
}) {
  const [name, setName] = useState(row.name);
  const [grade, setGrade] = useState(row.grade);
  const [room, setRoom] = useState(row.class_name);
  const [signed, setSigned] = useState(row.consent_signed_on ?? "");
  const [details, setDetails] = useState(row.details);
  return (
    <Dialog title={row.name || row.where} onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault();
          onSave(changedIn(row, { name: name.trim(), grade, class_name: room, consent_signed_on: signed || null, details }));
        }}
      >
        <label className="block">
          <span className="font-semibold">이름</span>
          <TextInput className="field mt-1" required maxLength={40} value={name} onChange={(event) => setName(event.target.value)} />
        </label>
        <div className="grid grid-cols-2 gap-3">
          <Picker
            label="학년"
            value={grade ?? 0}
            options={[...(grade === null || !grades.includes(grade) ? [{ value: grade ?? 0, label: grade === null ? "선택" : `${grade}학년` }] : []), ...grades.map((value) => ({ value, label: `${value}학년` }))]}
            onChange={(value) => setGrade(value || null)}
          />
          <Picker
            label="반"
            value={room}
            options={[{ value: "", label: "반 미정" }, ...(room && !classes.includes(room) ? [{ value: room, label: `${room} (앱에 없음)` }] : []), ...classes.map((value) => ({ value, label: value }))]}
            onChange={setRoom}
          />
        </div>
        <Field label="동의서에 서명한 날짜" type="date" max={todayInKorea()} value={signed} onChange={(event) => setSigned(event.target.value)} />
        {keys.map((key) => (
          <Detail key={key} label={nameOf(fields, key)} dated={DATES.includes(key)} value={details[key] ?? ""} onChange={(value) => setDetails({ ...details, [key]: value })} />
        ))}
        <Button tone="text" className="-ml-3 text-danger hover:bg-paper" onClick={onRemove}>
          명단에서 제외
        </Button>
        <Actions>
          <Button tone="plain" onClick={onClose}>
            취소
          </Button>
          <Button type="submit">수정 완료</Button>
        </Actions>
      </form>
    </Dialog>
  );
}

/** 파일에 '3/2'처럼 적혀 달력으로 고칠 수 없는 날짜는 글로 보여 준다. */
function Detail({ label, dated, value, onChange }: { label: string; dated: boolean; value: string; onChange: (value: string) => void }) {
  const [calendar] = useState(dated && (value === "" || ISO.test(value)));
  return calendar ? (
    <Field label={label} type="date" max={todayInKorea()} value={value} onChange={(event) => onChange(event.target.value)} />
  ) : (
    <Field label={label} autoComplete="off" maxLength={500} placeholder={dated ? "예: 2017-03-02" : undefined} value={value} onChange={(event) => onChange(event.target.value)} />
  );
}
