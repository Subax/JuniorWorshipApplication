-- 보관함에서 연결한 곡의 제목. 곡의 고유번호가 바뀌면 이 제목으로 다시 찾는다.
alter table worship_songs add column linked_title text;
update worship_songs s set linked_title = l.title from studio_library l where l.uuid = s.library_uuid;

-- 이 원고가 바꾸기 전의 곡이나 자료. 원고를 취소하면 되살린다. 초안을 바꾸지 않은 원고는 비어 있다.
alter table manuscripts add column before jsonb;

-- 휴대폰이 읽지 못한 입금 알림의 때. 글은 저장하지 않는다.
create table bank_unread (
  id bigint generated always as identity primary key,
  phone_id bigint not null references bank_phones on delete cascade,
  received_at timestamptz not null
);
create index on bank_unread (phone_id, received_at);

-- 사람이 승인하거나 다시 보낸 안내. 보낼 수 없을 때 거두지 않고 이유를 남긴다.
alter table letters add column by_person boolean not null default false;

-- 신청 화면의 동의 문구에 쓰는 보관 기간.
create or replace view shown_account as
  select value ->> 'bank' as bank, value ->> 'number' as number, value ->> 'holder' as holder, (value ->> 'keep_days')::int as keep_days
  from church_settings where key = 'orders';
