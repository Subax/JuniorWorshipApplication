/** 이 휴대폰에서 신청한 내역. 단톡방의 링크를 다시 눌러도 본인 신청과 입금자명을 찾도록 기기에만 남긴다. */
export interface Kept {
  /** 신청 링크의 값. */
  token: string;
  receipt: string;
  /** 입금자명. 서버는 이름을 다시 보내지 않으므로 여기에만 있다. */
  deposit_name: string;
}
const KEY = "my-orders";
const MAX = 20;

export const keptOrders = (): Kept[] => JSON.parse(localStorage.getItem(KEY) ?? "[]") as Kept[];
const save = (all: Kept[]) => localStorage.setItem(KEY, JSON.stringify(all));
export const keepOrder = (order: Kept) => save([order, ...keptOrders().filter((each) => each.receipt !== order.receipt)].slice(0, MAX));
export const dropOrder = (receipt: string) => save(keptOrders().filter((each) => each.receipt !== receipt));
