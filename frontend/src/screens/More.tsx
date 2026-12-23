const LINKS = [
  { path: "students", emoji: "🙂", label: "학생", note: "등록, 동의서, 얼굴" },
  { path: "newcomers", emoji: "🌱", label: "새 친구", note: "주차별 환영 과정" },
  { path: "awards", emoji: "🏆", label: "시상식", note: "월말 후보와 수상자" },
  { path: "events", emoji: "🎪", label: "행사 준비", note: "문서, 담당자, 마감일" },
  { path: "settings", emoji: "⚙️", label: "설정", note: "카톡 알림, 계정" },
];

export function MoreScreen() {
  return (
    <ul className="mx-auto grid max-w-2xl grid-cols-2 gap-3">
      {LINKS.map(({ path, emoji, label, note }) => (
        <li key={path}>
          <a href={`#/${path}`} className="block min-h-36 rounded-3xl bg-white p-5">
            <span aria-hidden className="block text-3xl">
              {emoji}
            </span>
            <span className="mt-2 block text-lg font-bold">{label}</span>
            <span className="block text-sm text-soft">{note}</span>
          </a>
        </li>
      ))}
    </ul>
  );
}
