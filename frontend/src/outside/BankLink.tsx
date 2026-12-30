import { type ReactNode, useState } from "react";
import { type Church, post } from "../api";
import { Icon } from "../icons";
import { Confirm, Problem, useAttempt } from "../ui";
import { CopyRow, Next, Sheet } from "./parts";

const DIGITS = 8;
/** 단축어 앱에 다녀오는 동안만 남긴다. 탭을 닫으면 사라진다. */
const KEY = "bank-key";
const NAME = "입금 알림 휴대폰";

/** 은행 알림이 오는 휴대폰에서 여는 화면. 연결 코드를 열쇠로 바꾸고, 단축어에 넣을 값을 그 휴대폰에서만 보여 준다. */
export function BankLink({ church }: { church: Church }) {
  const [key, setKey] = useState(() => sessionStorage.getItem(KEY));
  const keep = (found: string | null) => {
    if (found) sessionStorage.setItem(KEY, found);
    else sessionStorage.removeItem(KEY);
    setKey(found);
    scrollTo(0, 0);
  };
  return key ? <Shortcuts church={church} bearer={`Bearer ${key}`} onDone={() => keep(null)} /> : <EnterCode church={church} onLinked={keep} />;
}

function EnterCode({ church, onLinked }: { church: Church; onLinked: (key: string) => void }) {
  const [code, setCode] = useState("");
  const { busy, problem, submit } = useAttempt();
  return (
    <form onSubmit={submit(async () => onLinked((await post<{ key: string }>("/bank/link", { code })).key))}>
      <Sheet
        church={church}
        name={NAME}
        title="연결 코드를 적어 주세요"
        note="관리자 선생님의 '입금 알림' 화면에 나온 여덟 자리 숫자입니다."
        action={<Next disabled={busy || code.length < DIGITS}>휴대폰 연결</Next>}
      >
        <input
          aria-label="연결 코드 여덟 자리"
          inputMode="numeric"
          autoComplete="off"
          className="field min-h-18 rounded-2xl text-center text-3xl font-bold tracking-[0.14em] tabular-nums"
          value={code}
          onChange={(event) => setCode(event.target.value.replace(/\D/g, "").slice(0, DIGITS))}
        />
        <Problem>{problem}</Problem>
        <p className="mt-6 text-soft">교회 계좌의 입금 알림이 오는 휴대폰에서 열어 주세요. 은행 비밀번호는 묻지 않습니다.</p>
      </Sheet>
    </form>
  );
}

function Shortcuts({ church, bearer, onDone }: { church: Church; bearer: string; onDone: () => void }) {
  const [ending, setEnding] = useState(false);
  const server = `${location.origin}/api/bank`;
  const key = (
    <>
      <CopyRow label="헤더의 키" value="Authorization" what="헤더의 키를" />
      <CopyRow label="헤더의 값" value={bearer} what="헤더의 값을" />
    </>
  );
  return (
    <Sheet
      church={church}
      name={NAME}
      title="연결했습니다. 단축어 두 개를 만들어 주세요"
      note="아이폰의 '단축어' 앱에서 만듭니다. 아래 값은 이 화면에서만 볼 수 있으니 다 옮긴 뒤 닫아 주세요."
      action={
        <Next type="button" icon="check" onClick={() => setEnding(true)}>
          단축어 추가 완료
        </Next>
      }
    >
      <Recipe title="1. 입금 알림 전달" values={<><CopyRow label="URL" value={`${server}/alerts`} what="주소를" />{key}<CopyRow label="본문의 첫째 키" value="text" what="키를" /><CopyRow label="본문의 둘째 키" value="received_at" what="키를" /></>}>
        <li>단축어를 새로 만들고, 동작 검색에서 '자동화'의 '알림'을 추가합니다. 앱은 입금 알림이 오는 은행 앱을 선택합니다.</li>
        <li>'날짜 포맷 지정'을 추가합니다. 날짜는 '알림'의 '날짜', 형식은 'ISO 8601'로 정하고 시간 포함을 켭니다.</li>
        <li>'URL 콘텐츠 가져오기'를 추가하고 URL을 붙여 넣습니다. '더 보기'에서 메소드는 'POST', 본문 요청은 'JSON'입니다.</li>
        <li>헤더를 하나 추가하고 키와 값을 붙여 넣습니다.</li>
        <li>본문에 텍스트 필드 두 개를 추가합니다. 'text'의 값에는 '알림'의 '제목'과 '본문'을 나란히 넣습니다. 'received_at'의 값에는 '포맷 지정된 날짜'를 넣습니다.</li>
      </Recipe>
      <Recipe title="2. 하루 한 번 연결 신호" values={<><CopyRow label="URL" value={`${server}/signal`} what="주소를" />{key}</>}>
        <li>단축어를 하나 더 만들고, '자동화'의 '특정 시간'을 매일로 정합니다.</li>
        <li>'URL 콘텐츠 가져오기'를 추가하고 URL을 붙여 넣습니다. 메소드는 'POST'이고, 헤더는 위와 같습니다. 본문은 비워 둡니다.</li>
        <li>재생을 한 번 눌러 봅니다. 관리자 선생님의 화면에 마지막 신호 시각이 나오면 성공입니다.</li>
      </Recipe>
      <p className="mt-6 text-soft">
        두 단축어 모두 확인을 묻지 않고, 휴대폰이 잠겨 있을 때도 실행되도록 설정해야 합니다. 메뉴 이름은 iOS 버전에 따라 다를 수 있습니다. 실제 은행 앱과 휴대폰에서는 아직
        확인하지 않았습니다.
      </p>
      <p>
        <a
          href="https://support.apple.com/ko-kr/guide/shortcuts/apd58d46713f/ios"
          target="_blank"
          rel="noreferrer"
          className="inline-flex min-h-12 items-center gap-1 font-semibold text-button underline underline-offset-4"
        >
          애플의 단축어 안내
          <Icon name="external-link" className="size-4.5" />
        </a>
      </p>
      {ending && (
        <Confirm title="값을 모두 옮기셨나요?" action="화면 닫기" onClose={() => setEnding(false)} onConfirm={async () => onDone()}>
          <p>닫으면 헤더의 값을 다시 볼 수 없습니다. 다시 필요하면 관리자 화면에서 연결 코드를 새로 만들어야 합니다.</p>
        </Confirm>
      )}
    </Sheet>
  );
}

const Recipe = ({ title, values, children }: { title: string; values: ReactNode; children: ReactNode }) => (
  <section className="mt-8 first:mt-0">
    <h2 className="text-xl font-bold tracking-tight">{title}</h2>
    <ol className="mt-2 list-decimal space-y-2 pl-6 leading-snug marker:font-bold marker:text-button">{children}</ol>
    <div className="mt-4 divide-y divide-line overflow-hidden rounded-3xl bg-white shadow-[0_0_0_1px_var(--color-line)]">{values}</div>
  </section>
);
