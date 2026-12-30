import { Field, Section } from "../../ui";
import { type Values, useDraft } from "./drafts";

type Faces = Values["faces"];

const RATIOS: { key: keyof Omit<Faces, "template_days">; label: string; hint: string }[] = [
  { key: "auto", label: "자동 분류 기준", hint: "이보다 더 닮으면 이름을 자동으로 붙입니다. 높이면 틀린 이름이 줄고, 확인할 사진이 늘어납니다." },
  { key: "ask", label: "확인 요청 기준", hint: "이보다 더 닮으면 선생님에게 이름을 물어봅니다. 자동 분류 기준보다 낮아야 합니다." },
  { key: "margin", label: "닮은 아이와의 차이", hint: "두 아이가 이 차이보다 비슷하게 닮았으면 자동으로 붙이지 않고 물어봅니다." },
  { key: "near", label: "태블릿에서 필요한 얼굴 너비", hint: "화면 너비에 대한 비율입니다. 높이면 태블릿에 더 가까이 와야 합니다." },
];
/** 0.363을 36.3으로 보여 줄 때 생기는 소수 오차를 없앤다. */
const percent = (value: number) => Math.round(value * 1000) / 10;

export function FaceRules() {
  const [faces, change] = useDraft("faces");
  return (
    <div className="w-full max-w-160">
      <Section title="얼굴 인식 기준" icon="scan-face">
        <p className="mb-4 text-soft">처음 설정 그대로도 잘 동작합니다. 틀린 이름이 자주 붙을 때만 조금씩 바꿔 주세요.</p>
        <div className="space-y-5">
          {RATIOS.map(({ key, label, hint }) => (
            <Field
              key={key}
              label={`${label} (%)`}
              hint={hint}
              type="number"
              inputMode="decimal"
              min={0}
              max={100}
              step={0.1}
              value={percent(faces[key])}
              onChange={(event) => change({ ...faces, [key]: Math.round(Number(event.target.value) * 10) / 1000 })}
            />
          ))}
          <Field
            label="얼굴 정보를 보관하는 날 수"
            hint="등록한 날부터 이 기간이 지나면 자동으로 삭제합니다."
            type="number"
            inputMode="numeric"
            min={1}
            max={365}
            value={faces.template_days || ""}
            onChange={(event) => change({ ...faces, template_days: Number(event.target.value) })}
          />
        </div>
      </Section>
    </div>
  );
}
