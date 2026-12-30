import { Pill } from "../../ui";

/** 맡은 반이 있는 선생님에게 자기 반을 먼저 보여 주고 '전체'로 바꾸게 한다. mine과 all은 아이의 수. */
export const ClassSwitch = ({ mine, all, everyone, onChange }: { mine: number; all: number; everyone: boolean; onChange: (everyone: boolean) => void }) =>
  mine > 0 && (
    <div role="group" aria-label="보이는 아이" className="flex gap-2">
      <Pill pressed={!everyone} onClick={() => onChange(false)}>
        내 반 {mine}
      </Pill>
      <Pill pressed={everyone} onClick={() => onChange(true)}>
        전체 {all}
      </Pill>
    </div>
  );
