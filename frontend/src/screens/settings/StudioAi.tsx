import { useState } from "react";
import { call } from "../../api";
import { Icon } from "../../icons";
import { Actions, Button, Dialog, Section, useAction, useToast } from "../../ui";
import { useSettings } from "./drafts";

const SENT = ["AI 앱에 넣은 원고와 가사", "찬양 제목과 예배 순서", "자막의 확인할 곳과 전달 결과"];

/** 방송실 맥의 AI 앱이 자막 도구를 쓸 수 있는지. 원고가 교회 밖으로 나가므로 켜기 전에 한 번 확인한다. */
export function StudioAi() {
  const { settings, refresh } = useSettings();
  const { on } = settings.values.studio_ai;
  const [asking, setAsking] = useState(false);
  const toast = useToast();
  const { busy, run } = useAction();
  const save = async (next: boolean) => {
    await call("PUT", "/settings/studio_ai", { on: next });
    await refresh();
  };
  return (
    <div className="mt-7 w-full max-w-180">
      <Section title="방송실 AI 도구" icon="sparkles">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-3 border-t border-line py-4 leading-snug">
          <span className="min-w-56 flex-1">
            <b className="flex items-center gap-1.5 font-semibold">
              <Icon name={on ? "circle-check" : "circle-dashed"} className={`size-5 ${on ? "text-button" : "text-soft"}`} />
              {on ? "사용 중" : "사용 안 함"}
            </b>
            <span className="mt-1 block text-soft">
              {on
                ? "방송실 맥의 AI 앱에 넣은 원고가 그 AI 앱의 회사로 전송됩니다."
                : "방송실 맥의 AI 앱으로 자막 초안을 준비하는 기능입니다. 켜지 않아도 자막 전달은 그대로 동작합니다."}
            </span>
          </span>
          {on ? (
            <Button
              tone="plain"
              icon="power"
              disabled={busy}
              onClick={() =>
                run(async () => {
                  await save(false);
                  toast({ text: "방송실 AI 도구를 껐습니다.", undo: () => void run(() => save(true)) });
                })
              }
            >
              사용 중지
            </Button>
          ) : (
            <Button tone="plain" icon="power" onClick={() => setAsking(true)}>
              사용 시작
            </Button>
          )}
        </div>
      </Section>
      {asking && (
        <Dialog title="방송실 AI 도구를 켜기 전에 확인해 주세요" onClose={() => setAsking(false)}>
          <p>아래 자료가 방송실 맥에서 쓰는 AI 앱의 회사(예: Claude를 만드는 앤트로픽)로 전송됩니다.</p>
          <ul className="mt-3 space-y-1.5 leading-snug">
            {SENT.map((each) => (
              <li key={each} className="flex items-start gap-2">
                <Icon name="check" className="mt-0.5 size-5 text-button" />
                {each}
              </li>
            ))}
          </ul>
          <p className="mt-3">교회가 허용한 외부 전송(카카오, 솔라피, 구글)에 없는 회사입니다. 책임자의 승인을 받은 뒤 켜 주세요.</p>
          <p className="mt-3 text-soft">원고에 아이 이름을 넣지 마세요. 받은 글을 보관하는 기간은 그 회사의 약관을 따릅니다.</p>
          <Actions>
            <Button tone="plain" onClick={() => setAsking(false)}>
              취소
            </Button>
            <Button
              disabled={busy}
              onClick={() =>
                run(async () => {
                  await save(true);
                  setAsking(false);
                  toast({ text: "방송실 AI 도구를 켰습니다." });
                })
              }
            >
              확인하고 사용
            </Button>
          </Actions>
        </Dialog>
      )}
    </div>
  );
}
