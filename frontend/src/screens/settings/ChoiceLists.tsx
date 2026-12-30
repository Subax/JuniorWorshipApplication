import type { IconName } from "../../icons";
import { Button, Section } from "../../ui";
import { useDraft, useSettings } from "./drafts";

const MOST = 20;

/** 선생님이 고르는 목록에 이름을 더하거나 뺀다. 기록에는 이름이 그대로 저장되어 있어서, 목록에서 빼도 지난 기록은 남는다. */
export function ChoiceLists() {
  const { settings } = useSettings();
  const [lists, change] = useDraft("choices");
  return (
    <div className="w-full max-w-160">
      <Names
        title="아이 기록 종류"
        icon="notebook-pen"
        note="아이 문서에 기록을 추가할 때 고르는 종류입니다."
        example="예: 전화 통화"
        kept="일상"
        names={lists.records}
        onChange={(records) => change({ ...lists, records })}
      />
      {settings.values.modules.on.includes("events") && (
        <Names
          title="영수증 분류"
          icon="wallet"
          note="행사 영수증을 등록할 때 고르는 분류입니다. 결산도 이 분류로 모읍니다."
          example="예: 숙박비"
          kept="기타"
          names={lists.receipts}
          onChange={(receipts) => change({ ...lists, receipts })}
        />
      )}
      <p className="mt-5 text-soft">이름을 바꾸거나 삭제해도 이미 저장한 기록은 이전 이름 그대로 남습니다.</p>
    </div>
  );
}

function Names({
  title,
  icon,
  note,
  example,
  kept,
  names,
  onChange,
}: {
  title: string;
  icon: IconName;
  note: string;
  example: string;
  /** 처음에 골라져 있거나 고를 것이 없을 때 쓰는 이름. 바꾸거나 빼지 않는다. */
  kept: string;
  names: string[];
  onChange: (names: string[]) => void;
}) {
  return (
    <Section title={title} icon={icon}>
      <p className="mb-3 text-soft">{note}</p>
      <ul className="divide-y divide-line border-y border-line">
        {names.map((name, index) => (
          <li key={index} className="flex min-h-16 items-center gap-2 py-2">
            {name === kept ? (
              <>
                <span className="flex-1 px-4 font-medium">{name}</span>
                <span className="px-3 text-soft">항상 사용</span>
              </>
            ) : (
              <>
                <input
                  aria-label={`${title} ${index + 1}번째 이름`}
                  placeholder={example}
                  autoComplete="off"
                  maxLength={20}
                  className="field min-w-0 flex-1"
                  value={name}
                  onChange={(event) => onChange(names.map((each, at) => (at === index ? event.target.value : each)))}
                />
                <Button tone="text" aria-label={`${name || `${index + 1}번째 이름`} 삭제`} onClick={() => onChange(names.filter((_, at) => at !== index))}>
                  삭제
                </Button>
              </>
            )}
          </li>
        ))}
      </ul>
      {names.length < MOST && (
        <Button tone="plain" icon="plus" className="mt-4" onClick={() => onChange([...names, ""])}>
          {title.split(" ").at(-1)} 추가
        </Button>
      )}
    </Section>
  );
}
