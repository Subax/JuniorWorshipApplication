import { useState } from "react";
import { type Church, type Me, call, post } from "../../api";
import { TEXT_SIZES, saveTextSize, textSize } from "../../screen";
import { LogoutConfirm, useWaiting } from "../../waiting";
import { NewPasswordField } from "../password";
import { Actions, Button, Choices, Dialog, Field, LinkButton, Loaded, MobileField, Problem, Section, dashed, useAction, useAttempt, useLoad, useToast } from "../../ui";
import { MyDevicesSection } from "./devices";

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
  const [size, setSize] = useState(() => TEXT_SIZES.find((each) => each.px === textSize())?.size ?? null);
  const [changing, setChanging] = useState(false);
  const [asking, setAsking] = useState(false);
  const { kept, forget } = useWaiting();
  const { busy, run } = useAction();
  const logout = async () => {
    await post("/logout");
    forget();
    onLogout();
  };
  return (
    <div className="w-full max-w-160">
      <Section title="글자 크기" icon="a-large-small">
        <Choices
          label="다른 기기에서 로그인해도 같은 크기로 보입니다."
          options={TEXT_SIZES.map((each) => ({ value: each.size, label: each.label }))}
          value={size}
          onChange={(next) => {
            setSize(next);
            void run(async () => {
              await saveTextSize(next);
            });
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
          <div className="flex flex-wrap gap-2">
            <Button tone="plain" icon="key-round" onClick={() => setChanging(true)}>
              비밀번호 변경
            </Button>
            <Button
              tone="plain"
              icon="power"
              disabled={busy}
              onClick={() => (kept.length > 0 ? setAsking(true) : void run(logout))}
            >
              로그아웃
            </Button>
          </div>
        </div>
      </Section>
      <MyDevicesSection onLogout={onLogout} />
      <Section title="처음 사용 안내" icon="footprints">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p>글자 크기를 고르고 가상 아이로 출석을 연습합니다.</p>
          <LinkButton href="#/start">안내 다시 보기</LinkButton>
        </div>
      </Section>
      {asking && <LogoutConfirm count={kept.length} onLogout={logout} onClose={() => setAsking(false)} />}
      {changing && (
        <Dialog title="비밀번호 변경" onClose={() => setChanging(false)}>
          <ChangePassword onClose={() => setChanging(false)} />
        </Dialog>
      )}
    </div>
  );
}

function ChangePassword({ onClose }: { onClose: () => void }) {
  const [current, setCurrent] = useState("");
  const [password, setPassword] = useState("");
  const { busy, problem, submit } = useAttempt();
  const [done, setDone] = useState(false);
  if (done)
    return (
      <>
        <p role="status">비밀번호를 변경했습니다. 다른 기기에서는 다시 로그인해야 합니다.</p>
        <Actions>
          <Button onClick={onClose}>확인</Button>
        </Actions>
      </>
    );
  return (
    <form
      className="space-y-4"
      onSubmit={submit(async () => {
        await call("PUT", "/me/password", { current, password });
        setDone(true);
      })}
    >
      <Field
        label="지금 비밀번호"
        type="password"
        autoComplete="current-password"
        required
        value={current}
        onChange={(event) => setCurrent(event.target.value)}
      />
      <NewPasswordField value={password} onChange={setPassword} />
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" disabled={busy}>
          변경
        </Button>
      </Actions>
    </form>
  );
}

const KAKAO_RESULTS: Record<string, string> = {
  "kakao-taken": "이미 다른 선생님과 연결된 카카오 계정입니다.",
  "kakao-failed": "카카오 연결을 마치지 못했습니다. 다시 시도해 주세요.",
};

function KakaoLink({ result }: { result: string }) {
  const [load, reload] = useLoad<{ linked: boolean }>("/me/kakao");
  const { busy, run } = useAction();
  const [linking, setLinking] = useState(false);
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
                  linked
                    ? run(async () => {
                        await call("DELETE", "/me/kakao");
                        await reload();
                      })
                    : setLinking(true)
                }
              >
                {linked ? "연결 해제" : "카카오 연결"}
              </Button>
            </div>
          </>
        )}
      </Loaded>
      {linking && (
        <Dialog title="카카오 연결" onClose={() => setLinking(false)}>
          <LinkWithPassword onClose={() => setLinking(false)} />
        </Dialog>
      )}
    </Section>
  );
}

function LinkWithPassword({ onClose }: { onClose: () => void }) {
  const [password, setPassword] = useState("");
  const { busy, problem, submit } = useAttempt();
  return (
    <form
      className="space-y-4"
      onSubmit={submit(async () => {
        location.assign((await post<{ url: string }>("/me/kakao", { password })).url);
      })}
    >
      <Field
        label="지금 비밀번호"
        hint="본인인지 확인한 뒤 카카오 화면으로 이동합니다."
        type="password"
        autoComplete="current-password"
        required
        value={password}
        onChange={(event) => setPassword(event.target.value)}
      />
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" icon="link" disabled={busy}>
          카카오 연결
        </Button>
      </Actions>
    </form>
  );
}

function MyAlerts() {
  const [load, reload] = useLoad<{ phone: string | null; allowed: boolean }>("/me/alerts");
  const { busy, run } = useAction();
  const toast = useToast();
  return (
    <Section title="카톡 알림" icon="bell">
      <Loaded load={load} retry={reload}>
        {({ phone, allowed }) =>
          phone && allowed ? (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p>
                <b className="tabular-nums">{dashed(phone)}</b> 번호로 순서를 알려 드립니다.
              </p>
              <Button
                tone="plain"
                disabled={busy}
                onClick={() =>
                  run(async () => {
                    await call("PUT", "/me/alerts", { phone: null });
                    await reload();
                    toast({ text: "알림을 해제했습니다. 번호는 선생님 정보에 남습니다." });
                  })
                }
              >
                알림 해제
              </Button>
            </div>
          ) : (
            <AskAlerts known={phone ?? ""} onSaved={reload} />
          )
        }
      </Loaded>
    </Section>
  );
}

/** 관리자가 번호를 적어 두었어도 본인이 동의해야 알림을 보낸다. */
function AskAlerts({ known, onSaved }: { known: string; onSaved: () => Promise<void> }) {
  const [phone, setPhone] = useState(known);
  const { busy, problem, submit } = useAttempt();
  return (
    <form
      className="card space-y-4 p-6 phone:p-5"
      onSubmit={submit(async () => {
        await call("PUT", "/me/alerts", { phone });
        await onSaved();
      })}
    >
      <MobileField
        label="내 휴대폰 번호"
        hint="알림 발송을 위해 이름과 번호를 발송 업체(솔라피)와 카카오에 전달합니다."
        autoComplete="tel"
        required
        value={phone}
        onChange={setPhone}
      />
      <Problem>{problem}</Problem>
      <Button type="submit" icon="bell" disabled={busy}>
        동의와 알림 신청
      </Button>
    </form>
  );
}
