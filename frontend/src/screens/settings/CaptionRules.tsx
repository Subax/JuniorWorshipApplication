import { Field, Section } from "../../ui";
import { Picture } from "../captions/Picture";
import { useDraft } from "./drafts";

const SAMPLE = "여기에 <자막>이 나옵니다";

/** 예배 자막의 기준. 템플릿과 글꼴은 방송실 맥의 ProPresenter에 있는 이름을 적는다. */
export function CaptionRules() {
  const [{ style }, setCaptions] = useDraft("captions");
  const change = (next: Partial<typeof style>) => setCaptions({ style: { ...style, ...next } });
  return (
    <div className="w-full max-w-160">
      <Section title="확인 기준" icon="sliders-horizontal">
        <div className="max-w-64">
          <Field
            label="긴 글의 기준 (글자 수)"
            type="number"
            inputMode="numeric"
            min={10}
            max={500}
            value={style.long_chars || ""}
            onChange={(event) => change({ long_chars: Number(event.target.value) })}
          />
        </div>
        <p className="mt-1 text-soft">자막 한 장이 이보다 길면 '확인할 곳'에 표시합니다. 10자부터 500자까지 정할 수 있습니다.</p>
      </Section>
      <Section title="예배 길이" icon="clock">
        <div className="max-w-64">
          <Field
            label="예배 시간 (분)"
            type="number"
            inputMode="numeric"
            min={10}
            max={300}
            value={style.service_minutes || ""}
            onChange={(event) => change({ service_minutes: Number(event.target.value) })}
          />
        </div>
        <p className="mt-1 text-soft">주일 오전 9시부터 예배가 끝날 때까지 방송실로 자막을 보내지 않습니다. 예배 중에 화면이 바뀌는 일을 막습니다.</p>
      </Section>
      <Section title="자막 모양" icon="captions">
        <div className="space-y-4">
          <Field
            label="템플릿 이름"
            hint="ProPresenter에서 글 파일을 가져올 때 고르는 템플릿(자막 모양)의 이름입니다. 예배 자막의 '방송실 전달'에 나옵니다."
            maxLength={40}
            value={style.template}
            onChange={(event) => change({ template: event.target.value })}
          />
          <Field
            label="글꼴 이름"
            hint="앱의 미리보기에만 적용됩니다. 이 기기에 없는 글꼴이면 기본 글꼴로 보입니다."
            maxLength={40}
            value={style.font}
            onChange={(event) => change({ font: event.target.value })}
          />
          <div className="max-w-80">
            <Picture text={SAMPLE} font={style.font} />
          </div>
        </div>
      </Section>
    </div>
  );
}
