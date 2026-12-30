-- 카메라로 촬영한 얼굴의 방향. 사진 한 장으로 등록한 예전 자료에는 없다.
alter table face.templates add column pose text check (pose in ('front', 'left', 'right', 'up', 'down'));
-- 등록하기 전까지 사진 확인에서 '이 아이가 아님'으로 고친 횟수. 등록한 뒤에 늘어난 만큼만 재촬영을 권할 때 센다.
alter table face.templates add column wrong_before int not null default 0;
