#!/bin/bash
# B1–B5 生产**只读**核对（V1.4 批次 4–7 · 待裁决清单 B 类）
#
# 用法（在生产机 root@192.168.205.82 上）：
#   bash prod-readonly-check-B.sh            # 输出到 stdout
#   bash prod-readonly-check-B.sh > /tmp/B.out 2>&1
#
# ⚠️ **全程只读**：只跑仓内已验证的 *plan / dry-run / inventory* 脚本，
#    **不**执行任何 apply / backfill / 建集合 / 写表动作。
#    「补录写操作」需单独审批 + 备份（不在本脚本范围）。

set -u

qa_compose() {
  docker-compose -p qa-system \
    --env-file /opt/qa-system/docker/.env \
    -f /opt/qa-system/docker/docker-compose.centos7.yml "$@"
}

hr() { echo; echo "==================== $* ===================="; }

hr "B1-① 调度身份盘点（inventory）"
docker exec qa-backend python -m scripts.v14_d01_identity_inventory inventory \
  --evidence-dir /tmp/v14_b_identity 2>&1 | tail -40
echo "--- 证据文件 ---"
docker exec qa-backend sh -c 'ls -la /tmp/v14_b_identity 2>/dev/null; for f in /tmp/v14_b_identity/*.json; do echo "### $f"; cat "$f"; echo; done' 2>&1 | tail -60

hr "B1-② 调度身份补录预演（plan，只读不写）"
docker exec qa-backend python -m scripts.p0_01_schedule_identity_audit plan \
  --output /tmp/v14_b_schedule_plan.json 2>&1 | tail -20
docker exec qa-backend sh -c 'cat /tmp/v14_b_schedule_plan.json 2>/dev/null' 2>&1 | tail -60

hr "B2 资产歧义核对（dry-run，只读）"
docker exec qa-backend python -m scripts.p0_01_asset_key_backfill dry-run \
  --output /tmp/v14_b_asset_dryrun.json 2>&1 | tail -20
docker exec qa-backend sh -c 'cat /tmp/v14_b_asset_dryrun.json 2>/dev/null' 2>&1 | tail -60

hr "B3 凭据现状盘点（**只列 id/名称/启用态，绝不打印明文 key**）"
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "
SELECT id, name, provider_type, model_name, dimension, is_active,
       (api_key_encrypted IS NOT NULL) AS has_key
FROM embedding_provider ORDER BY id;"' 2>&1 | tail -20
echo "（旧 key 是否已吊销属**外部动作**⇒ 需凭据负责人回执，本脚本只给现状。）"

hr "B4 多副本 / 灰度 / 失效传播观测"
echo "--- 现役容器（副本数）---"
qa_compose ps 2>&1 | tail -20
echo "--- 编排 run 状态分布（QUEUED 堆积 ⇒ worker 落后）---"
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "
SELECT status, count(*) FROM agent_orchestration_run GROUP BY status ORDER BY 2 DESC;"' 2>&1 | tail -15
echo "--- worker 重启计数（>0 ⇒ 曾 restart 循环）---"
for c in qa-agent-orchestration-worker qa-document-worker; do
  printf "%-34s %s\n" "$c" "$(docker inspect "$c" --format '{{.RestartCount}} {{.State.Status}}' 2>/dev/null)"
done

hr "B5 登录限流：FORWARDED_ALLOW_IPS 是否配置（**只输出配置与否**）"
if docker exec qa-backend sh -c 'printenv FORWARDED_ALLOW_IPS' 2>/dev/null | grep -q .; then
  echo "FORWARDED_ALLOW_IPS：**已配置**（本脚本不打印其值）"
else
  echo "FORWARDED_ALLOW_IPS：**未配置** ⇒ client.host 恒为反代容器 IP ⇒ 登录端点「每 IP 限流」实为全局限流"
fi
echo "--- nginx 真实客户端 IP 头（只查是否透传 X-Forwarded-For）---"
docker exec qa-frontend sh -c 'grep -rlE "X-Forwarded-For|real_ip" /etc/nginx/ 2>/dev/null | head -5' 2>&1 | tail -6

hr "B5-② 当前生产 alembic 版本（= 发版 PRE_VER 候选）"
docker exec qa-backend alembic current 2>&1 | tail -2

hr "B6 文档删除授权缺口（**代码事实已确认**，此处只查生产该路由是否已注册）"
echo "--- DELETE /api/v1/documents/{id} 的路由状态（期望：已注册但仅挂登录守卫）---"
docker exec qa-backend sh -c 'curl -s -o /dev/null -w "DELETE /api/v1/documents/x => HTTP=%{http_code}\n" -X DELETE http://127.0.0.1:8000/api/v1/documents/x' 2>&1 | tail -3
echo "（期望 401/403 = 有守卫；若 405/404 = 该路由不存在。**缺密级校验** 是代码事实，不由本脚本判定。）"

hr "PROD_READONLY_CHECK_B_DONE"
