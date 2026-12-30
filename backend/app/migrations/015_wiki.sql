-- AI 사용 기록. 보낸 글과 받은 글은 저장하지 않는다.
create table ai_uses (
  id bigint generated always as identity primary key,
  purpose text not null,
  model text not null,
  teacher_id bigint references teachers on delete set null,
  started_at timestamptz not null default now(),
  -- 보내기 전에는 가장 많이 나올 금액을 잡아 두고, 답을 받으면 실제 사용량으로 바꾼다.
  cost numeric(12, 6) not null check (cost >= 0),
  state text not null default 'sent' check (state in ('sent', 'done', 'failed')),
  input_tokens int,
  output_tokens int
);
create index on ai_uses (started_at);

-- 위키 문장의 근거. 이름과 연락처를 가린 사본이며, 넣은 뒤에는 고치지 않는다. 내용이 바뀌면 새 행을 만든다.
create table wiki_sources (
  id bigint generated always as identity primary key,
  key text not null,
  kind text not null check (kind in ('record', 'review', 'discussion', 'drive', 'note')),
  title text not null,
  text text not null check (text <> ''),
  event_id bigint references events on delete set null,
  created_at timestamptz not null default now()
);
create unique index on wiki_sources (key, md5(text));

create table wiki_pages (
  id bigint generated always as identity primary key,
  kind text not null check (kind in ('event', 'idea', 'place', 'supply', 'lesson')),
  event_id bigint unique references events on delete set null,
  -- 만들기를 실행 취소한 페이지.
  hidden boolean not null default false,
  check (event_id is null or kind = 'event')
);
-- 판본. 번호가 가장 큰 판본이 현재 내용이다. body는 facts와 sentences로 만든 마크다운이다.
create table wiki_revisions (
  page_id bigint not null references wiki_pages on delete cascade,
  revision int not null check (revision > 0),
  title text not null check (title <> ''),
  facts jsonb,
  sentences jsonb not null,
  links bigint[] not null default '{}',
  body text not null,
  change text not null,
  teacher_id bigint not null references teachers,
  saved_at timestamptz not null default now(),
  primary key (page_id, revision)
);
create view wiki_current as
  select p.id, p.kind, p.event_id, r.revision, r.title, r.facts, r.sentences, r.links, r.body, r.change, r.teacher_id, r.saved_at
  from wiki_pages p join lateral (
    select * from wiki_revisions v where v.page_id = p.id order by v.revision desc limit 1
  ) r on true
  where not p.hidden;

-- 저장 전의 초안. 한 행사에 작성 중인 초안은 하나다.
create table wiki_drafts (
  id bigint generated always as identity primary key,
  event_id bigint references events on delete cascade,
  discussion_id bigint references discussions on delete set null,
  body jsonb not null,
  state text not null default 'review' check (state in ('review', 'saved')),
  created_by bigint not null references teachers,
  created_at timestamptz not null default now()
);
create unique index on wiki_drafts (event_id) where state = 'review';
create unique index on wiki_drafts (discussion_id) where state = 'review';

-- 월 1회 점검의 결과. ai_state가 'waiting'이면 하루에 한 번 다시 시도한다.
create table wiki_checks (
  month date primary key,
  findings jsonb not null,
  ai_state text not null check (ai_state in ('waiting', 'done')),
  tried_on date not null
);

-- 공과 나눔지. grades는 [{"grade": 1, "questions": ["..."]}].
create table lesson_sheets (
  id bigint generated always as identity primary key,
  held_on date not null,
  title text not null check (title <> ''),
  passage text not null default '',
  text text not null check (text <> ''),
  grades jsonb not null,
  revision int not null default 1,
  confirmed_revision int,
  confirmed_by bigint references teachers,
  confirmed_at timestamptz,
  created_by bigint not null references teachers,
  created_at timestamptz not null default now()
);
create index on lesson_sheets (held_on);
