import { useState } from "react";
import { type Church, type Me, call, post } from "../../api";
import { TEXT_SIZES, applyTextSize, textSize } from "../../screen";
import { Button, Choices, Field, Loaded, Section, useAction, useLoad } from "../../ui";

/** 로그인한 사람 자신에게만 해당하는 설정. */
export function MySettingsScreen({
  church,
  me,
  kakaoResult = "",
  onLogout,
}: {
  church: Church;
  me: Me;
  kakaoResult?: string;
  onLogout: () => void;
}) {
  const [size, setSize] = useState(textSize);
  const { busy, run } = useAction();
  return (
    <div className="mx-auto w-full max-w-160">
      <Section title="글자 크기" icon="a-large-small">
        <Choices
          label="이 기기에만 적용됩니다."
          options={TEXT_SIZES.map(({ px, label }) => ({ value: px, label }))}
          value={size}
          onChange={(px) => {
            applyTextSize(px);
            setSize(px);
          }}
        />
      </Section>
      <MyAlerts />
      {church.kakao_login && <KakaoLink result={kakaoResult} />}
      <Section title="로그인" icon="user-round">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p>
            <b>{me.name}</b> 선생님으로 로그인했습니다.
          </p>
          <Button
            tone="plain"
            icon="power"
            disabled={busy}
            onClick={() =>
              run(async () => {
                await post("/logout");
                onLogout();
              })
            }
          >
            로그아웃
          </Button>
        </div>
      </Section>
    </div>
  );
}

const KAKAO_RESULTS: Record<string, string> = {
  "kakao-taken": "이미 다른 선생님과 연결된 카카오 계정입니다.",
  "kakao-failed": "카카오 연결을 마치지 못했습니다. 다시 시도해 주세요.",
};

function KakaoLink({ result }: { result: string }) {
  const [load, reload] = useLoad<{ linked: boolean }>("/me/kakao");
  const { busy, run } = useAction();
  return (
    <Section title="카카오 로그인" icon="message-circle">
      <Loaded load={load} retry={reload}>
        {({ linked }) => (
          <>
            {!linked && KAKAO_RESULTS[result] && (
              <p role="alert" className="mb-3 font-semibold text-danger">
                {KAKAO_RESULTS[result]}
              </p>
            )}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p>{linked ? "카카오와 연결되었습니다." : "연결하면 비밀번호 없이 카카오로 로그인할 수 있습니다."}</p>
              <Button
                tone="plain"
                icon={linked ? "unplug" : "link"}
                disabled={busy}
                onClick={() =>
                  run(async () => {
                    if (linked) {
                      await call("DELETE", "/me/kakao");
                      await reload();
                    } else {
                      location.assign((await post<{ url: string }>("/me/kakao")).url);
                    }
                  })
                }
              >
                {linked ? "연결 해제" : "카카오 연결"}
              </Button>
            </div>
          </>
        )}
      </Loaded>
    </Section>
  );
}

function MyAlerts() {
  const [load, reload] = useLoad<{ phone: string | null }>("/me/alerts");
  const [phone, setPhone] = useState("");
  const { busy, run } = useAction();
  const save = (value: string | null) =>
    run(async () => {
      await call("PUT", "/me/alerts", { phone: value });
      await reload();
    });
  return (
    <Section title="카톡 알림" icon="bell">
      <Loaded load={load} retry={reload}>
        {(mine) =>
          mine.phone ? (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p>
                <b className="tabular-nums">{mine.phone}</b> 번호로 순서를 알려 드립니다.
              </p>
              <Button tone="plain" disabled={busy} onClick={() => save(null)}>
                알림 해제
              </Button>
            </div>
          ) : (
            <form
              className="card space-y-4 p-6 phone:p-5"
              onSubmit={(event) => {
                event.preventDefault();
                void save(phone.replace(/\D/g, ""));
              }}
            >
              <Field
                label="내 휴대폰 번호"
                hint="알림 발송을 위해 이름과 번호를 발송 업체(솔라피)와 카카오에 전달합니다."
                type="tel"
                autoComplete="tel"
                required
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
              />
              <Button type="submit" icon="bell" disabled={busy}>
                동의와 알림 신청
              </Button>
            </form>
          )
        }
      </Loaded>
    </Section>
  );
}
