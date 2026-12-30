import { Button, Section } from "../../ui";
import { useDraft } from "./drafts";

const MOST = 12;
const MOST_AMOUNTS = 8;

export function TalentRules() {
  const [{ presets, amounts }, change] = useDraft("talents");
  const put = (at: number, next: Partial<(typeof presets)[number]>) =>
    change({ amounts, presets: presets.map((preset, index) => (index === at ? { ...preset, ...next } : preset)) });
  const setAmounts = (next: number[]) => change({ presets, amounts: next });
  return (
    <div className="w-full max-w-160">
      <Section title="개수 버튼" icon="gem">
        <p className="mb-4 text-soft">달란트를 줄 때와 쓸 때 바로 누르는 개수입니다. 다른 개수는 화면에서 직접 입력합니다.</p>
        <ul className="grid grid-cols-[repeat(auto-fill,minmax(11rem,1fr))] gap-x-4 gap-y-2">
          {amounts.map((amount, index) => (
            <li key={index} className="flex items-center gap-2">
              <input
                aria-label={`${index + 1}번째 버튼의 개수`}
                type="number"
                inputMode="numeric"
                min={1}
                max={1000}
                className="field min-w-0 flex-1 text-right"
                value={amount || ""}
                onChange={(event) => setAmounts(amounts.map((each, at) => (at === index ? Number(event.target.value) : each)))}
              />
              <span>개</span>
              {amounts.length > 1 && (
                <Button tone="text" onClick={() => setAmounts(amounts.filter((_, at) => at !== index))}>
                  삭제
                </Button>
              )}
            </li>
          ))}
        </ul>
        {amounts.length < MOST_AMOUNTS && (
          <Button tone="plain" icon="plus" className="mt-4" onClick={() => setAmounts([...amounts, 0])}>
            버튼 추가
          </Button>
        )}
      </Section>
      <Section title="자주 쓰는 이유" icon="list-checks">
        <p className="mb-4 text-soft">달란트를 줄 때 이유와 개수를 한 번에 고를 수 있습니다.</p>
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
              <Button tone="text" onClick={() => change({ amounts, presets: presets.filter((_, at) => at !== index) })}>
                삭제
              </Button>
            </li>
          ))}
        </ul>
        {presets.length < MOST && (
          <Button tone="plain" icon="plus" className="mt-4" onClick={() => change({ amounts, presets: [...presets, { reason: "", amount: amounts[0] ?? 1 }] })}>
            이유 추가
          </Button>
        )}
      </Section>
    </div>
  );
}
