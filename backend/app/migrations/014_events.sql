-- 행사 신청. 4번 묶음의 offers, orders, 외부 접수함을 그대로 쓰고 행사에만 필요한 것을 더한다.
alter table events add column ends_on date, add column place text not null default '', add check (ends_on >= held_on);

alter table offers drop constraint offers_kind_check, drop constraint offers_price_check,
  add column event_id bigint unique references events on delete cascade,
  add check (kind in ('book', 'event')), add check ((kind = 'event') = (event_id is not null)),
  add check (price > 0 or (kind = 'event' and price = 0));
create or replace view offer_states as
  select id, kind, name, price, closes_on, note, token, created_at, opened_at, closed_at, forgotten_at,
         case when opened_at is null then 'draft'
              when closed_at is not null or closes_on < current_date then 'closed' else 'open' end as state, event_id
  from offers;

create table event_forms (
  offer_id bigint primary key references offers on delete cascade,
  -- 비어 있으면 정원 없음.
  capacity int check (capacity > 0),
  asks text[] not null default '{}' check (asks <@ array['gender', 'bus', 'allergies', 'medicine']),
  meals_lock_at timestamptz,
  gathering text not null default '',
  supplies text not null default '',
  -- 때마다 보내는 문구. 문구나 일정이 바뀌면 승인이 사라진다(app/event_notices.py).
  notices jsonb not null default '{}',
  approved_by bigint references teachers,
  approved_at timestamptz
);
create table event_meals (
  id bigint generated always as identity primary key,
  event_id bigint not null references events on delete cascade,
  day date not null,
  name text not null check (name <> ''),
  position int not null,
  -- 마감 시각에 고정한 인원. 이름은 없다.
  fixed jsonb
);
create index on event_meals (event_id);
create table event_teachers (
  event_id bigint not null references events on delete cascade,
  teacher_id bigint not null references teachers on delete cascade,
  meals bigint[] not null default '{}',
  primary key (event_id, teacher_id)
);

-- 자리. held: 있음, queued: 대기, offered: 자리가 나서 안내한 뒤 수락을 기다림(정원에 포함).
alter table orders
  add column seat text not null default 'held' check (seat in ('held', 'queued', 'offered')),
  add column queued_at timestamptz,
  add column offered_until timestamptz,
  add column meals bigint[] not null default '{}',
  add check ((seat = 'held') = (queued_at is null)), add check (seat <> 'offered' or offered_until is not null);

-- 묻지 않았거나 답하지 않은 것은 null, 알레르기가 없으면 빈 목록. 건강 정보는 별도 동의가 있을 때만 저장된다.
create table personal.event_answers (
  number bigint primary key references orders on delete cascade,
  gender text check (gender in ('남', '여')),
  bus boolean,
  allergies text[],
  medicine text,
  health_agreed_at timestamptz,
  check ((allergies is null and medicine is null) or health_agreed_at is not null)
);

alter table intake.orders
  add column seat text not null default 'held' check (seat in ('held', 'queued')),
  add column meals bigint[] not null default '{}',
  add column gender text, add column bus boolean, add column allergies text[], add column medicine text,
  add column health_agreed boolean not null default false,
  add check ((allergies is null and medicine is null) or health_agreed);
-- 한 줄에 한 가지 변경: 수량(0이면 취소), 대기 자리의 수락, 끼니.
alter table intake.order_changes alter column quantity drop not null,
  add column accept boolean check (accept), add column meals bigint[],
  add check (num_nonnulls(quantity, accept, meals) = 1);

drop view order_status;
create view order_status as
  select o.number, o.receipt_hash, o.offer_id, o.queued_at, o.offered_until,
         case when o.paid or o.cancelled then o.quantity else coalesce(nullif(q.quantity, 0), o.quantity) end as quantity,
         coalesce(m.meals, o.meals) as meals,
         case when o.paid then 'paid' when o.cancelled or q.quantity = 0 then 'cancelled' when o.seat = 'queued' then 'queued'
              when o.seat = 'offered' and not exists (select from intake.order_changes c where c.number = o.number and c.accept)
                then 'offered'
              when f.price = 0 then 'received' else 'waiting' end as state
  from (
    select n.number, n.receipt_hash, n.offer_id, n.quantity, n.cancelled_at is not null as cancelled, n.seat, n.queued_at,
           n.offered_until, n.meals, exists (select from personal.deposits d where d.order_number = n.number) as paid
      from orders n
    union all
    select number, receipt_hash, offer_id, quantity, false, seat, case when seat = 'queued' then received_at end, null, meals, false
      from intake.orders
  ) o
  join offers f on f.id = o.offer_id
  left join lateral (
    select quantity from intake.order_changes c where c.number = o.number and c.quantity is not null order by c.id desc limit 1
  ) q on true
  left join lateral (
    select meals from intake.order_changes c where c.number = o.number and c.meals is not null order by c.id desc limit 1
  ) m on true;
-- 외부 신청 화면이 읽는 행사 정보. 신청한 사람의 정보는 들어 있지 않다.
create view shown_events as
  select f.offer_id, o.event_id, e.held_on as starts_on, coalesce(e.ends_on, e.held_on) as ends_on, e.place,
         f.capacity, f.asks, f.meals_lock_at, f.gathering, f.supplies
  from event_forms f join offers o on o.id = f.offer_id join events e on e.id = o.event_id;
create view shown_meals as select id, event_id, day, name, position from event_meals;

-- 방과 조. by_hand는 사람이 정한 것이며 초안을 다시 만들어도 지우지 않는다.
create table event_rooms (
  id bigint generated always as identity primary key,
  event_id bigint not null references events on delete cascade,
  kind text not null check (kind in ('room', 'team')),
  name text not null check (name <> ''),
  gender text check (gender in ('남', '여')),
  by_hand boolean not null default false
);
create index on event_rooms (event_id);
create table event_places (
  kind text not null check (kind in ('room', 'team')),
  number bigint not null references orders on delete cascade,
  -- 비어 있으면 사람이 일부러 뺀 아이.
  room_id bigint references event_rooms on delete cascade,
  by_hand boolean not null default false,
  primary key (kind, number)
);

-- 당일 확인. 버스는 담당자가 만들고 끼니는 신청 양식의 것을 쓴다.
create table event_buses (
  id bigint generated always as identity primary key,
  event_id bigint not null references events on delete cascade,
  name text not null check (name <> ''),
  unique (event_id, name)
);
create table event_marks (
  number bigint not null references orders on delete cascade,
  bus_id bigint references event_buses on delete cascade,
  meal_id bigint references event_meals on delete cascade,
  marked_at timestamptz not null default now(),
  marked_by bigint not null references teachers,
  check (num_nonnulls(bus_id, meal_id) = 1), unique (bus_id, number), unique (meal_id, number)
);

create table event_reviews (
  id bigint generated always as identity primary key,
  event_id bigint not null references events on delete cascade,
  teacher_id bigint not null references teachers on delete cascade,
  question text not null check (question in ('good', 'bad', 'next')),
  text text not null check (text <> ''),
  unique (event_id, teacher_id, question)
);

create table event_receipts (
  id bigint generated always as identity primary key,
  event_id bigint not null references events on delete cascade,
  spent_on date not null,
  amount int not null check (amount > 0),
  kind text not null,
  shop text not null default '',
  added_by bigint not null references teachers,
  added_at timestamptz not null default now()
);
create index on event_receipts (event_id);
-- 영수증에는 카드 번호나 이름이 찍힐 수 있어 개인정보 구역에 둔다.
create table personal.receipt_photos (
  receipt_id bigint primary key references event_receipts on delete cascade,
  body bytea not null
);
