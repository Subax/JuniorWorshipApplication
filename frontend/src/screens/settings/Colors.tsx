import { useState } from "react";
import { type Theme, post } from "../../api";
import { themeStyle } from "../../church";
import { Icon } from "../../icons";
import { Problem, Section, messageOf } from "../../ui";
import { useDraft, useSettings } from "./drafts";

/** 글자색을 맞출 수 있는 밝기의 색만 모았다. */
const COLORS = [
  { main: "#5BC55B", name: "연두" },
  { main: "#4DBFB0", name: "민트" },
  { main: "#3FA7D6", name: "하늘" },
  { main: "#B79CED", name: "연보라" },
  { main: "#E27595", name: "꽃분홍" },
  { main: "#F2A23A", name: "감귤" },
  { main: "#FFD24A", name: "노랑" },
];

export function Colors() {
  const { settings } = useSettings();
  const [theme, change] = useDraft("theme");
  const [problem, setProblem] = useState<string | null>(null);
  const known = COLORS.some(({ main }) => main === theme.main);

  /** 대표 색만 고르면 글자, 버튼, 바탕색은 서버가 계산한다. */
  const pick = async (main: string) => {
    setProblem(null);
    if (main === settings.values.theme.main) return change(settings.values.theme);
    try {
      change(await post<Theme>("/settings/theme/preview", { main }));
    } catch (error) {
      setProblem(messageOf(error));
    }
  };
  return (
    <div className="w-full max-w-160">
      <Section title="대표 색" icon="palette">
        <div className="grid grid-cols-[repeat(auto-fill,minmax(5rem,1fr))] gap-y-4">
          {COLORS.map(({ main, name }) => (
            <button
              key={main}
              type="button"
              aria-pressed={theme.main === main}
              className="group press grid justify-items-center gap-2 font-medium aria-pressed:font-bold"
              onClick={() => void pick(main)}
            >
              <span
                className="grid size-13 place-items-center rounded-full group-aria-pressed:shadow-[0_0_0_3px_white,0_0_0_6px_var(--color-ink)]"
                style={{ background: main }}
              >
                {theme.main === main && <Icon name="check" className="size-6" />}
              </span>
              {name}
            </button>
          ))}
          <label className="press relative grid justify-items-center gap-2 font-medium">
            <span
              className={`grid size-13 place-items-center rounded-full border border-edge ${known ? "bg-paper" : "shadow-[0_0_0_3px_white,0_0_0_6px_var(--color-ink)]"}`}
              style={known ? undefined : { background: theme.main }}
            >
              <Icon name={known ? "palette" : "check"} className="size-6" />
            </span>
            다른 색
            <input
              type="color"
              className="absolute inset-0 size-full cursor-pointer opacity-0"
              value={theme.main.toLowerCase()}
              onChange={(event) => void pick(event.target.value.toUpperCase())}
            />
          </label>
        </div>
        <Problem>{problem}</Problem>
      </Section>
      <Section title="글자와 버튼">
        <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-line p-5" style={themeStyle(theme)}>
          <span className="rounded-xl bg-main px-5 py-2.5 font-semibold text-ink">출석 체크</span>
          <span className="rounded-xl bg-button px-5 py-2.5 font-semibold text-white">저장</span>
          <span className="rounded-xl bg-paper px-5 py-2.5 text-ink">바탕색 위의 글자</span>
        </div>
        <p className="mt-3 text-soft">글자, 버튼, 바탕색은 대표 색에 맞춰 잘 보이도록 자동으로 정합니다. 기본 배경의 들판도 이 색으로 물듭니다.</p>
      </Section>
    </div>
  );
}
