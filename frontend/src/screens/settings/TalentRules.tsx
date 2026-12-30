import { Button, Section } from "../../ui";
import { useDraft } from "./drafts";

const MOST = 12;

export function TalentRules() {
  const [{ presets }, change] = useDraft("talents");
  const put = (at: number, next: Partial<(typeof presets)[number]>) =>
    change({ presets: presets.map((preset, index) => (index === at ? { ...preset, ...next } : preset)) });
  return (
    <div className="w-full max-w-160">
      <Section title="지급 기준" icon="gem">
        <p className="mb-4 text-soft">달란트를 지급할 때 이유와 개수를 한 번에 고를 수 있습니다.</p>
        <ul className="space-y-2">
          {presets.map((preset, index) => (
            <li key={index} className="flex flex-wrap items-center gap-2">
              <input
                aria-label="이유"
                placeholder="이유, 예: 암송"
                maxLength={40}
                className="field min-w-40 flex-1"
                value={preset.reason}
                onChange={(event) => put(index, { reason: event.target.value })}
              />
              <input
                aria-label={`${preset.reason} 개수`}
                type="number"
                inputMode="numeric"
                min={1}
                max={1000}
                className="field w-24 text-right"
                value={preset.amount || ""}
                onChange={(event) => put(index, { amount: Number(event.target.value) })}
              />
              <span>개</span>
              <Button tone="text" onClick={() => change({ presets: presets.filter((_, at) => at !== index) })}>
                삭제
              </Button>
            </li>
          ))}
        </ul>
        {presets.length < MOST && (
          <Button tone="plain" icon="plus" className="mt-4" onClick={() => change({ presets: [...presets, { reason: "", amount: 1 }] })}>
            기준 추가
          </Button>
        )}
      </Section>
    </div>
  );
}
