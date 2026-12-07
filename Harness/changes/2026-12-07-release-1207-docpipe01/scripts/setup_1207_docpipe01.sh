#!/usr/bin/env bash
# 1207-docpipe01 Phase 3.1+3.2 —— compose 合入两个新服务段 + .env 追加
# 幂等（重复执行自动跳过已完成步骤）；失败自动还原备份。
# 完成后人工执行 Phase 3.3 起的预迁移与容器切换（见 runbook）。
set -euo pipefail

DOCKER_DIR=/opt/qa-system/docker
COMPOSE=$DOCKER_DIR/docker-compose.centos7.yml
ENV_FILE=$DOCKER_DIR/.env
TS=$(date +%Y%m%d_%H%M)
BLOCKS=/tmp/qa-1207-docpipe01-service-blocks.yml

qa_compose() {
  docker-compose -p qa-system --env-file "$ENV_FILE" -f "$COMPOSE" "$@"
}

# ---------- ① 生成两个服务段（落 /tmp，便于事后审计） ----------
# 生产三件套对齐（2026-11-23 实证）：env_file / seccomp=unconfined / certs 挂载。
# 不设 depends_on：worker 是纯轮询进程、sidecar 挂了应降级 —— healthy 条件反而增加失败面。
cat > "$BLOCKS" <<'EOF'

  # ===== document-worker（1207-docpipe01 新增：异步文档处理 Worker，与 backend 同镜像）=====
  # 三件套缺一报错都不直白：seccomp 缺 ⇒ 线程 EPERM；certs 缺 ⇒ LLM/embedding Errno 2；
  # MINIO 三键缺 ⇒ 每个任务 readSourceBytes 失败重试至 FAILED。
  # Worker 不检查 DOCUMENT_ASYNC_ENABLED：开关只拦新入口，已受理任务必须消费。
  document-worker:
    profiles:
      - document
    image: qa-backend:offline
    command: ["python", "-m", "app.workers.document_worker"]
    container_name: qa-document-worker
    restart: unless-stopped
    security_opt:
      - seccomp=unconfined
    env_file:
      - .env
    environment:
      MINIO_ENDPOINT: qa-objects:9000
      MINIO_ROOT_USER: ${MINIO_ROOT_USER:?MINIO_ROOT_USER 必须显式配置}
      MINIO_ROOT_PASSWORD: ${MINIO_ROOT_PASSWORD:?MINIO_ROOT_PASSWORD 必须显式配置}
    volumes:
      - /opt/qa-system/docker/certs:/etc/qa-certs:ro
      - ./fonts:/app/fonts:ro,z
    extra_hosts:
      - "host.docker.internal:host-gateway"

  # ===== parse-engine（1207-docpipe01 新增：PDF/OCR sidecar，独立镜像）=====
  # 有意不挂 env_file：无鉴权服务不接秘密（暴露面考量，与仓库 compose 同口径）。
  # seccomp 必须放开：CentOS7 内核 3.10，torch/paddle 建线程必需。
  # 不映射宿主端口：仅 compose 网络内可达（worker 经 http://parse-engine:8100）。
  parse-engine:
    profiles:
      - parse-engine
    platform: linux/amd64
    image: qa-parse-engine:latest
    container_name: qa-parse-engine
    restart: unless-stopped
    security_opt:
      - seccomp=unconfined
    environment:
      PARSE_PAGE_TIMEOUT_S: ${PARSE_PAGE_TIMEOUT_S:-20}
      PARSE_DOC_TIMEOUT_S: ${PARSE_DOC_TIMEOUT_S:-600}
      PARSE_MAX_PAGES: ${PARSE_MAX_PAGES:-400}
      PARSE_DPI: ${PARSE_DPI:-150}
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8100/health"]
      interval: 30s
      timeout: 10s
      retries: 5
      start_period: 30s
EOF

# ---------- ② compose 合入（幂等；插入到第一个顶层非 services 键之前 = 仍在 services: 内） ----------
if grep -q '^  document-worker:' "$COMPOSE" && grep -q '^  parse-engine:' "$COMPOSE"; then
  echo "[setup] ② compose 两段已存在，跳过"
else
  cp "$COMPOSE" "$COMPOSE.bak_$TS"
  echo "[setup] ② 备份：$COMPOSE.bak_$TS"

  awk -v blocks="$(cat "$BLOCKS")" 'BEGIN{inserted=0}
    inserted==0 && /^[A-Za-z]/ && $0 !~ /^services:/ { printf "%s\n", blocks; inserted=1 }
    { print }
    END { if (inserted==0) printf "%s\n", blocks }
  ' "$COMPOSE" > "$COMPOSE.new"

  if ! mv "$COMPOSE.new" "$COMPOSE"; then
    echo "[setup] ⛔ mv 失败"; exit 1
  fi

  if qa_compose config --quiet; then
    echo "[setup] ② COMPOSE_OK（合入后插值校验通过）"
  else
    echo "[setup] ⛔ 合入后 config 校验失败 —— 还原备份"
    cp "$COMPOSE.bak_$TS" "$COMPOSE"
    exit 1
  fi
  # 新段就位确认
  grep -n '^  document-worker:\|^  parse-engine:' "$COMPOSE" | sed 's/^/[setup]     /'
fi

# ---------- ③ .env 追加（先改 .env 后 recreate；禁改既有行） ----------
cp "$ENV_FILE" "$ENV_FILE.bak_$TS"
APPENDED=0
if ! grep -q '^DOCUMENT_ASYNC_ENABLED=' "$ENV_FILE"; then
  printf '\n# ===== 1207-docpipe01：文档异步管线 =====\nDOCUMENT_ASYNC_ENABLED=true\n' >> "$ENV_FILE"
  echo "[setup] ③ 追加 DOCUMENT_ASYNC_ENABLED=true"
  APPENDED=1
else
  CUR=$(grep '^DOCUMENT_ASYNC_ENABLED=' "$ENV_FILE" | tail -1)
  echo "[setup] ③ DOCUMENT_ASYNC_ENABLED 已存在：$CUR（须为 =true，否则手工改）"
fi
if ! grep -q '^PARSE_ENGINE_URL=' "$ENV_FILE"; then
  echo 'PARSE_ENGINE_URL=http://parse-engine:8100' >> "$ENV_FILE"
  echo "[setup] ③ 追加 PARSE_ENGINE_URL=http://parse-engine:8100"
  APPENDED=1
else
  CUR=$(grep '^PARSE_ENGINE_URL=' "$ENV_FILE" | tail -1)
  echo "[setup] ③ PARSE_ENGINE_URL 已存在：$CUR"
fi
# DOCUMENT_VECTOR_COLLECTION 守卫：本批必须保持 v1（不设）；若已存在则报警（人工裁决）
if grep -q '^DOCUMENT_VECTOR_COLLECTION=' "$ENV_FILE"; then
  echo "[setup] ⚠️ .env 已有 DOCUMENT_VECTOR_COLLECTION（本批口径 = 不设/保持 v1）——人工核对后再继续"
  grep '^DOCUMENT_VECTOR_COLLECTION=' "$ENV_FILE"
fi
[ "$APPENDED" -eq 1 ] && echo "[setup] ③ .env 备份：$ENV_FILE.bak_$TS"

# ---------- ④ 完成提示 ----------
echo "[setup] ✅ Phase 3.1/3.2 完成。下一步按 runbook 顺序人工执行："
echo "    3.3 显式预迁移：docker run --rm --network qa-system_default --env-file $ENV_FILE \\"
echo "         qa-system-backend:amd64-1207-docpipe01 alembic upgrade head   # 预期 24 条 Running upgrade → 0198"
echo "    3.4 时间戳回填：qa_compose exec backend python -m scripts.backfill_job_timestamps"
echo "    3.5 起 sidecar：qa_compose --profile parse-engine up -d --no-build --no-deps parse-engine"
echo "    3.6 重建 backend+编排worker：qa_compose up -d --no-build --no-deps --force-recreate backend agent-orchestration-worker"
echo "    3.7 起 document-worker：qa_compose --profile document up -d --no-build --no-deps document-worker"
echo "    3.8 重建 frontend：qa_compose up -d --no-build --no-deps --force-recreate frontend"
