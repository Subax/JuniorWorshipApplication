import { type ReactNode, useState } from "react";
import { call, post } from "../../api";
import { Icon, type IconName } from "../../icons";
import { Actions, Button, Confirm, Dialog, Field, LinkButton, Loaded, Problem, messageOf, useAction, useAttempt, useLoad, useToast } from "../../ui";
import { useSettings } from "./drafts";

interface Saved {
  /** screen은 이 화면에서, file은 처음 설치할 때 넣은 값. */
  source: "screen" | "file" | null;
  tail: string;
  /** false면 암호를 풀 수 없어서 다시 등록해야 한다. */
  readable: boolean;
}
type Overview = Record<string, { ready: boolean; fields: Record<string, Saved> }>;

interface Input {
  key: string;
  label: string;
  hint?: string;
  /** 키 파일을 골라 그 안의 글을 저장한다. */
  file?: true;
  /** 비밀이 아니어서 적는 동안 그대로 보인다. */
  open?: true;
  optional?: true;
}
interface Service {
  id: string;
  name: string;
  icon: IconName;
  note: string;
  inputs: Input[];
  guide: ReactNode;
  /** 관리자가 켠 교회에서만 보이는 기능. */
  module?: string | string[];
}

const Out = ({ href, children }: { href: string; children: string }) => (
  <a href={href} target="_blank" rel="noreferrer" className="inline-flex min-h-11 items-center gap-1 font-semibold text-button underline underline-offset-4">
    {children}
    <Icon name="external-link" className="size-4.5" />
  </a>
);

const SERVICES: Service[] = [
  {
    id: "gemini",
    name: "AI 도우미 (구글 제미나이)",
    icon: "sparkles",
    note: "AI 기능에서 글의 초안을 만들고 정리합니다.",
    inputs: [{ key: "gemini_key", label: "API 키" }],
    guide: (
      <>
        <p>무료 등급에서는 보낸 글이 구글의 제품 개선에 사용됩니다. 결제를 연결한 유료 등급을 권장합니다.</p>
        <p className="flex flex-wrap gap-x-5">
          <Out href="https://ai.google.dev/gemini-api/docs/api-key">API 키 만드는 방법</Out>
          <Out href="https://ai.google.dev/gemini-api/docs/pricing">등급과 요금</Out>
        </p>
      </>
    ),
  },
  {
    id: "google",
    name: "구글 드라이브",
    icon: "folder",
    note: "사진과 행사 문서를 교회 드라이브에 보관합니다.",
    inputs: [
      { key: "google_key_json", label: "서비스 계정 키 파일", hint: "구글 클라우드에서 내려받은 .json 파일", file: true },
      { key: "google_folder_id", label: "사진 폴더 번호", hint: "폴더 주소에서 folders/ 뒤에 있는 글자", open: true },
      { key: "google_event_folder_id", label: "행사 문서 폴더 번호 (선택)", open: true, optional: true },
    ],
    guide: <p>교회 드라이브의 폴더를 서비스 계정 이메일에 '편집자'로 공유해야 연결됩니다.</p>,
  },
  {
    id: "solapi",
    name: "카톡 알림 발송 (솔라피)",
    icon: "bell",
    note: "순서와 마니또 안내는 선생님에게, 신청과 입금 안내는 보호자에게 카톡으로 보냅니다.",
    inputs: [
      { key: "solapi_key", label: "API 키" },
      { key: "solapi_secret", label: "API 시크릿" },
    ],
    guide: <p>채널 번호, 발신 번호, 문구는 '문구와 교재'에서 정합니다.</p>,
  },
  {
    id: "kakao",
    name: "카카오 로그인",
    icon: "message-circle",
    note: "선생님이 비밀번호 없이 카카오로 로그인합니다.",
    inputs: [
      { key: "kakao_key", label: "REST API 키" },
      { key: "kakao_secret", label: "클라이언트 시크릿" },
    ],
    guide: (
      <p>
        <Out href="https://developers.kakao.com">카카오 디벨로퍼스</Out>
        <br />
        리다이렉트 주소에 <b className="break-all">{location.origin}/api/kakao/callback</b>을 등록합니다.
      </p>
    ),
  },
  {
    id: "kakao_share",
    name: "카카오톡 공유",
    icon: "link",
    note: "신청 링크를 단톡방에 바로 공유합니다. 없으면 문구를 복사해서 보냅니다.",
    module: ["orders", "events"],
    // 신청 화면을 여는 누구에게나 보이는 키라서 비밀이 아니다.
    inputs: [{ key: "kakao_js_key", label: "JavaScript 키", open: true }],
    guide: (
      <>
        <p>
          <Out href="https://developers.kakao.com">카카오 디벨로퍼스</Out>
          <br />앱의 '플랫폼 키'에서 JavaScript 키를 복사하고, 그 키의 JavaScript SDK 도메인에 <b className="break-all">{location.origin}</b>을 등록합니다.
        </p>
        <p>'제품 링크 관리'의 웹 도메인에는 보호자가 여는 신청 링크의 도메인을 등록합니다.</p>
      </>
    ),
  },
];

export function Connections() {
  const [load, reload] = useLoad<Overview>("/connections");
  const [open, setOpen] = useState<string | null>(null);
  const { on } = useSettings().settings.values.modules;
  return (
    <div className="w-full max-w-184">
      <p className="mb-4 text-soft">연결 키는 암호화하여 저장하고, 저장한 뒤에는 끝 네 자리만 보입니다.</p>
      <Loaded load={load} retry={reload}>
        {(overview) => (
          <ul className="space-y-3">
            {SERVICES.filter(({ module = [] }) => module.length === 0 || [module].flat().some((name) => on.includes(name))).map((service) => (
              <ServiceCard
                key={service.id}
                service={service}
                state={overview[service.id]!}
                open={open === service.id}
                onOpen={() => setOpen(open === service.id ? null : service.id)}
                reload={reload}
              />
            ))}
          </ul>
        )}
      </Loaded>
    </div>
  );
}

/** 연결 키가 있다는 것만 알 수 있다. 실제로 통하는지는 연결 확인을 눌러 본 결과로만 말한다. */
function statusOf({ ready, fields }: Overview[string], checked: boolean | undefined): { icon: IconName; text: string; look: string } {
  if (checked === false) return { icon: "triangle-alert", text: "확인 필요", look: "bg-sun text-sun-ink" };
  if (Object.values(fields).some((field) => !field.readable)) return { icon: "triangle-alert", text: "다시 등록 필요", look: "bg-sun text-sun-ink" };
  return ready ? { icon: "circle-check", text: checked ? "연결됨" : "설정함", look: "bg-leaf text-ink" } : { icon: "circle-dashed", text: "연결 안 함", look: "text-soft" };
}

function ServiceCard({
  service,
  state,
  open,
  onOpen,
  reload,
}: {
  service: Service;
  state: Overview[string];
  open: boolean;
  onOpen: () => void;
  reload: () => Promise<void>;
}) {
  const [editing, setEditing] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; reason: string } | null>(null);
  const toast = useToast();
  const { busy, run } = useAction();
  const status = statusOf(state, result?.ok);
  const saved = Object.values(state.fields).some((field) => field.source === "screen");

  const check = () =>
    run(async () => {
      setResult(null);
      setResult(
        await post<{ ok: boolean; reason: string | null }>(`/connections/${service.id}/check`).then(
          ({ ok, reason }) => ({ ok, reason: reason ?? "연결되었습니다." }),
          (error: unknown) => ({ ok: false, reason: messageOf(error) }),
        ),
      );
    });

  return (
    <li className="card">
      <button type="button" aria-expanded={open} className="flex min-h-18 w-full flex-wrap items-center gap-x-4 gap-y-1 px-5 py-3 text-left" onClick={onOpen}>
        <Icon name={service.icon} className="size-6 text-button" />
        <span className="min-w-48 flex-1 leading-snug">
          <b className="font-semibold">{service.name}</b>
          <span className="block text-soft">{service.note}</span>
        </span>
        <span className={`inline-flex min-h-8 items-center gap-1.5 rounded-full px-3 text-base font-medium ${status.look}`}>
          <Icon name={status.icon} className="size-4.5" />
          {status.text}
        </span>
        <Icon name="chevron-right" className={`size-5.5 text-soft phone:ml-auto ${open ? "rotate-90" : ""}`} />
      </button>
      {open && (
        <div className="space-y-4 border-t border-line px-5 py-4">
          <div className="space-y-1">{service.guide}</div>
          <dl className="divide-y divide-line border-y border-line">
            {service.inputs.map(({ key, label }) => (
              <div key={key} className="flex min-h-12 flex-wrap items-center justify-between gap-x-4 py-1.5">
                <dt className="text-soft">{label}</dt>
                <dd className="font-medium">
                  <SavedValue saved={state.fields[key]!} />
                </dd>
              </div>
            ))}
          </dl>
          {result && (
            <p role="status" className={`flex items-start gap-2 font-semibold ${result.ok ? "text-button" : "text-danger"}`}>
              <Icon name={result.ok ? "circle-check" : "triangle-alert"} className="mt-0.5 size-5.5" />
              {result.reason}
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            {service.id === "kakao_share"
              ? state.ready && (
                  <LinkButton icon="link" href="#/orders">
                    신청 화면에서 공유 확인
                  </LinkButton>
                )
              : service.id === "kakao"
              ? state.ready && (
                  <LinkButton icon="link" href="#/settings">
                    내 설정에서 연결 확인
                  </LinkButton>
                )
              : state.ready && (
                  <Button icon="plug" disabled={busy} onClick={check}>
                    {busy ? "확인하는 중" : "연결 확인"}
                  </Button>
                )}
            <Button tone={state.ready ? "plain" : "solid"} icon="key-round" onClick={() => setEditing(true)}>
              {state.ready ? "연결 키 변경" : "연결 키 등록"}
            </Button>
            {saved && (
              <Button tone="text" className="text-danger" onClick={() => setRemoving(true)}>
                연결 키 삭제
              </Button>
            )}
          </div>
        </div>
      )}
      {editing && (
        <Dialog title={`${service.name} 연결 키`} onClose={() => setEditing(false)}>
          <EditKeys
            service={service}
            fields={state.fields}
            onClose={() => setEditing(false)}
            onSaved={async () => {
              await reload();
              setResult(null);
              setEditing(false);
              toast({ text: service.id.startsWith("kakao") ? "연결 키를 저장했습니다." : "연결 키를 저장했습니다. 연결 확인을 눌러 주세요." });
            }}
          />
        </Dialog>
      )}
      {removing && (
        <Confirm
          title={`${service.name} 연결 키 삭제`}
          action="연결 키 삭제"
          onClose={() => setRemoving(false)}
          onConfirm={async () => {
            await call("DELETE", `/connections/${service.id}`);
            await reload();
            setResult(null);
            setRemoving(false);
            toast({ text: "연결 키를 삭제했습니다." });
          }}
        >
          <p>이 서비스를 쓰는 기능이 멈춥니다. 삭제한 연결 키는 다시 볼 수 없으므로, 다시 쓰려면 키를 새로 입력해야 합니다.</p>
        </Confirm>
      )}
    </li>
  );
}

function SavedValue({ saved: { source, tail, readable } }: { saved: Saved }) {
  if (source === null) return <span className="font-normal text-soft">등록 안 함</span>;
  if (!readable) return "읽을 수 없습니다. 다시 등록해 주세요.";
  return (
    <>
      {tail ? <span className="tabular-nums">끝 네 자리 {tail}</span> : "등록함"}
      {source === "file" && <span className="ml-2 font-normal text-soft">처음 설치할 때 등록</span>}
    </>
  );
}

function EditKeys({
  service,
  fields,
  onSaved,
  onClose,
}: {
  service: Service;
  fields: Record<string, Saved>;
  onSaved: () => Promise<void>;
  onClose: () => void;
}) {
  const [values, setValues] = useState<Record<string, string>>({});
  const [picked, setPicked] = useState("");
  const { busy, problem, submit } = useAttempt();
  const write = (key: string, value: string) => setValues((now) => ({ ...now, [key]: value }));
  const known = (key: string) => fields[key]!.source !== null && fields[key]!.readable;
  return (
    <form
      className="space-y-4"
      onSubmit={submit(async () => {
        // 비워 둔 칸은 보내지 않는다. 저장된 키가 그대로 남는다.
        const given = Object.fromEntries(Object.entries(values).filter(([, value]) => value.trim()));
        await call("PUT", `/connections/${service.id}`, { values: given });
        await onSaved();
      })}
    >
      {service.inputs.some(({ key }) => known(key)) && <p className="text-soft">바꿀 칸만 입력합니다. 비워 둔 칸은 지금 저장된 내용을 그대로 씁니다.</p>}
      {service.inputs.map(({ key, label, hint, file, open, optional }) =>
        file ? (
          <div key={key}>
            <p className="font-semibold">{label}</p>
            <label className="press mt-1 inline-flex min-h-11.5 items-center gap-2 rounded-xl px-4.5 font-semibold inset-ring inset-ring-rim hover:bg-paper has-focus-visible:outline-3">
              <Icon name="upload" className="size-4.5" />
              {picked || "파일 선택"}
              <input
                type="file"
                accept=".json,application/json"
                className="sr-only"
                onChange={async (event) => {
                  const [chosen] = event.target.files ?? [];
                  if (!chosen) return;
                  write(key, await chosen.text());
                  setPicked(chosen.name);
                }}
              />
            </label>
            <p className="mt-1 text-soft">{hint}</p>
          </div>
        ) : (
          <Field
            key={key}
            label={label}
            hint={hint}
            type={open ? "text" : "password"}
            autoComplete={open ? "off" : "new-password"}
            spellCheck={false}
            required={!optional && !known(key)}
            value={values[key] ?? ""}
            onChange={(event) => write(key, event.target.value)}
          />
        ),
      )}
      <Problem>{problem}</Problem>
      <Actions>
        <Button tone="plain" onClick={onClose}>
          취소
        </Button>
        <Button type="submit" disabled={busy}>
          저장
        </Button>
      </Actions>
    </form>
  );
}
