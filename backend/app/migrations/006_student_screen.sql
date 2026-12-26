-- 학생용 화면으로 바꾼 기기. 다시 로그인하기 전까지 교사 기능을 쓸 수 없다.
alter table sessions add column student_screen boolean not null default false;
