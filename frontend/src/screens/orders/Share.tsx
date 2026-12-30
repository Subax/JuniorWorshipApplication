import { useState } from "react";
import { useCopy } from "../../copy";
import { Actions, Button, Dialog, LinkButton, useToast } from "../../ui";
import type { Share } from "./order";

/** 카카오 공식 안내(developers.kakao.com/docs/ko/tutorial/js-share)에 적힌 주소와 무결성 값. 버전을 바꾸면 둘 다 바꾼다. */
const SDK = "https://t1.kakaocdn.net/kakao_js_sdk/2.8.4/kakao.min.js";
const INTEGRITY = "sha384-BGX7Wb16GmRFagri4bLJV2DgipVZaU2AI812GZtHtHzzDQJnfHasDXN5houxv45w";
const PATIENCE_MS = 7_000;
/** 카카오 텍스트 메시지의 최대 글자 수. */
const MAX_TEXT = 200;

interface Kakao {
  init: (key: string) => void;
  isInitialized: () => boolean;
  Share: { sendDefault: (message: object) => void };
}
let loading: Promise<Kakao> | null = null;

/** 버튼을 처음 누를 때만 카카오에 접속한다. 받은 파일이 공식 값과 다르면 브라우저가 실행하지 않는다. */
function loadKakao(): Promise<Kakao> {
  loading ??= new Promise<Kakao>((resolve, reject) => {
    const script = document.createElement("script");
    const fail = () => {
      loading = null;
      script.remove();
      reject(new Error("kakao"));
    };
    script.src = SDK;
    script.integrity = INTEGRITY;
    script.crossOrigin = "anonymous";
    const timer = setTimeout(fail, PATIENCE_MS);
    script.onload = () => {
      clearTimeout(timer);
      resolve((window as unknown as { Kakao: Kakao }).Kakao);
    };
    script.onerror = fail;
    document.head.append(script);
  });
  return loading;
}

async function sendKakao({ title, description, url, kakao_js_key }: Share) {
  const kakao = await loadKakao();
  if (!kakao.isInitialized()) kakao.init(kakao_js_key!);
  kakao.Share.sendDefault({
    objectType: "text",
    text: `${title}\n${description}`.slice(0, MAX_TEXT),
    link: { mobileWebUrl: url, webUrl: url },
    buttonTitle: "신청",
  });
}

/** 단톡방 공유. 카카오를 쓸 수 없으면 기기의 공유 창과 복사로 이어 간다. */
export function ShareButtons({ share, admin }: { share: Share; admin: boolean }) {
  const [reason, setReason] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const copy = useCopy();
  const toast = useToast();
  const start = async () => {
    if (!share.kakao_js_key) return setReason("카카오톡 공유가 아직 연결되지 않아 다른 방법으로 보냅니다.");
    setBusy(true);
    try {
      await sendKakao(share);
      toast({ text: "카카오톡에서 단톡방을 선택해 주세요. 창이 열리지 않으면 '링크 복사'를 눌러 주세요." });
    } catch {
      setReason("카카오톡 공유 창을 열지 못했습니다. 다른 방법으로 보내 주세요.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Button tone="plain" icon="link" className="phone:px-3" onClick={() => copy(share.url!, "신청 링크를")}>
        링크 복사
      </Button>
      <Button icon="message-circle" className="phone:px-3" disabled={busy} onClick={() => void start()}>
        단톡방 공유
      </Button>
      {reason && (
        <Dialog title="단톡방 공유" onClose={() => setReason(null)}>
          <Other share={share} reason={reason} admin={admin && !share.kakao_js_key} onClose={() => setReason(null)} />
        </Dialog>
      )}
    </>
  );
}

function Other({ share, reason, admin, onClose }: { share: Share; reason: string; admin: boolean; onClose: () => void }) {
  const copy = useCopy();
  return (
    <>
      <p>{reason}</p>
      <p className="mt-4 rounded-2xl bg-paper p-4 leading-relaxed break-all whitespace-pre-line">{share.text}</p>
      <p className="mt-3 text-soft">문구를 복사해서 단톡방에 붙여 넣으면 됩니다. 신청 링크가 함께 들어 있습니다.</p>
      {admin && (
        <LinkButton tone="text" className="-ml-3" icon="plug" href="#/connections">
          카카오 공유 연결
        </LinkButton>
      )}
      <Actions>
        <Button tone="plain" onClick={onClose}>
          닫기
        </Button>
        {/* 공유 창을 그냥 닫은 것은 실패가 아니다. */}
        {!!navigator.share && (
          <Button tone="plain" onClick={() => void navigator.share({ title: share.title, text: share.text }).catch(() => undefined)}>
            다른 앱으로 보내기
          </Button>
        )}
        <Button icon="copy" onClick={() => copy(share.text, "문구를")}>
          문구 복사
        </Button>
      </Actions>
    </>
  );
}
