# 맥의 종류와 관계없이 같은 방식으로 실행하기 위한 이미지. 업무 서버, 외부 신청 화면, 작업 처리기가 함께 쓴다.
# 자료, 비밀번호, 얼굴 모델은 이미지에 넣지 않는다.
FROM node:24-trixie-slim AS screens
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --silent
COPY frontend ./
RUN npm run build --silent

# 백업 도구는 데이터베이스와 같은 이미지에서 가져온다. 버전이 다르면 pg_dump가 거절한다.
FROM postgres:18-trixie AS tools
RUN mkdir -p /pg/bin /pg/lib && cp /usr/lib/postgresql/18/bin/pg_dump /usr/lib/postgresql/18/bin/pg_restore /pg/bin/ \
    && ldd /pg/bin/* | awk '$2 == "=>" { print $3 }' | grep -vE '/lib(c|m|resolv)\.so' | sort -u | xargs -I{} cp -L {} /pg/lib/

FROM python:3.13-slim-trixie
COPY --from=tools /pg /opt/pg
RUN echo /opt/pg/lib > /etc/ld.so.conf.d/zz-pg.conf && ldconfig && /opt/pg/bin/pg_dump --version && /opt/pg/bin/pg_restore --version
RUN python -m venv /opt/uv && /opt/uv/bin/pip install -q --no-cache-dir uv==0.14.0
WORKDIR /srv/backend
ENV UV_PYTHON=/usr/local/bin/python3 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 TZ=Asia/Seoul HOME=/tmp
COPY backend/pyproject.toml backend/uv.lock ./
RUN /opt/uv/bin/uv sync --locked --no-dev --no-cache --quiet
ENV PATH=/srv/backend/.venv/bin:/opt/pg/bin:$PATH
COPY backend ./
COPY studio ../studio
COPY --from=screens /src/dist ../frontend/dist
CMD ["uvicorn", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-server-header", "app.main:build"]
