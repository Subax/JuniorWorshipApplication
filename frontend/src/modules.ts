import { createContext, useContext } from "react";

/** 관리자가 켠 기능. 다른 기능의 화면 안에 들어가는 조각이, 꺼진 기능을 서버에 묻지 않도록 확인한다. */
export const Modules = createContext<string[]>([]);
export const useModule = (name: string) => useContext(Modules).includes(name);
