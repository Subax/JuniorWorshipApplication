import type { IconName } from "../../icons";
import { monthDay } from "../../ui";

export interface DriveFile {
  id: string;
  name: string;
  link: string | null;
  /** 앱 안에서 보여 주는 방법. link는 구글에서만 열리는 파일. */
  view: "pdf" | "table" | "image" | "video" | "download" | "link";
  mime: string;
  modified_at: string;
  editor: string | null;
  size: number | null;
  /** 최근 파일과 검색에서만 있다. 맨 위에 있는 파일은 null. */
  folder: string | null;
  has_student_name: boolean;
}

const GOOGLE: Record<string, string> = { document: "문서", spreadsheet: "표", presentation: "발표 자료", drawing: "그림", form: "설문지" };
const KINDS: Record<string, string> = { pdf: "PDF", hwp: "한글 파일", hwpx: "한글 파일", docx: "워드 파일", xlsx: "엑셀 파일", pptx: "파워포인트 파일" };

/** 선생님이 알아보는 파일 종류. */
export function kindOf({ name, mime, view }: DriveFile): string {
  const google = GOOGLE[mime.replace("application/vnd.google-apps.", "")];
  if (google) return google;
  if (view === "image") return "사진";
  if (view === "video") return "동영상";
  if (view === "pdf") return "PDF";
  return KINDS[name.split(".").pop()!.toLowerCase()] ?? "파일";
}

export const iconOf = ({ view }: DriveFile): IconName =>
  ({ pdf: "file-text", table: "file-spreadsheet", image: "image", video: "film", download: "file", link: "external-link" } as const)[view];

export const dayOf = (at: string) => monthDay(new Date(at).toLocaleDateString("sv-SE", { timeZone: "Asia/Seoul" }));

export const driveUrl = (what: "view" | "download" | "table" | "video", id: string) => `/drive/file/${what}?id=${encodeURIComponent(id)}`;
