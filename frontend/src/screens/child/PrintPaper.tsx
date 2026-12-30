import { createPortal } from "react-dom";
import { plainDate, todayInKorea } from "../../ui";
import { type ChildPage, formWith, textOf, valueOf } from "./form";
import { classOf } from "./student";

/** 인쇄할 때만 보이는 종이. 화면의 메뉴와 버튼은 나오지 않는다. */
export function PrintPaper({ page: { child, document: form, custom_fields } }: { page: ChildPage }) {
  return createPortal(
    <article className="paper text-[11pt] leading-normal">
      <h1 className="text-[20pt] font-bold">{child.name}</h1>
      <p className="mb-5 text-soft">
        {classOf(child)}
        {child.teachers.length > 0 && `, 담임 ${child.teachers.map((name) => `${name} 선생님`).join(", ")}`}
      </p>
      {formWith(custom_fields).map((section) => (
        <section key={section.section} className="mb-5 break-inside-avoid">
          <h2 className="border-b border-ink pb-1 text-[13pt] font-bold">{section.name}</h2>
          <dl className="grid grid-cols-[7rem_1fr]">
            {section.cells.map((cell) => (
              <div key={cell.key} className="col-span-full grid grid-cols-subgrid border-b border-line py-1">
                <dt className="text-soft">{cell.name}</dt>
                <dd>{textOf(cell, valueOf(form, cell)) || "미입력"}</dd>
              </div>
            ))}
          </dl>
        </section>
      ))}
      <h2 className="border-b border-ink pb-1 text-[13pt] font-bold">기록</h2>
      {form.records.length === 0 && <p className="py-1">기록 없음</p>}
      {form.records.map((record) => (
        <section key={record.id} className="break-inside-avoid border-b border-line py-2">
          <p>
            <b>{record.type}</b> {plainDate(record.date)}, {record.author_name} 선생님
          </p>
          <p className="whitespace-pre-line">{record.text}</p>
          {record.next && <p>다음 할 일: {record.next}</p>}
        </section>
      ))}
      <p className="mt-4 text-soft">{plainDate(todayInKorea())} 저장</p>
    </article>,
    document.body,
  );
}
