#!/bin/bash
# 生产 Phase 0 只读预检（V1.4 批次 4–7 / 发版标识 1221-v14b47）
# 用法：ssh root@192.168.205.82 'bash -s' < phase0-procheck.sh
# 或：把本文件 scp 到生产机后执行 bash phase0-procheck.sh
# ⚠️ 本脚本**全部只读**（不 recreate / 不 load / 不 tag / 不写文件）

qa_compose() {
  docker-compose -p qa-system \
    --env-file /opt/qa-system/docker/.env \
    -f /opt/qa-system/docker/docker-compose.centos7.yml "$@"
}

echo "##### ① 主机与 Docker 版本"
hostname; cat /etc/centos-release | head -1
docker --version; docker-compose --version

echo
echo "##### ② compose 入口（以 label 为准，不靠 ls 猜）"
docker inspect qa-backend --format '{{index .Config.Labels "com.docker.compose.project.config_files"}}'

echo
echo "##### ③ 配置 + env 插值"
qa_compose config --quiet && echo COMPOSE_OK || echo "COMPOSE_FAIL <<< 停下条件"

echo
echo "##### ④ 镜像引用名（v1 无 --images）"
qa_compose config | grep 'image:'

echo
echo "##### ⑤ backend 镜像的全部消费者（grep -B 12）"
qa_compose config | grep -B 12 'image: qa-backend:offline' | grep -E "container_name|image:|^\s{2}[a-z]" | head -40

echo
echo "##### ⑥ 现役容器与镜像"
qa_compose ps
docker images --format '{{.Repository}}:{{.Tag}} {{.CreatedAt}} {{.ID}}' | grep -E "amd64|qa-backend|qa-system" | head -12

echo
echo "##### ⑦ 现役前端 bundle（记录备用，便于回滚后比对）"
docker exec qa-frontend sh -c 'ls /usr/share/nginx/html/assets/*.js 2>/dev/null | head -5' 2>&1 | head -5

echo
echo "##### ⑧ alembic 版本（★ 关键 = PRE_VER 回滚边界）"
docker exec qa-backend alembic current 2>&1 | tail -2

echo
echo "##### ⑨ health ×2（间隔 3s）"
curl -s -o /dev/null -w "health1 HTTP=%{http_code}\n" http://127.0.0.1:8000/api/v1/health
sleep 3
curl -s -o /dev/null -w "health2 HTTP=%{http_code}\n" http://127.0.0.1:8000/api/v1/health

echo
echo "##### ⑩ 磁盘"
df -h / /home /opt 2>/dev/null | head -6

echo
echo "##### ⑪ 现有 amd64 镜像 tag（确认 1221-v14b47 未被占用）"
docker images --format '{{.Repository}}:{{.Tag}}' | grep -E "1221" || echo "（无同名 tag ⇒ 未被占用 ✓）"

echo
echo "##### ⑫ 三个消费者现役 Image ID（应相同）"
docker inspect qa-backend qa-agent-orchestration-worker qa-document-worker \
  --format '{{.Name}} {{.Image}} {{.State.Status}}' 2>&1 | head -5

echo
echo "##### ⑬ worker 是否有 restart 循环（Restarting ⇒ 中招）"
docker ps -a --format '{{.Names}}\t{{.Status}}' | grep -i worker || echo "（无 worker 容器）"

echo
echo "##### ⑭ 编排 run 状态分布（QUEUED 堆积 ⇒ worker 落后）"
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -t -c "SELECT status, count(*) FROM agent_orchestration_run GROUP BY status"' 2>&1 | tail -8

echo
echo "##### PHASE0_DONE"
