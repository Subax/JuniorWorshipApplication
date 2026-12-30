import { Button, Field, Section, todayInKorea } from "../../ui";
import { useDraft, useSettings } from "./drafts";

export function Mottos() {
  const { settings } = useSettings();
  const [{ years }, change] = useDraft("mottos");
  const listed = Object.keys(years).sort();
  const next = `${Math.max(Number(todayInKorea().slice(0, 4)) - 1, ...listed.map(Number)) + 1}`;
  const without = (year: string) => Object.fromEntries(Object.entries(years).filter(([each]) => each !== year));
  return (
    <div className="w-full max-w-160">
      <Section title="연도별 표어" icon="flag">
        <p className="mb-4 text-soft">해당 연도가 되면 홈 화면과 시상식 배경의 표어가 저절로 바뀝니다.</p>
        <div className="space-y-4">
          {listed.map((year) => (
            <div key={year} className="flex items-end gap-2">
              <div className="flex-1">
                <Field label={`${year}년`} maxLength={60} value={years[year]!} onChange={(event) => change({ years: { ...years, [year]: event.target.value } })} />
              </div>
              {/* 이미 적용한 연도는 서버가 지우지 않으므로 새로 적던 줄만 뺀다. */}
              {!(year in settings.values.mottos.years) && (
                <Button tone="text" onClick={() => change({ years: without(year) })}>
                  삭제
                </Button>
              )}
            </div>
          ))}
        </div>
        <Button tone="plain" icon="plus" className="mt-5" onClick={() => change({ years: { ...years, [next]: "" } })}>
          {next}년 표어 추가
        </Button>
      </Section>
    </div>
  );
}
