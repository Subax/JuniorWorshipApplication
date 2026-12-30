const FIRST = 0xac00;
const INITIALS = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ";

const isSyllable = (code: number) => code >= 0 && code < 11172;

function fits(letter: string, typed: string): boolean {
  if (letter === typed) return true;
  const full = letter.charCodeAt(0) - FIRST;
  if (!isSyllable(full)) return letter.toLowerCase() === typed.toLowerCase();
  if (INITIALS[Math.floor(full / 588)] === typed) return true;
  // 받침을 아직 적지 않은 글자. "노으"를 적는 동안에도 노을이 목록에 남는다.
  const part = typed.charCodeAt(0) - FIRST;
  return isSyllable(part) && part % 28 === 0 && Math.floor(part / 28) === Math.floor(full / 28);
}

/** 글자의 일부나 초성으로 찾는다. "노을"은 "노", "ㄴㅇ", "노ㅇ"으로 찾을 수 있다. */
export function matches(text: string, query: string): boolean {
  const letters = [...text.replace(/\s/g, "")];
  const typed = [...query.replace(/\s/g, "")];
  return letters.some(
    (_, start) => start + typed.length <= letters.length && typed.every((one, n) => fits(letters[start + n]!, one)),
  ) || typed.length === 0;
}
