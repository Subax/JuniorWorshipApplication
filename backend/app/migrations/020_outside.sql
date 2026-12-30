-- 확인을 마친 기기. 브라우저 하나를 여러 선생님이 함께 쓸 수 있어 같은 token_hash가 선생님마다 한 줄씩 있다.
create table login_devices (
  id bigint generated always as identity primary key,
  teacher_id bigint not null references teachers on delete cascade,
  token_hash bytea not null,
  name text not null,
  added_at timestamptz not null default now(),
  seen_at timestamptz not null default now(),
  expires_at timestamptz not null,
  unique (token_hash, teacher_id)
);
create index on login_devices (teacher_id);
-- 기기를 지우면 그 기기의 로그인도 함께 끊긴다.
alter table sessions add column device_id bigint references login_devices on delete cascade;
create index on sessions (device_id);
create index on sessions (teacher_id);
-- 오래 쓰지 않은 로그인을 끊기 시작한다. 지금 로그인한 기기는 오늘부터 센다.
update sessions set seen_at = now() where teacher_id in (select id from teachers where role <> 'tablet');

-- 새 기기 확인 번호. 선생님마다 하나이며 다시 만들면 이전 번호는 쓸 수 없다.
create table login_codes (
  teacher_id bigint primary key references teachers on delete cascade,
  code_hash text not null,
  failures int not null default 0,
  expires_at timestamptz not null
);
-- 비밀번호나 카카오로 본인을 확인했고 확인 번호를 기다리는 기기.
create table login_waits (
  token_hash bytea primary key,
  teacher_id bigint not null references teachers on delete cascade,
  expires_at timestamptz not null
);

-- 관리자가 정해 준 비밀번호. 본인이 새로 정할 때까지 다른 기능을 열지 않는다.
alter table teachers add column password_temporary boolean not null default false;
create index on login_failures (failed_at);
