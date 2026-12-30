-- 토론. 카드와 의견의 번호는 무작위로 만들어 번호로 쓴 순서와 사람을 짐작할 수 없게 한다.
create table discussions (
  id bigint generated always as identity primary key,
  question text not null check (question <> ''),
  -- 바꿀 수 없는 조건.
  limits text[] not null default '{}' check (cardinality(limits) <= 3),
  mode text not null check (mode in ('meeting', 'days')),
  host_id bigint not null references teachers,
  decider_id bigint references teachers,
  stage smallint not null default 1 check (stage between 1 and 5),
  -- 지금 단계가 끝나는 시각.
  due_at timestamptz,
  voting_closed_at timestamptz,
  chosen uuid,
  reason text,
  created_at timestamptz not null default now(),
  check ((chosen is null) = (reason is null)),
  check (stage = 1 or decider_id is not null)
);

create table discussion_people (
  discussion_id bigint not null references discussions on delete cascade,
  teacher_id bigint not null references teachers,
  done_at timestamptz,
  primary key (discussion_id, teacher_id)
);

create table cards (
  id uuid primary key default gen_random_uuid(),
  discussion_id bigint not null references discussions on delete cascade,
  teacher_id bigint not null references teachers,
  text text not null check (text <> ''),
  -- 같은 값을 가진 카드들이 안 하나를 이룬다.
  idea uuid not null default gen_random_uuid(),
  -- 두 축의 위치: 아이들에게 좋은가, 준비가 쉬운가.
  good smallint check (good between 0 and 100),
  easy smallint check (easy between 0 and 100)
);
create index on cards (discussion_id);

-- 배달한 카드. reply가 비어 있으면 아직 의견을 쓰지 않은 것이다.
create table card_deliveries (
  card_id uuid not null references cards on delete cascade,
  teacher_id bigint not null references teachers,
  reply text,
  primary key (card_id, teacher_id)
);
create table card_votes (
  card_id uuid not null references cards on delete cascade,
  teacher_id bigint not null references teachers,
  primary key (card_id, teacher_id)
);
create table worries (
  id uuid primary key default gen_random_uuid(),
  discussion_id bigint not null references discussions on delete cascade,
  idea uuid not null,
  text text not null check (text <> '')
);

-- 해 볼 일과 돌아보기.
create table trials (
  discussion_id bigint primary key references discussions on delete cascade,
  title text not null check (title <> ''),
  owner_id bigint not null references teachers,
  due_on date not null,
  look_for text not null check (look_for <> ''),
  result text check (result in ('keep', 'fix', 'stop')),
  note text not null default ''
);

-- 아이들의 선택. 고른 수만 세고, 누가 어느 기기에서 언제 골랐는지는 저장하지 않는다.
create table polls (
  discussion_id bigint primary key references discussions on delete cascade,
  options jsonb not null check (jsonb_array_length(options) = 3),
  counts int[] not null default '{0,0,0}' check (cardinality(counts) = 3),
  open boolean not null default true
);
create unique index on polls (open) where open;
