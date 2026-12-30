import { useToast } from "./ui";

/** 글자를 복사한다. http로 여는 개발 서버와 일부 앱의 내부 브라우저에는 clipboard가 없어 예전 방법을 이어서 쓴다. */
async function write(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const area = document.createElement("textarea");
    area.value = text;
    area.className = "fixed top-0 opacity-0";
    // 창이 떠 있으면 창 밖의 글자는 고를 수 없다.
    (document.querySelector("dialog[open]") ?? document.body).append(area);
    area.select();
    const done = document.execCommand("copy");
    area.remove();
    return done;
  }
}

/** 복사하고 결과를 알린다. what은 "계좌번호를"처럼 조사까지 적는다. */
export function useCopy() {
  const toast = useToast();
  return async (text: string, what: string) => {
    toast({ text: (await write(text)) ? `${what} 복사했습니다.` : "복사하지 못했습니다. 글자를 길게 눌러 복사해 주세요." });
  };
}
