-- 새 친구 과정의 주차를 누가 마쳤는지. completed_by는 그때 로그인한 계정(공용 비밀번호로 열었으면 태블릿이나 화면을 연 선생님),
-- completer는 완료한 선생님의 이름. 공용 태블릿에서는 로그인한 계정과 다를 수 있어 직접 고르거나 적는다.
alter table welcome_weeks
  add column completed_at timestamptz,
  add column completed_by bigint references teachers,
  add column completer text,
  add column on_tablet boolean not null default false;
-- 지금까지는 시작을 누르면 그 주차를 마친 것으로 셌다.
update welcome_weeks w set completed_at = w.started_at, completed_by = t.id, completer = t.name from teachers t where t.id = w.teacher_id;
alter table welcome_weeks add check (num_nonnulls(completed_at, completed_by, completer) in (0, 3));
