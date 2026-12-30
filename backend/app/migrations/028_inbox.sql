-- 관리자가 직접 만든 알림의 종류. 지운 종류도 실행 취소를 위해 남긴다. 문구에 학생 정보를 쓰지 않는다.
create table alert_kinds (
  id bigint generated always as identity primary key,
  name text not null check (name <> ''),
  body text not null check (body <> ''),
  audience text not null check (audience in ('everyone', 'roles', 'people')),
  roles text[] not null default '{}' check (roles <@ array['admin', 'pastor', 'homeroom', 'events', 'broadcast']),
  teacher_ids bigint[] not null default '{}',
  repeats text not null check (repeats in ('now', 'once', 'weekly', 'monthly')),
  send_on date,
  -- 월요일이 1, 일요일이 7
  weekday int check (weekday between 1 and 7),
  month_day int check (month_day between 1 and 31),
  send_at time,
  active boolean not null default true,
  removed boolean not null default false,
  -- 다음에 보낼 때. 작업 처리기가 이때가 되면 보내고 다음 때로 옮긴다. 더 보낼 것이 없으면 비어 있다.
  next_at timestamptz,
  -- 카카오가 승인한 템플릿 번호와 그때의 문구. 지금 문구와 다르면 카톡은 보내지 않는다.
  template_id text,
  approved_body text,
  check ((template_id is null) = (approved_body is null))
);
create index on alert_kinds (next_at) where next_at is not null;

-- 실제로 보낸 것. 받은 선생님의 알림 창에 나온다.
create table alert_sends (
  id bigint generated always as identity primary key,
  kind_id bigint not null references alert_kinds on delete cascade,
  title text not null,
  body text not null,
  receivers bigint[] not null,
  sent_at timestamptz not null,
  -- 같은 때에 두 번 보내지 않는다.
  unique (kind_id, sent_at)
);
create index on alert_sends (sent_at);

-- 알림 창에서 읽은 알림. key는 inbox.py가 정하고, 이름이나 내용은 넣지 않는다.
create table inbox_reads (
  teacher_id bigint not null references teachers on delete cascade,
  key text not null,
  read_at timestamptz not null default now(),
  primary key (teacher_id, key)
);
