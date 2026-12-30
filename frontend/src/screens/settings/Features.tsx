import { READY_MODULES, placeText } from "../../menu";
import { Section } from "../../ui";
import { useDraft, useSettings } from "./drafts";

/** at은 켠 뒤에 여는 화면의 주소. */
const MODULES: Record<string, { name: string; note: string; at: string }> = {
  discussion: { name: "토론", note: "질문 한 가지에 의견을 모으고 해 볼 일을 정합니다.", at: "discussions" },
  orders: { name: "신청과 입금", note: "QT책 신청을 받고 입금을 확인합니다.", at: "orders" },
  events: { name: "행사 신청", note: "캠프 신청, 식사 인원, 방 배정, 공지, 결산, 후기를 한곳에서 관리합니다.", at: "events" },
  wiki: { name: "주니어 위키", note: "끝난 행사와 배운 점을 정리하고 다시 찾습니다.", at: "wiki" },
  drive: { name: "구글 드라이브", note: "교회 드라이브의 파일을 '문서' 메뉴에서 바로 엽니다.", at: "drive" },
  captions: { name: "예배 자막", note: "가사와 말씀 자막을 준비합니다.", at: "captions" },
  sound: { name: "음향 도우미", note: "예배 순서에 맞는 음향을 제안합니다.", at: "sound" },
  care: { name: "결석 돌봄", note: "연속 결석과 생일을 담임에게 알려 드립니다.", at: "care" },
  roster: { name: "선생님 일정과 대타", note: "못 오는 날에 대신할 선생님을 찾습니다.", at: "cover" },
  safety: { name: "안전 카드", note: "알레르기와 비상 연락처를 한곳에서 봅니다.", at: "safety" },
  lesson: { name: "공과 나눔지", note: "학년별 나눔 질문을 준비합니다.", at: "lesson" },
  weekly: { name: "주간 요약", note: "출석, 새 친구, 돌봄 현황을 한 장으로 정리합니다.", at: "weekly" },
};

/** 화면이 준비된 기능만 켤 수 있다. 끄면 메뉴에서 사라지고 기록은 남는다. */
export function Features() {
  const { settings } = useSettings();
  const [{ on }, change] = useDraft("modules");
  const known = settings.modules.filter((key) => key in MODULES);
  const ready = known.filter((key) => READY_MODULES.includes(key) || on.includes(key));
  const later = known.filter((key) => !ready.includes(key));
  return (
    <div className="w-full max-w-184">
      <Section title="추가 기능" icon="sliders-horizontal">
        <p className="mb-3 text-soft">필요한 기능만 켭니다. 끄면 메뉴에서 사라지고 기록은 남습니다. 출석, 달란트, 아이 문서는 언제나 쓸 수 있습니다.</p>
        {ready.length === 0 ? (
          <p className="border-y border-line py-5 text-soft">지금 켤 수 있는 추가 기능이 없습니다. 업데이트로 새 기능이 나오면 여기에서 켭니다.</p>
        ) : (
          <ul className="divide-y divide-line border-y border-line">
            {ready.map((key) => (
              <li key={key}>
                <label className="flex min-h-15 items-center gap-3 py-2 leading-snug">
                  <input
                    type="checkbox"
                    className="size-6 shrink-0 accent-button"
                    checked={on.includes(key)}
                    onChange={(event) => change({ on: event.target.checked ? [...on, key].sort() : on.filter((other) => other !== key) })}
                  />
                  <Name {...MODULES[key]!} where={placeText(MODULES[key]!.at)} />
                </label>
              </li>
            ))}
          </ul>
        )}
      </Section>
      {later.length > 0 && (
        <Section title="준비 중인 기능">
          <ul className="grid grid-cols-2 gap-x-6 gap-y-3 phone:grid-cols-1">
            {later.map((key) => (
              <li key={key} className="leading-snug">
                <Name {...MODULES[key]!} />
              </li>
            ))}
          </ul>
        </Section>
      )}
    </div>
  );
}

const Name = ({ name, note, where }: { name: string; note: string; where?: string }) => (
  <span>
    <b className="font-semibold">{name}</b>
    <span className="block text-soft">{note}</span>
    {where && <span className="block text-soft">켜면 {where}에 나옵니다.</span>}
  </span>
);
