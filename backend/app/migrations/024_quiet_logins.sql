-- 새 기기에서는 비밀번호가 틀려도 확인 번호를 묻는다. 그때의 기다림에는 선생님이 없다.
alter table login_waits alter column teacher_id drop not null;
-- 로그인을 마치면 이 아이디로 센 시도를 되돌린다. 카카오로 확인했으면 비어 있다.
alter table login_waits add column login_id text;
-- 입력한 비밀번호가 새 기준에 맞지 않았는지. 로그인을 마친 뒤에만 바꾸기를 권한다.
alter table login_waits add column weak boolean not null default false;
