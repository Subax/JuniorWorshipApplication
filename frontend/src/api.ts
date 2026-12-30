export type By = "date" | "year" | "grade" | "person" | "uploader" | "activity";

export interface Church {
  name: string;
  ministry: string;
  theme: { main: string; ink: string; button: string; paper: string };
  motto: string | null;
  face_login: boolean;
  kakao_login: boolean;
  grades: number[];
}
export interface Me {
  id: number;
  name: string;
  role: "admin" | "teacher" | "tablet";
  /** 학생용으로 등록한 기기. 돌아갈 선생님 화면이 없다. */
  dedicated: boolean;
}
export interface Attendee {
  id: number;
  name: string;
  grade: number;
  state: "on_time" | "late" | null;
  attitude: number | null;
}
export interface Wallet {
  id: number;
  name: string;
  grade: number;
  balance: number;
  waiting: number;
}
export interface TalentBatch {
  id: number;
  target: string;
  reason: string;
  teacher: string;
  amount: number;
  students: number;
  cancelled: boolean;
}
export type TalentTarget = { kind: "everyone" } | { kind: "grade"; grade: number } | { kind: "student"; student_id: number };
export interface WaitingTalents {
  balance: number;
  gifts: { id: number; amount: number; reason: string }[];
}
export interface Group {
  key: string;
  label: string;
  count: number;
  cover: number;
  latest: string;
}
export interface Photo {
  id: number;
  width: number;
  height: number;
  folder_name: string;
  held_on: string;
  activity: string | null;
}
export interface Person {
  id: number;
  name: string;
}
export interface TabletStudent extends Person {
  pictures: boolean;
}
export interface PhotoDetail {
  id: number;
  file_name: string;
  drive_link: string | null;
  taken_at: string | null;
  uploaded_at: string;
  unknown_faces: number;
  folder_name: string;
  uploader: string;
  people: Person[];
}
export interface Question {
  photo_id: number;
  student_id: number;
  name: string;
  box: [number, number, number, number];
  width: number;
  height: number;
}
export interface UploadInfo {
  connected: boolean;
  sunday: string;
  folders: { folder_name: string; drive_link: string }[];
  issues: { name: string; reason: string; drive_link: string | null }[];
  sync: { finished_at: string | null; error: string | null };
  counts: { waiting: number; failed: number };
}
export interface Student {
  id: number;
  name: string;
  grade: number;
  photo_consent: string | null;
  face_consent: string | null;
  faces: number;
  pictures: boolean;
  class_id: number | null;
  class_name: string | null;
  can_open: boolean;
}
export interface ClassRoom {
  id: number;
  name: string;
  teachers: Person[];
  students: number;
}
export interface TeacherAccount {
  id: number;
  login_id: string;
  name: string;
  role: "admin" | "teacher" | "tablet";
  google_email: string | null;
}

export interface Duty {
  held_on: string;
  kind: "prayer" | "notice";
  teacher_id: number;
  teacher: string;
  swap_wanted: boolean;
}
export interface Today {
  sunday: string;
  duties: Duty[];
  swaps: Duty[];
  greetings: { id: number; name: string; first_sunday: string }[];
  photo_questions: number;
  newcomers: number;
  backup_problem: string | null;
}
export interface Newcomer {
  id: number;
  name: string;
  since: string;
  done: number;
  weeks: { title: string; guide: string }[];
}
export interface Item {
  emoji: string;
  text: string;
}
export type Page = { tip: string } & (
  | { kind: "read"; emoji: string; title: string; lines: { who: "teacher" | "friend" | "all"; text: string }[] }
  | { kind: "talk"; title: string; ideas: Item[] }
  | { kind: "flip"; title: string; cards: (Item & { back: string })[] }
  | { kind: "quiz"; question: string; choices: { text: string; why: string; correct: boolean }[] }
  | { kind: "mission"; title: string; spots: Item[] }
  | { kind: "profile"; title: string; picks: { label: string; options: Item[] }[] }
  | { kind: "video"; title: string; file: string }
  | { kind: "finish"; title: string }
);
export interface Week {
  title: string;
  guide: string;
  message: string;
  pages: Page[];
}
export type AwardKind = "perfect" | "on_time" | "attitude";
export interface Ballot {
  sundays: number;
  candidates: Record<AwardKind, Person[]>;
  winners: (Person & { kind: AwardKind })[];
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    /** 다른 사람이 먼저 고친 칸에 지금 저장된 값. 409에만 있다. */
    readonly current?: unknown,
  ) {
    super(message);
  }
}

/** 로그인이나 기기 연결이 끊긴 것을 알게 된 순간. */
export const SIGNED_OUT = "signed-out";

export async function call<T>(method: string, path: string, body?: unknown, ticket?: string): Promise<T> {
  const headers: Record<string, string> = ticket ? { "X-Ticket": ticket } : {};
  const init: RequestInit = { method, headers };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) {
    init.body = JSON.stringify(body);
    headers["Content-Type"] = "application/json";
  }
  let response: Response;
  try {
    response = await fetch(`/api${path}`, init);
  } catch {
    throw new ApiError(0, "연결할 수 없습니다. 교회 와이파이 연결을 확인해 주세요.");
  }
  if (response.ok) return (await response.json()) as T;
  if (response.status === 401) dispatchEvent(new Event(SIGNED_OUT));
  const problem = (await response.json().catch(() => null)) as { detail?: unknown; current?: unknown } | null;
  const detail = problem?.detail;
  throw new ApiError(
    response.status,
    typeof detail === "string" ? detail : "입력한 내용을 다시 확인해 주세요.",
    problem?.current,
  );
}

export const get = <T,>(path: string) => call<T>("GET", path);
export const post = <T,>(path: string, body?: unknown) => call<T>("POST", path, body);

export const imageUrl = (id: number, size: "thumb" | "view") => `/api/photos/${id}/${size}.jpg`;

export const tagPerson = (photoId: number, studentId: number, present: boolean | null) =>
  post<PhotoDetail>(`/photos/${photoId}/people`, { student_id: studentId, present });
