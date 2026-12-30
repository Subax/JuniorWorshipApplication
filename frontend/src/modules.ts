import { createContext, useContext } from "react";

/** 관리자가 켠 기능. 다른 기능의 화면 안에 들어가는 조각이, 꺼진 기능을 서버에 묻지 않도록 확인한다. */
export const Modules = createContext<string[]>([]);
export const useModule = (name: string) => useContext(Modules).includes(name);

/** 이 선생님에게 닫힌 화면(Me.closed). 다른 화면으로 가는 버튼이, 열 수 없는 곳을 가리키지 않도록 확인한다. */
export const Closed = createContext<string[]>([]);
export function useOpens() {
  const closed = useContext(Closed);
  return (href: string) => !(href.startsWith("#/") && closed.includes(href.slice(2).split("/")[0]!));
}
