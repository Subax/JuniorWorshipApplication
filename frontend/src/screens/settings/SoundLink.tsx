import type { ReactNode } from "react";
import { Icon } from "../../icons";
import { LinkButton, Section } from "../../ui";
import { Command, Studios } from "./Studios";

/** 음향 콘솔을 연결하는 순서. captions는 '방송실 맥' 화면이 따로 있는지. */
export function SoundLink({ captions }: { captions: boolean }) {
  return (
    <>
      <div className="w-full max-w-180">
        <p className="mb-5 flex items-start gap-3 rounded-2xl bg-sun p-4 leading-snug text-sun-ink">
          <Icon name="triangle-alert" className="size-5.5" />
          실제 콘솔로 확인하지 않은 기능입니다. 예배가 없는 날 음향 담당자와 함께 먼저 시험해 주세요. 연결하지 않아도 음향 장면 표시는 쓸 수 있습니다.
        </p>
        <Section title="음향 콘솔 연결 순서" icon="audio-lines">
          <ol className="divide-y divide-line border-y border-line">
            <Step number={1} title="콘솔 설정 백업" action={<LinkButton href="#/sound/setup">백업 기록</LinkButton>}>
              콘솔에서 지금 설정을 저장하고 '음향' 화면에 기록합니다. 기록이 없으면 볼륨 조절을 승인할 수 없습니다.
            </Step>
            <Step number={2} title="방송실 맥 등록" action={captions && <LinkButton href="#/connections/studio">방송실 맥</LinkButton>}>
              {captions ? "자막용으로 이미 등록했으면 그대로 씁니다." : "아래에서 방송실 맥을 추가하고 등록 번호를 발급합니다."}
            </Step>
            <Step
              number={3}
              title="Mixing Station과 콘솔 연결"
              action={
                <LinkButton href="https://mixingstation.app/ms-docs/integrations/apis" icon="external-link">
                  공식 안내
                </LinkButton>
              }
            >
              방송실 맥에서 Mixing Station 데스크톱판을 콘솔에 연결하고, 앱 전체 설정에서 OSC를 켭니다.
            </Step>
            <Step number={4} title="도우미에 주소 등록">
              방송실 맥의 '터미널' 앱에 아래 글을 붙여 넣고 Return 키를 누른 뒤, Mixing Station의 OSC 주소와 포트를 적습니다. 예: 127.0.0.1:9000
              <Command run="sound.py connect" />
            </Step>
            <Step number={5} title="음향 도우미 시작" action={<LinkButton href="#/sound">연결 확인</LinkButton>}>
              방송실 맥의 'studio' 폴더에서 'start-sound.command' 파일을 두 번 눌러 시작하고, 나온 창은 닫지 않고 둡니다. '음향' 화면에 '연결됨'이 나오면 끝입니다.
            </Step>
          </ol>
          <p className="mt-3 text-soft">
            앱은 승인한 채널의 볼륨만 바꿉니다. 전체 볼륨, 마이크 전원, 스피커 설정은 바꿀 수 없습니다. 연결을 끊으려면 방송실 맥에서 도우미를 종료합니다.
          </p>
        </Section>
      </div>
      {!captions && (
        <div className="mt-7">
          <Studios />
        </div>
      )}
    </>
  );
}

const Step = ({ number, title, action, children }: { number: number; title: string; action?: ReactNode; children: ReactNode }) => (
  <li className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3.5 leading-snug">
    <span className="grid size-9 shrink-0 place-items-center self-start rounded-full bg-leaf-deep font-semibold">{number}</span>
    <span className="min-w-56 flex-1">
      <b className="block font-semibold">{title}</b>
      <span className="text-soft">{children}</span>
    </span>
    {action}
  </li>
);
