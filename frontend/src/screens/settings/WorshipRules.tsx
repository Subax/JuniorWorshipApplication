import { Field, Picker, Section } from "../../ui";
import { useDraft } from "./drafts";

const range = (from: number, to: number) => Array.from({ length: to - from + 1 }, (_, n) => from + n);

/** care는 결석 돌봄 기능을 켰는지. */
export function WorshipRules({ care }: { care: boolean }) {
  const [worship, setWorship] = useDraft("worship");
  const [grades, setGrades] = useDraft("grades");
  const [absence, setAbsence] = useDraft("absence");
  const gradeOptions = (from: number, to: number) => range(from, to).map((value) => ({ value, label: `${value}학년` }));
  return (
    <div className="w-full max-w-160">
      <Section title="예배 시각" icon="clock">
        <div className="max-w-64">
          <Field
            label="시작하는 시각"
            type="time"
            value={worship.starts_at.slice(0, 5)}
            onChange={(event) => event.target.value && setWorship({ starts_at: `${event.target.value}:00` })}
          />
        </div>
        <p className="mt-1 text-soft">태블릿에서 이 시각이 지난 뒤 출석하면 지각으로 기록합니다.</p>
      </Section>
      <Section title="학년 범위" icon="users-round">
        <div className="grid max-w-96 grid-cols-2 gap-3">
          <Picker label="가장 낮은 학년" options={gradeOptions(1, grades.max)} value={grades.min} onChange={(min) => setGrades({ ...grades, min })} />
          <Picker label="가장 높은 학년" options={gradeOptions(grades.min, 12)} value={grades.max} onChange={(max) => setGrades({ ...grades, max })} />
        </div>
        <p className="mt-1 text-soft">범위 밖의 학년은 출석부와 태블릿에 나오지 않습니다.</p>
      </Section>
      <Section title="결석 알림" icon="bell">
        <div className="max-w-64">
          <Picker
            label="연속으로 결석한 주"
            options={range(1, 12).map((value) => ({ value, label: `${value}주` }))}
            value={absence.weeks}
            onChange={(weeks) => setAbsence({ weeks })}
          />
        </div>
        <p className="mt-1 text-soft">
          {care
            ? "이만큼 연속으로 결석한 아이를 담임의 할 일과 '아이들, 결석 돌봄' 화면에 알려 드립니다. 미입력은 결석으로 세지 않습니다."
            : "지금은 결석 돌봄 기능이 꺼져 있습니다. '기능과 연결, 기능'에서 켜면 이 기준으로 담임에게 알려 드립니다."}
        </p>
      </Section>
    </div>
  );
}
