-- 결석 돌봄. 연락한 내용은 아이 문서의 기록에 남기고, 여기에는 연락한 날만 둔다.
create table care_contacts (
  id bigint generated always as identity primary key,
  student_id bigint not null references students on delete cascade,
  kind text not null check (kind in ('absence', 'birthday')),
  contacted_on date not null,
  teacher_id bigint not null references teachers
);
create index on care_contacts (student_id, kind);

-- 선생님이 못 오는 주일. 이유는 저장하지 않는다.
create table away_days (
  teacher_id bigint not null references teachers on delete cascade,
  held_on date not null check (extract(isodow from held_on) = 7),
  primary key (teacher_id, held_on)
);
create index on away_days (held_on);
-- 담임이 모두 못 오는 반의 하루. 기도와 광고의 대타는 duties의 교체 요청을 그대로 쓴다.
create table class_covers (
  id bigint generated always as identity primary key,
  held_on date not null,
  class_id bigint not null references classes on delete cascade,
  taken_by bigint references teachers,
  taken_at timestamptz,
  unique (held_on, class_id)
);

-- 사고 기록. 고치거나 지우지 않고, 정정하면 이전 기록을 가리키는 새 행을 넣는다.
create table personal.incidents (
  id bigint generated always as identity primary key,
  student_id bigint not null references students on delete cascade,
  happened_at timestamptz not null,
  place text not null check (place <> ''),
  what text not null check (what <> ''),
  action text not null check (action <> ''),
  guardian_told boolean not null,
  corrects bigint unique references personal.incidents on delete cascade,
  reason text,
  teacher_id bigint not null references teachers,
  recorded_at timestamptz not null default now(),
  check ((corrects is null) = (reason is null))
);
create index on personal.incidents (student_id);

-- 음향 도우미. 볼륨은 모두 dB. 전체 볼륨, 마이크 전원, 스피커 설정을 담는 칸은 없다.
create table sound_channels (
  id bigint generated always as identity primary key,
  number int not null unique check (number between 1 and 128),
  name text not null check (name <> ''),
  -- 목표 크기. 비어 있으면 조절을 제안하지 않는다.
  target_db double precision,
  level_db double precision,
  level_at timestamptz,
  -- 도우미가 마지막으로 읽은 볼륨. 읽지 못하면 비운다.
  fader_db double precision
);
create table sound_scenes (
  place int primary key,
  part text not null check (part <> ''),
  name text not null check (name <> '')
);
-- 사람이 콘솔에서 전환했다고 표시한 기록.
create table sound_switches (
  id bigint generated always as identity primary key,
  held_on date not null,
  place int not null,
  name text not null,
  teacher_id bigint not null references teachers,
  switched_at timestamptz not null default now()
);
create index on sound_switches (held_on, id);
create table sound_backups (
  id bigint generated always as identity primary key,
  made_on date not null,
  kept_at text not null check (kept_at <> ''),
  restored_on date check (restored_on >= made_on),
  teacher_id bigint not null references teachers
);
create table sound_links (
  studio_id bigint primary key references studios on delete cascade,
  console text,
  -- 실제 콘솔로 확인한 연결부인지.
  checked boolean not null default false,
  connected boolean not null,
  problem text,
  seen_at timestamptz not null
);
-- 하루의 예배. 다시 시작해도 처음 볼륨과 중지한 채널은 그대로 남는다.
create table sound_services (
  held_on date primary key,
  started_at timestamptz not null,
  started_by bigint not null references teachers,
  ended_at timestamptz
);
create table sound_service_channels (
  held_on date not null references sound_services on delete cascade,
  number int not null,
  base_db double precision not null,
  stopped_at timestamptz,
  reason text,
  primary key (held_on, number)
);
create table sound_moves (
  id bigint generated always as identity primary key,
  held_on date not null references sound_services,
  number int not null,
  from_db double precision not null,
  to_db double precision not null,
  -- sent: 도우미가 가져감. unknown: 가져간 뒤 결과를 알리지 못함. 다시 보내지 않는다.
  state text not null default 'approved' check (state in ('approved', 'sent', 'applied', 'refused', 'expired', 'unknown')),
  problem text,
  approved_by bigint not null references teachers,
  approved_at timestamptz not null,
  check (abs(to_db - from_db) <= 1.01)
);
create index on sound_moves (held_on, id);
