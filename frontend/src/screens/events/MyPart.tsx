import { useState } from "react";
import { call } from "../../api";
import { Icon } from "../../icons";
import { type Meal, MealPicker, mealsText } from "../../meals";
import { Button, Loaded, useAction, useLoad, useToast } from "../../ui";

interface Part {
  joins: boolean;
  chosen: number[];
  meals: Meal[];
}

/** 내 참석. 한 번 누르면 모든 식사로 참석하고, 먹지 않는 식사만 다시 누른다. main이면 이 화면의 가장 중요한 버튼이다. */
export function MyPart({ eventId, main = false, onChanged }: { eventId: number; main?: boolean; onChanged?: () => Promise<void> }) {
  const path = `/events/${eventId}/me`;
  const [load, reload] = useLoad<Part>(path);
  const [changing, setChanging] = useState(false);
  const { busy, run } = useAction();
  const toast = useToast();
  /** null이면 참석하지 않는다. */
  const save = (meals: number[] | null) => (meals ? call("PUT", path, { meals }) : call("DELETE", path));
  const change = (next: number[] | null, before: number[] | null, text?: string) =>
    run(async () => {
      await save(next);
      await Promise.all([reload(), onChanged?.()]);
      if (text) toast({ text, undo: () => void change(before, next) });
    });
  return (
    <Loaded load={load} retry={reload}>
      {({ joins, chosen, meals }) =>
        joins ? (
          <div className="rounded-2xl p-5 inset-ring inset-ring-line">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
              <p className="flex min-w-52 flex-1 items-center gap-3 leading-snug">
                <Icon name="circle-check" className="size-7 text-button" />
                <span>
                  <b className="block text-lg font-semibold">함께합니다</b>
                  {meals.length > 0 && <span className="text-soft">{mealsText(meals, chosen)}</span>}
                </span>
              </p>
              <span className="flex flex-wrap gap-2">
                {meals.length > 0 && (
                  <Button tone="plain" aria-expanded={changing} onClick={() => setChanging(!changing)}>
                    {changing ? "접기" : "식사 선택"}
                  </Button>
                )}
                <Button tone="text" disabled={busy} onClick={() => change(null, chosen, "참석을 취소했습니다.")}>
                  참석 취소
                </Button>
              </span>
            </div>
            {changing && (
              <div className="mt-4 border-t border-line pt-4">
                <MealPicker meals={meals} chosen={chosen} disabled={busy} onChange={(next) => void change(next, chosen)} />
              </div>
            )}
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-x-4 gap-y-3 rounded-2xl bg-paper p-5">
            <p className="min-w-52 flex-1 leading-snug">
              <b className="block text-lg font-semibold">이 행사에 함께하시나요?</b>
              <span className="text-soft">{meals.length > 0 ? "누르면 모든 식사가 신청됩니다. 먹지 않는 식사는 그다음에 고릅니다." : "누르면 함께하는 선생님에 이름이 올라갑니다."}</span>
            </p>
            <Button tone={main ? "solid" : "plain"} icon="hand-heart" className="phone:w-full" disabled={busy} onClick={() => change(meals.map(({ id }) => id), null, "참석으로 기록했습니다. 감사합니다.")}>
              참석
            </Button>
          </div>
        )
      }
    </Loaded>
  );
}
