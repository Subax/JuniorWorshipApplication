create table backup_status (
  only_row boolean primary key default true check (only_row),
  finished_at timestamptz,
  error text
);
insert into backup_status default values;

-- 그림 9개 중 3개를 순서대로 누르는 비밀번호. 얼굴 없이 이름으로 들어올 때 사용한다.
create table picture_passwords (
  student_id bigint primary key references students on delete cascade,
  secret text not null,
  failures int not null default 0,
  locked_until timestamptz
);

alter table teachers add column kakao_id bigint unique;

-- 카카오로 이동한 브라우저가 돌아올 때까지의 기록. teacher_id가 있으면 로그인이 아닌 계정 연결.
create table kakao_trips (
  state_hash bytea primary key,
  teacher_id bigint references teachers on delete cascade,
  expires_at timestamptz not null
);
