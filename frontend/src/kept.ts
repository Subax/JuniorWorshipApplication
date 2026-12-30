/** 이 기기에 잠시 남기는 목록. 번호와 상태만 넣고 이름은 넣지 않는다. 다른 선생님이 로그인하거나 로그아웃하면 지운다. */
type Key = "waiting" | "recent";
interface Box<T> {
  owner: number;
  list: T[];
}

export function readKept<T>(key: Key, owner: number): T[] {
  const box = JSON.parse(localStorage.getItem(key) ?? "null") as Box<T> | null;
  if (box?.owner === owner) return box.list;
  localStorage.removeItem(key);
  return [];
}

export function writeKept<T>(key: Key, owner: number, list: T[]) {
  if (list.length === 0) localStorage.removeItem(key);
  else localStorage.setItem(key, JSON.stringify({ owner, list } satisfies Box<T>));
}

export function forgetKept() {
  for (const key of ["waiting", "recent"] satisfies Key[]) localStorage.removeItem(key);
}
