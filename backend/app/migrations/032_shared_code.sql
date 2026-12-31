-- 새 기기 확인 번호는 선생님마다 만들지 않고 하나를 10분 동안 함께 쓴다. 다시 누르면 같은 번호를 보여 주므로 해시 대신 번호를 저장한다.
-- 이 번호만으로는 들어올 수 없고, 비밀번호나 카카오로 본인을 확인한 기기에서만 쓴다.
drop table login_codes;
create table login_codes (
  only_one boolean primary key default true check (only_one),
  code text not null,
  expires_at timestamptz not null
);
-- 비밀번호가 맞은 기기만 확인 번호를 기다린다.
delete from login_waits;
alter table login_waits alter column teacher_id set not null;
alter table login_waits drop column login_id;
alter table login_waits drop column weak;
-- 이미 로그인한 기기에 "다른 기기에서 로그인하고 있습니다"를 알리는 데 쓴다.
alter table login_waits add column device text not null, add column started_at timestamptz not null default now();
