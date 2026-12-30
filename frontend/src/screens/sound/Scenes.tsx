import { post } from "../../api";
import { Icon } from "../../icons";
import { Button, Section, useAction, useToast } from "../../ui";
import type { Scene, SoundInfo } from "./sound";

/** 장면은 사람이 콘솔에서 바꾼다. 여기에서는 바꾼 사실만 표시하고 다음 장면을 알려 준다. */
export function Scenes({ sound: { scenes, scene, next_scene, can_edit }, lost, reload }: { sound: SoundInfo; lost: boolean; reload: () => Promise<void> }) {
  const toast = useToast();
  const { busy, run } = useAction();
  if (scenes.length === 0) return null;
  const mark = (to: Scene) =>
    run(async () => {
      await post("/sound/switches", { place: to.place });
      await reload();
      const before = scenes.find(({ place }) => place === scene?.place);
      toast({ text: `${to.part}, ${to.name} 장면으로 표시했습니다.`, undo: before && before.place !== to.place ? () => void mark(before) : undefined });
    });
  const now = scenes.find(({ place }) => place === scene?.place);
  return (
    <Section title="음향 장면" icon="list-checks">
      <div className="grid grid-cols-2 gap-3 phone:grid-cols-1">
        <div className="rounded-3xl bg-paper p-5 leading-snug">
          <p className="text-soft">지금 장면</p>
          <p className="text-[1.375rem] font-bold tracking-tight">{now?.name ?? "아직 표시하지 않음"}</p>
          {now && <p>{now.part}</p>}
        </div>
        <div className="flex flex-col gap-3 rounded-3xl p-5 leading-snug shadow-[0_0_0_1px_var(--color-rim),var(--shadow-lift)]">
          {next_scene ? (
            <>
              <div>
                <p className="text-soft">다음 장면</p>
                <p className="text-[1.375rem] font-bold tracking-tight">{next_scene.name}</p>
                <p>{next_scene.part}</p>
              </div>
              {can_edit && (
                <Button icon="check" className="mt-auto min-h-13 whitespace-normal" disabled={busy || lost} onClick={() => mark(next_scene)}>
                  콘솔에서 바꿨음
                </Button>
              )}
            </>
          ) : (
            <p className="my-auto font-semibold">마지막 장면입니다</p>
          )}
        </div>
      </div>
      <p className="mt-2.5 text-soft">장면은 콘솔에서 직접 바꾸고, 바꾼 뒤에 표시합니다. 앱이 콘솔의 장면을 바꾸지 않습니다.</p>
      <ol className="mt-3 divide-y divide-line border-y border-line">
        {scenes.map((each) => {
          const current = each.place === now?.place;
          return (
            <li key={each.place} aria-current={current ? "step" : undefined} className={`flex min-h-14 flex-wrap items-center gap-x-4 px-2 leading-snug ${current ? "bg-leaf" : ""}`}>
              <span className="w-6 text-right tabular-nums text-soft">{each.place}</span>
              <span className="min-w-32 flex-1 py-1.5">
                <b className="font-semibold">{each.part}</b>
                <span className="block text-soft">{each.name}</span>
              </span>
              {current ? (
                <span className="flex items-center gap-1.5 pr-3 font-semibold">
                  <Icon name="check" className="size-4.5 text-button" />
                  지금
                </span>
              ) : (
                can_edit &&
                each.place !== next_scene?.place && (
                  <Button tone="text" aria-label={`${each.part}, 지금 장면으로 표시`} disabled={busy || lost} onClick={() => mark(each)}>
                    지금 장면으로 표시
                  </Button>
                )
              )}
            </li>
          );
        })}
      </ol>
    </Section>
  );
}
