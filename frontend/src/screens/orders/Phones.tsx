import { type ReactNode, useEffect, useRef, useState } from "react";
import { type Me, call, post } from "../../api";
import { useCopy } from "../../copy";
import { Icon } from "../../icons";
import { Private } from "../../privacy";
import { Button, Confirm, Field, LinkButton, Loaded, Notice, Problem, Section, momentOf, useAction, useAttempt, useLoad, usePolling, useToast } from "../../ui";
import type { Deposit } from "./Deposits";
import { Chip, type Overview, useFollow } from "./order";

interface Phone {
  id: number;
  name: string;
  connected: boolean;
  linked_at: string | null;
  /** 마지막으로 알림이나 신호가 온 시각. */
  seen_at: string | null;
  /** 하루 넘게 신호가 없다. */
  silent: boolean;
  /** 최근 2주 동안 읽지 못한 알림의 수와 마지막 때. */
  unread: number;
  unread_at: string | null;
}
interface Overall {
  phones: Phone[];
  /** 휴대폰이 알림을 보낼 바깥 주소. 아직 없으면 null. */
  server: string | null;
}
const PATH = "/orders/phones";
const LOOK_MS = 3_000;
const CODE_MS = 10 * 60_000;

const statusOf = ({ connected, silent }: Phone) =>
  !connected ? <Chip tone="plain">연결 전</Chip> : silent ? <Chip tone="sun" icon="triangle-alert">신호 없음</Chip> : <Chip tone="leaf" icon="circle-check">연결됨</Chip>;

const unreadText = ({ unread, unread_at }: Pick<Phone, "unread" | "unread_at">) => `읽지 못한 입금 알림 ${unread}건, 마지막 ${momentOf(unread_at!)}`;

/** 입금 확인 화면에서 보는 휴대폰의 연결 상태. 행사 담당도 보고, 연결은 관리자만 바꾼다. */
export function PhoneLine({ admin }: { admin: boolean }) {
  const [load] = useLoad<Pick<Overall, "phones">>(`${PATH}/status`);
  if (load.state !== "ready") return null;
  const linked = load.data.phones.filter((phone) => phone.connected);
  if (linked.length === 0 && !admin) return null;
  const silent = linked.some((phone) => phone.silent);
  const missed = linked.filter((phone) => phone.unread > 0);
  const last = linked.map((phone) => phone.seen_at ?? "").sort().at(-1);
  const look = "inline-flex min-h-11 items-center gap-2 rounded-xl px-3 py-1.5 leading-snug font-semibold";
  const line = (
    <>
      <Icon name={silent ? "triangle-alert" : "smartphone"} className="size-5" />
      {linked.length === 0 ? "입금 알림 휴대폰 연결" : silent ? "입금 알림이 끊겼습니다" : `입금 알림 연결됨, 마지막 신호 ${last ? momentOf(last) : "없음"}`}
    </>
  );
  return (
    <>
      {admin ? (
        <a href="#/orders/phones" className={`press ${look} ${silent ? "bg-sun text-sun-ink" : "text-button hover:bg-leaf"}`}>
          {line}
        </a>
      ) : (
        <span className={`${look} ${silent ? "bg-sun text-sun-ink" : "text-soft"}`}>{line}</span>
      )}
      {missed.map((phone) => (
        <p key={phone.id} className={`${look} bg-sun text-sun-ink`}>
          <Icon name="triangle-alert" className="size-5" />
          {unreadText(phone)}. 거래 내역 파일로 확인해 주세요.
        </p>
      ))}
    </>
  );
}

/** 교회 계좌의 입금 알림이 오는 휴대폰을 연결한다. 관리자만 할 수 있다. */
export function Phones({ me }: { me: Me }) {
  return me.role === "admin" ? (
    <Manage />
  ) : (
    <Notice icon="smartphone" title="휴대폰은 관리자 선생님만 연결할 수 있습니다.">
      <p className="-mt-2 max-w-md text-soft">연결하지 않아도 은행에서 받은 거래 내역 파일로 입금을 확인할 수 있습니다.</p>
      <LinkButton href="#/orders/deposits">입금 확인 화면</LinkButton>
    </Notice>
  );
}

/** 지금 연결하고 있는 휴대폰. code가 없으면 이미 연결한 휴대폰의 안내를 다시 보는 중이다. */
interface Linking {
  id: number;
  code?: string;
  made: number;
  /** 코드를 만들기 전의 연결 시각. 바뀌면 새로 연결된 것이다. */
  before: string | null;
}

function Manage() {
  const [load, reload] = useLoad<Overall>(PATH);
  const [linking, setLinking] = useState<Linking | null>(null);
  const [removing, setRemoving] = useState<Phone | null>(null);
  const toast = useToast();
  const { busy, run } = useAction();
  usePolling(reload, linking ? LOOK_MS : 20_000);
  const renew = (phone: Phone) =>
    run(async () => {
      const { code } = await post<{ code: string }>(`${PATH}/${phone.id}/code`);
      setLinking({ id: phone.id, code, made: Date.now(), before: phone.linked_at });
    });
  return (
    <Loaded load={load} retry={reload}>
      {({ phones, server }) => {
        const current = phones.find((phone) => phone.id === linking?.id);
        return (
          <div className="w-full max-w-184 pb-6">
            <p>교회 계좌의 입금 알림이 오는 휴대폰을 연결하면, 입금이 저절로 신청과 맞춰집니다.</p>
            <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl bg-paper p-4">
              <p className="min-w-56 flex-1 leading-snug">
                <b className="block font-semibold">연결하지 않아도 충분합니다</b>
                <span className="text-soft">은행에서 받은 거래 내역 파일만 등록해도 입금 확인이 됩니다.</span>
              </p>
              <LinkButton icon="file-spreadsheet" href="#/orders/deposits/file">
                거래 내역 등록
              </LinkButton>
            </div>
            {phones.length > 0 && (
              <Section title="등록한 휴대폰" icon="smartphone">
                <ul className="divide-y divide-line border-y border-line">
                  {phones.map((phone) => (
                    <li key={phone.id} className="flex flex-wrap items-center gap-x-3 gap-y-2 py-3">
                      <span className="min-w-44 flex-1 leading-snug">
                        <b className="block font-semibold">{phone.name}</b>
                        <span className="text-soft">{phone.connected && phone.seen_at ? `마지막 신호 ${momentOf(phone.seen_at)}` : "연결 코드를 입력하지 않았습니다"}</span>
                        {phone.unread > 0 && <span className="block text-soft">{unreadText(phone)}</span>}
                      </span>
                      {statusOf(phone)}
                      <span className="flex flex-wrap gap-1">
                        {phone.connected && (
                          <Button tone="text" onClick={() => setLinking({ id: phone.id, made: 0, before: null })}>
                            시험 입금
                          </Button>
                        )}
                        {server && (
                          <Button tone="text" disabled={busy} onClick={() => renew(phone)}>
                            {phone.connected ? "재연결" : "새 코드"}
                          </Button>
                        )}
                        <Button tone="text" className="text-danger" onClick={() => setRemoving(phone)}>
                          {phone.connected ? "연결 해제" : "삭제"}
                        </Button>
                      </span>
                    </li>
                  ))}
                </ul>
              </Section>
            )}
            {!server ? (
              <p className="mt-6 rounded-2xl bg-sun p-4 leading-snug text-sun-ink">
                <b className="block font-semibold">아직 휴대폰을 연결할 수 없습니다</b>
                교회 밖에서 여는 주소가 정해지지 않았습니다. 앱을 설치한 분께 문의해 주세요.
              </p>
            ) : linking && current ? (
              <Guide key={`${linking.id}/${linking.made}`} phone={current} linking={linking} server={server} onRenew={() => renew(current)} onDone={() => setLinking(null)} />
            ) : (
              <AddPhone
                again={phones.length > 0}
                onAdded={async (added) => {
                  await reload();
                  setLinking(added);
                }}
              />
            )}
            <Section title="먼저 알아 두세요" icon="lightbulb">
              <ul className="list-disc space-y-1 pl-5 leading-snug text-soft">
                <li>은행 비밀번호나 인증서는 묻지 않습니다. 은행 앱의 알림 글만 전달합니다.</li>
                <li>그 휴대폰에 오는 입금 알림이 모두 전달되므로, 교회 전용 계좌의 휴대폰을 권장합니다.</li>
                <li>아이폰은 알림을 전달하는 단축어 기능이 있는 iOS 27 이상이 필요합니다. 안드로이드폰의 방법은 확인하지 않았습니다.</li>
                <li>실제 은행 앱과 휴대폰에서는 아직 확인하지 않았습니다. 아래의 1원 시험 입금으로 꼭 확인해 주세요.</li>
              </ul>
            </Section>
            {removing && (
              <Confirm
                title={`${removing.name} ${removing.connected ? "연결 해제" : "삭제"}`}
                action={removing.connected ? "연결 해제" : "삭제"}
                onClose={() => setRemoving(null)}
                onConfirm={async () => {
                  await call("DELETE", `${PATH}/${removing.id}`);
                  await reload();
                  setRemoving(null);
                  toast({ text: "휴대폰을 목록에서 삭제했습니다." });
                }}
              >
                <p>이 휴대폰의 입금 알림을 더는 받지 않습니다. 이미 기록한 입금은 남습니다. 다시 연결하려면 단축어의 값을 새로 넣어야 합니다.</p>
              </Confirm>
            )}
          </div>
        );
      }}
    </Loaded>
  );
}

function AddPhone({ again, onAdded }: { again: boolean; onAdded: (linking: Linking) => Promise<void> }) {
  const [name, setName] = useState("");
  const { busy, problem, submit } = useAttempt();
  return (
    <Section title={again ? "다른 휴대폰 연결" : "휴대폰 연결"} icon="plus">
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={submit(async () => {
          const { id, code } = await post<{ id: number; code: string }>(PATH, { name: name.trim() });
          await onAdded({ id, code, made: Date.now(), before: null });
        })}
      >
        <div className="min-w-60 flex-1">
          <Field label="휴대폰 이름" placeholder="예: 교회 계좌 아이폰" required maxLength={30} autoComplete="off" value={name} onChange={(event) => setName(event.target.value)} />
        </div>
        <Button type="submit" tone={again ? "plain" : "solid"} icon="smartphone" className="phone:w-full" disabled={busy}>
          연결 시작
        </Button>
      </form>
      <Problem>{problem}</Problem>
    </Section>
  );
}

/** 코드, 단축어, 시험 입금, 확인의 네 단계. 휴대폰에서 끝낸 일은 저절로 표시된다. */
function Guide({ phone, linking, server, onRenew, onDone }: { phone: Phone; linking: Linking; server: string; onRenew: () => void; onDone: () => void }) {
  const copy = useCopy();
  const linked = !linking.code || (phone.connected && phone.linked_at !== linking.before);
  const signalled = !linking.code || (linked && phone.seen_at !== phone.linked_at);
  const [test, setTest] = useState<Deposit | null>(null);
  const [cleared, setCleared] = useState(false);
  const { busy, run } = useAction();
  const page = server.replace(/\/api\/bank$/, "/#/bank");
  const step = !linked ? 1 : test ? 4 : signalled ? 3 : 2;
  return (
    <section className="mt-8">
      <h2 className="text-xl font-bold tracking-tight">{phone.name} 연결</h2>
      <ol className="mt-3 space-y-3">
        <Step at={1} now={step} title="휴대폰에 연결 코드 입력" done="휴대폰을 연결했습니다.">
          <p>연결할 휴대폰에서 아래 주소를 열고 코드를 입력합니다.</p>
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <b className="min-w-0 flex-1 text-lg break-all">{page}</b>
            <Button tone="plain" icon="copy" onClick={() => copy(page, "주소를")}>
              주소 복사
            </Button>
          </div>
          {linking.code && <Code code={linking.code} until={linking.made + CODE_MS} onRenew={onRenew} />}
        </Step>
        <Step at={2} now={step} title="휴대폰에 단축어 추가" done="휴대폰의 신호를 받았습니다.">
          <p>단축어에 넣을 주소와 값은 지금 그 휴대폰 화면에 나와 있습니다. 화면의 순서대로 두 개를 추가하고, '연결 신호' 단축어를 한 번 실행합니다.</p>
          <p className="mt-2 text-soft">신호가 오면 다음 단계로 저절로 넘어갑니다. 휴대폰의 화면을 이미 닫았으면 위 목록에서 '재연결'을 눌러 주세요.</p>
        </Step>
        <Step at={3} now={step} title="1원 시험 입금" done="1원 입금 알림이 도착했습니다.">
          <p>다른 계좌에서 교회 계좌로 1원을 보냅니다. 입금 알림이 전달되면 이곳에 나옵니다.</p>
          <p className="mt-2 text-soft">
            은행 앱에는 알림이 왔는데 몇 분이 지나도 나오지 않으면, 단축어의 자동 실행 설정을 확인해 주세요. 그래도 나오지 않으면 앱이 읽지 못하는 알림 형식일 수 있습니다. 그때는 거래 내역
            파일을 사용해 주세요.
          </p>
          <Listen onFound={setTest} />
        </Step>
        <Step at={4} now={step} title="연결 확인">
          {test && (
            <>
              <p className="text-lg">
                <b className="font-semibold">
                  <Private>{test.payer}</Private>, {test.amount}원
                </b>
                , {momentOf(test.paid_at)}
              </p>
              <p className="mt-1 text-soft">이름과 금액이 은행 앱의 알림과 같으면 연결이 끝났습니다. 시험 입금은 확인할 입금에서 빼 주세요.</p>
              {cleared ? (
                <div className="mt-3 flex flex-wrap items-center gap-3">
                  <Chip tone="leaf" icon="circle-check">
                    연결 완료
                  </Chip>
                  <Button tone="plain" onClick={onDone}>
                    안내 닫기
                  </Button>
                </div>
              ) : (
                <Button
                  className="mt-3"
                  icon="check"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      await post(`/orders/deposits/${test.id}/none`);
                      setCleared(true);
                    })
                  }
                >
                  시험 입금 정리
                </Button>
              )}
            </>
          )}
        </Step>
      </ol>
      {!cleared && (
        <Button tone="text" className="mt-2" onClick={onDone}>
          나중에 이어서 하기
        </Button>
      )}
    </section>
  );
}

function Step({ at, now, title, done, children }: { at: number; now: number; title: string; done?: string; children: ReactNode }) {
  const past = at < now;
  const box = useRef<HTMLLIElement>(null);
  // 휴대폰에서 한 단계를 끝내면 이 화면도 다음 단계가 보이게 따라간다.
  useEffect(() => {
    if (at === now) box.current?.scrollIntoView({ block: "nearest" });
  }, [at, now]);
  return (
    <li ref={box} aria-current={at === now ? "step" : undefined} className={`flex gap-3 rounded-2xl p-4 inset-ring ${at === now ? "inset-ring-2 inset-ring-main" : "inset-ring-line"}`}>
      <span className={`grid size-8 shrink-0 place-items-center rounded-full font-bold ${past ? "bg-leaf text-button" : at === now ? "bg-button text-white" : "bg-paper text-soft"}`}>
        {past ? <Icon name="check" className="size-5" /> : at}
      </span>
      <div className="min-w-0 flex-1 leading-snug">
        <h3 className={`min-h-8 content-center text-lg leading-snug font-semibold ${at > now ? "text-soft" : ""}`}>{past && done ? done : title}</h3>
        {at === now && <div className="mt-1">{children}</div>}
      </div>
    </li>
  );
}

/** 휴대폰에 옮겨 적을 여덟 자리. 넷씩 띄워 읽기 쉽게 한다. */
function Code({ code, until, onRenew }: { code: string; until: number; onRenew: () => void }) {
  const [left, setLeft] = useState(() => until - Date.now());
  useEffect(() => {
    const timer = setInterval(() => setLeft(until - Date.now()), 5_000);
    return () => clearInterval(timer);
  }, [until]);
  if (left <= 0)
    return (
      <div className="mt-4 flex flex-wrap items-center gap-3 rounded-2xl bg-sun p-4 text-sun-ink">
        <p className="flex-1 font-semibold">연결 코드의 시간이 지났습니다.</p>
        <Button tone="plain" onClick={onRenew}>
          새 코드
        </Button>
      </div>
    );
  return (
    <p className="mt-4 rounded-2xl bg-leaf p-4 text-center">
      <span className="sr-only">연결 코드 </span>
      <b className="block text-4xl font-bold tracking-wider tabular-nums">
        {code.slice(0, 4)} {code.slice(4)}
      </b>
      앞으로 {Math.max(1, Math.round(left / 60_000))}분 동안 사용할 수 있습니다.
    </p>
  );
}

/** 1원 입금을 기다린다. 확인할 입금의 수가 바뀔 때만 내역을 읽는다. */
function Listen({ onFound }: { onFound: (deposit: Deposit) => void }) {
  const [load, look] = useLoad<Overview>("/orders/offers");
  usePolling(look, LOOK_MS);
  const count = load.state === "ready" ? load.data.deposits_open : -1;
  const [deposits, read] = useLoad<Deposit[]>("/orders/deposits");
  useFollow(count, read);
  const found = deposits.state === "ready" ? deposits.data.find((deposit) => deposit.amount === 1) : undefined;
  useEffect(() => {
    if (found) onFound(found);
  }, [found, onFound]);
  return (
    <p role="status" className="mt-3 flex items-center gap-2 font-semibold">
      <Icon name="clock" className="size-5 text-button" />
      1원 입금을 기다리고 있습니다.
    </p>
  );
}
