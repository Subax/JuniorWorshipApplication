import type { Duty } from "../api";
import type { IconName } from "../icons";

export const DUTY: Record<Duty["kind"], { name: string; icon: IconName }> = {
  prayer: { name: "기도", icon: "hand-heart" },
  notice: { name: "광고", icon: "megaphone" },
};
export const dutyPath = (duty: Duty) => `/duties/${duty.held_on}/${duty.kind}`;
