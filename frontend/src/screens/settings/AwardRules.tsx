import type { Award } from "../../api";
import { Button, Section } from "../../ui";
import { useDraft } from "./drafts";

const MOST = 12;
const RULES: Record<Award["rule"], string> = {
  perfect: "그달의 주일에 모두 온 아이가 후보입니다.",
  on_time: "매주 예배 시작 전에 온 아이가 후보입니다.",
  attitude: "예배 태도 점수가 높은 아이가 후보입니다.",
  choice: "모든 아이 중에서 직접 고릅니다.",
};

export function AwardRules() {
  const [{ kinds }, change] = useDraft("awards");
  const put = (id: string, next: Partial<Award>) => change({ kinds: kinds.map((kind) => (kind.id === id ? { ...kind, ...next } : kind)) });
  return (
    <div className="w-full max-w-160">
      <Section title="시상 종류" icon="award">
        <ul className="divide-y divide-line border-y border-line">
          {kinds.map((kind) => (
            <li key={kind.id} className="py-3">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <input
                  aria-label="상 이름"
                  placeholder="상 이름"
                  maxLength={40}
                  className="field min-w-44 flex-1"
                  value={kind.name}
                  onChange={(event) => put(kind.id, { name: event.target.value })}
                />
                <label className="flex min-h-11 items-center gap-2 font-medium">
                  <input
                    type="checkbox"
                    className="size-6 accent-button"
                    checked={kind.used}
                    onChange={(event) => put(kind.id, { used: event.target.checked })}
                  />
                  사용
                </label>
                {/* 출석 기록으로 후보를 모으는 상은 지우지 않고 사용만 끈다. */}
                {kind.rule === "choice" && (
                  <Button tone="text" onClick={() => change({ kinds: kinds.filter((other) => other !== kind) })}>
                    삭제
                  </Button>
                )}
              </div>
              <p className="mt-1 text-soft">{RULES[kind.rule]}</p>
            </li>
          ))}
        </ul>
        {kinds.length < MOST && (
          <Button
            tone="plain"
            icon="plus"
            className="mt-4"
            onClick={() => change({ kinds: [...kinds, { id: `award-${Date.now().toString(36)}`, name: "", rule: "choice", used: true }] })}
          >
            상 추가
          </Button>
        )}
      </Section>
    </div>
  );
}
