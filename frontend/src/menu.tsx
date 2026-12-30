import type { ReactNode } from "react";
import type { Church, Me } from "./api";
import type { IconName } from "./icons";
import { AlbumScreen } from "./screens/Album";
import { AttendanceScreen } from "./screens/Attendance";
import { AwardsScreen } from "./screens/Awards";
import { EventsScreen } from "./screens/Events";
import { GalleryScreen, GroupScreen, isBy } from "./screens/Gallery";
import { HomeScreen } from "./screens/Home";
import { NewcomersScreen } from "./screens/Newcomers";
import { ReviewScreen } from "./screens/Review";
import { TalentsScreen } from "./screens/Talents";
import { UploadScreen } from "./screens/Upload";
import { WorshipScreen } from "./screens/Worship";
import { ChildrenScreen } from "./screens/child/Children";
import { AccountsScreen } from "./screens/settings/Accounts";
import { ClassesScreen } from "./screens/settings/Classes";
import { MottosScreen } from "./screens/settings/Mottos";
import { MySettingsScreen } from "./screens/settings/Mine";
import { TabletsScreen } from "./screens/settings/Tablets";

/** 화면을 그릴 때 필요한 것. rest는 주소에서 화면 이름 뒤에 붙은 값이다. */
interface Visit {
  church: Church;
  me: Me;
  rest: string[];
  /** 같은 메뉴의 다른 화면으로 가는 탭. */
  tabs: ReactNode;
  onLogout: () => void;
  onReviewed: (left: number) => void;
}

export interface Page {
  /** 주소의 첫 마디. "#/children"의 children. */
  route: string;
  name: string;
  icon: IconName;
  /** 홈의 입력칸에서 함께 찾는 말. */
  words?: string;
  admin?: true;
  /** 뒤에 번호가 있어야 열리는 화면. 메뉴와 검색에 나오지 않는다. */
  inner?: true;
  render: (visit: Visit) => ReactNode;
}

export interface Menu {
  name: string;
  icon: IconName;
  /** 사이드바 위쪽의 업무 메뉴와 아래쪽의 기기 메뉴. */
  place: "work" | "device";
  /** 휴대폰 아래 메뉴에도 나온다. 나머지는 '전체'에서 연다. */
  thumb?: true;
  pages: [Page, ...Page[]];
}

export const MENUS: Menu[] = [
  {
    name: "홈",
    icon: "house",
    place: "work",
    thumb: true,
    pages: [{ route: "", name: "홈", icon: "house", words: "확인이 필요한 일", render: ({ church, me }) => <HomeScreen church={church} me={me} /> }],
  },
  {
    name: "아이들",
    icon: "smile",
    place: "work",
    thumb: true,
    pages: [
      {
        route: "children",
        name: "아이 문서",
        icon: "file-text",
        words: "학생 명단 기록 심방 상담 알레르기 연락처 동의 얼굴",
        render: ({ church, me, rest, tabs }) => <ChildrenScreen church={church} me={me} open={rest[0]} tabs={tabs} />,
      },
      { route: "attendance", name: "출석 체크", icon: "clipboard-check", words: "지각 결석 예배 태도", render: () => <AttendanceScreen /> },
      { route: "talents", name: "달란트", icon: "gem", words: "달란트 지급 달란트 시장 사용", render: ({ church }) => <TalentsScreen church={church} /> },
      { route: "newcomers", name: "새 친구", icon: "sprout", words: "환영 과정 교재 메이트", render: () => <NewcomersScreen /> },
      { route: "awards", name: "시상식", icon: "award", words: "개근상 수상자", render: ({ church, me }) => <AwardsScreen church={church} me={me} /> },
    ],
  },
  {
    name: "예배",
    icon: "church",
    place: "work",
    thumb: true,
    pages: [
      { route: "worship", name: "순서 편성", icon: "calendar-days", words: "예배 기도 광고 교체", render: ({ me }) => <WorshipScreen me={me} /> },
    ],
  },
  {
    name: "행사",
    icon: "tent",
    place: "work",
    pages: [{ route: "events", name: "행사 준비", icon: "tent", words: "할 일 담당자 문서 캠프", render: () => <EventsScreen /> }],
  },
  {
    name: "사진",
    icon: "images",
    place: "work",
    thumb: true,
    pages: [
      {
        route: "photos",
        name: "사진첩",
        icon: "images",
        words: "갤러리 날짜 학년 인물 활동",
        render: ({ rest: [by = "date", key] }) => {
          const view = isBy(by) ? by : "date";
          return key === undefined ? <GalleryScreen by={view} /> : <GroupScreen key={`${view}/${key}`} by={view} groupKey={key} />;
        },
      },
      { route: "upload", name: "사진 등록", icon: "upload", words: "올리기 드라이브 특별활동", render: () => <UploadScreen /> },
      { route: "review", name: "사진 확인", icon: "scan-face", words: "얼굴 이름", render: ({ onReviewed }) => <ReviewScreen onCount={onReviewed} /> },
      {
        route: "album",
        name: "보호자 앨범",
        icon: "images",
        inner: true,
        render: ({ rest }) => <AlbumScreen key={rest[0]} studentId={Number(rest[0])} />,
      },
    ],
  },
  {
    name: "설정",
    icon: "settings-2",
    place: "device",
    pages: [
      {
        route: "settings",
        name: "내 설정",
        icon: "user-round",
        words: "글자 크기 카톡 알림 카카오 로그아웃",
        render: ({ church, me, rest, onLogout }) => <MySettingsScreen church={church} me={me} kakaoResult={rest[0]} onLogout={onLogout} />,
      },
      { route: "classes", name: "반과 담임", icon: "users-round", admin: true, words: "반 추가 담당", render: () => <ClassesScreen /> },
      { route: "tablets", name: "태블릿", icon: "tablet", admin: true, words: "기기 등록 번호 연결 해제", render: () => <TabletsScreen /> },
      { route: "accounts", name: "계정", icon: "key-round", admin: true, words: "선생님 추가 비밀번호", render: () => <AccountsScreen /> },
      { route: "motto", name: "표어", icon: "flag", admin: true, words: "연도", render: () => <MottosScreen /> },
    ],
  },
];

/** 이름을 바꾸기 전의 주소. 즐겨찾기로 들어와도 같은 화면이 열린다. */
export const OLD_ROUTES: Record<string, string> = { today: "", students: "children" };

export const pagesFor = (menu: Menu, me: Me) => menu.pages.filter((page) => !page.inner && (!page.admin || me.role === "admin"));

export const hrefOf = (page: Page) => `#/${page.route}`;
