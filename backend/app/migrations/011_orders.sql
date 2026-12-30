-- 신청받는 일. QT책 한 호가 한 건이다. 다음 묶음의 행사도 kind를 더해 같은 표를 쓴다.
create table offers (
  id bigint generated always as identity primary key,
  kind text not null check (kind in ('book')),
  name text not null check (name <> ''),
  price int not null check (price > 0),
  closes_on date not null,
  note text not null default '',
  -- 단톡방에 공유하는 링크. 화면에서 다시 보여 주므로 그대로 저장한다.
  token text not null unique,
  created_by bigint not null references teachers,
  created_at timestamptz not null default now(),
  opened_at timestamptz,
  closed_at timestamptz,
  -- 보관 기한이 지나 신청자의 이름과 연락처를 지운 때.
  forgotten_at timestamptz
);
create view offer_states as
  select id, kind, name, price, closes_on, note, token, created_at, opened_at, closed_at, forgotten_at,
         case when opened_at is null then 'draft'
              when closed_at is not null or closes_on < current_date then 'closed' else 'open' end as state
  from offers;

-- 신청. 이름과 연락처는 개인정보 구역에 따로 둔다. 번호는 외부 접수함에서 정해지며 모든 신청에서 하나뿐이다.
create table orders (
  number bigint primary key,
  offer_id bigint not null references offers,
  -- 보호자가 본인 신청을 여는 링크.
  receipt_hash bytea not null unique,
  quantity int not null check (quantity > 0),
  ordered_at timestamptz not null,
  cancelled_at timestamptz,
  handed_at timestamptz,
  handed_by bigint references teachers
);
create index on orders (offer_id);
create table personal.order_people (
  number bigint primary key references orders on delete cascade,
  child_name text not null,
  grade int not null,
  phone text not null,
  student_id bigint references students on delete set null
);

-- 입금. 원문, 잔액, 계좌번호는 저장하지 않는다. 상태는 order_number와 decided_by로 정해진다(app/deposits.py).
create table personal.deposits (
  id bigint generated always as identity primary key,
  paid_at timestamptz not null,
  -- 거래 내역 파일에 날짜만 있으면 false.
  has_time boolean not null default true,
  amount int not null check (amount > 0),
  payer text not null,
  -- 휴대폰이 보낸 알림의 고유값. 파일에서만 확인한 입금은 비어 있다.
  alert_key bytea unique,
  -- 같은 알림이 두 번 왔을 수 있어 사람이 확인해야 한다.
  doubt boolean not null default false,
  order_number bigint references orders,
  decided_by bigint references teachers,
  decided_at timestamptz,
  recorded_at timestamptz not null default now()
);
create index on personal.deposits (order_number);

-- 입금 알림을 전달하는 휴대폰.
create table bank_phones (
  id bigint generated always as identity primary key,
  name text not null check (name <> ''),
  code_hash bytea unique,
  code_expires_at timestamptz,
  key_hash bytea unique,
  linked_at timestamptz,
  seen_at timestamptz,
  created_at timestamptz not null default now()
);

-- 보낼 편지함. 받는 사람의 번호는 발송할 때 개인정보 구역에서 읽는다.
create table letters (
  id bigint generated always as identity primary key,
  key text not null unique,
  order_number bigint not null references orders on delete cascade,
  template text not null,
  variables jsonb not null,
  -- unsure: 보냈는지 알 수 없음. 사람이 확인하기 전에는 다시 보내지 않는다.
  state text not null check (state in ('draft', 'waiting', 'sending', 'sent', 'failed', 'unsure', 'cancelled')),
  reason text,
  approved_by bigint references teachers,
  send_after timestamptz,
  started_at timestamptz,
  sent_at timestamptz,
  created_at timestamptz not null default now()
);
create index on letters (send_after) where state in ('waiting', 'sending');

-- 외부 접수함. 외부 서버는 넣기만 하고, 업무 서버가 옮긴 뒤 비운다.
create schema intake;
create table intake.orders (
  number bigint generated always as identity primary key,
  receipt_hash bytea not null unique,
  offer_id bigint not null references offers,
  child_name text not null,
  grade int not null,
  phone text not null,
  quantity int not null check (quantity > 0),
  received_at timestamptz not null default now()
);
create table intake.order_changes (
  id bigint generated always as identity primary key,
  number bigint not null,
  -- 0이면 취소.
  quantity int not null check (quantity >= 0),
  received_at timestamptz not null default now()
);
create table intake.bank_links (
  code_hash bytea primary key,
  key_hash bytea not null unique,
  received_at timestamptz not null default now()
);
create table intake.bank_alerts (
  id bigint generated always as identity primary key,
  phone_id bigint not null,
  kind text not null check (kind in ('deposit', 'unread', 'signal')),
  received_at timestamptz not null default now(),
  alert_key bytea,
  paid_at timestamptz,
  amount int,
  payer text,
  check (kind <> 'deposit' or (alert_key is not null and paid_at is not null and amount > 0 and payer is not null))
);

-- 외부 서버가 읽는 것. 이름, 연락처, 입금자명은 들어 있지 않다.
create view shown_account as
  select value ->> 'bank' as bank, value ->> 'number' as number, value ->> 'holder' as holder
  from church_settings where key = 'orders';
create view order_status as
  select o.number, o.receipt_hash, o.offer_id, coalesce(nullif(c.quantity, 0), o.quantity) as quantity,
         case when o.paid then 'paid' when o.cancelled or c.quantity = 0 then 'cancelled' else 'waiting' end as state
  from (
    select n.number, n.receipt_hash, n.offer_id, n.quantity, n.cancelled_at is not null as cancelled,
           exists (select from personal.deposits d where d.order_number = n.number) as paid
      from orders n
    union all
    select number, receipt_hash, offer_id, quantity, false, false from intake.orders
  ) o
  left join lateral (
    select quantity from intake.order_changes c where c.number = o.number order by c.id desc limit 1
  ) c on not o.paid and not o.cancelled;
create view bank_codes as
  select id as phone_id, code_hash from bank_phones p
  where code_expires_at > now() and not exists (select from intake.bank_links l where l.code_hash = p.code_hash);
create view bank_keys as
  select id as phone_id, key_hash from bank_phones where key_hash is not null
  union all
  select p.id, l.key_hash from intake.bank_links l join bank_phones p using (code_hash);
