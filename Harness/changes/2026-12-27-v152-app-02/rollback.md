# V1.5.2 第二批首轮 · A6 · APP-02｜回退（rollback）

## 1. 回退原则（T08）

- **优先回退入口提交**（本包本地分支 `feat/v152-a6` 的代码提交），恢复原首页与 `/chat`（`HomeDashboardPage` / `ChatPage`
  回到基线行为：无「我的 AI 应用」卡片、无问答模式选择器/深链、无应用模式）。
- **不直接关闭全局开关 `ENABLE_AI_APPLICATIONS` 作为页面回退手段**：该开关同时影响管理发布、设计器、运行面与开放面等其他消费者。
- 保留**已发布应用配置、授权、版本、审计、会话与运行历史**：本包零迁移、零数据写入/清理脚本，回退代码不影响既有数据。
- 清理浏览器本地选择状态：应用模式**不写 localStorage**（无正文/授权/会话指针落盘）；回退后仅需清 URL 上的 `?appKey=`，
  以及通用模式既有的 `qa:chat:*` 键（由既有登出/登录逻辑处理）。
- 如只回退前端：后端新增的 `/api/v1/me/ai-applications` 与 `/{appKey}/sessions`（list）/`/{appKey}/sessions/{sessionId}/runs`
  为只读增量端点，保持 `ENABLE_AI_APPLICATIONS` 开关门控，无数据副作用，可保留待下次回归。
- 若出现越权：立即停止受影响路径（保留开关关闭或回退代码），按安全流程上报。

## 2. 回退操作（本地分支）

```bash
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v152-a6
# 1) 查看本包提交
git log --oneline fac5c55f..HEAD
# 2) 回退入口/实现提交（按实际提交号；保留变更归档文档可单独回退 docs 提交）
git revert <feat(app02) 提交号> [<docs(app02) 提交号>]
# 或整分支放弃（未 push/未合并时，由负责人决定）：
# git checkout fac5c55f -- <改动文件> ...  （不推荐；优先 revert 保留历史）
```

本包**无 alembic 迁移**，回退无需 `alembic downgrade`；无新增表/列/数据。

## 3. 回退后复测（必须执行）

1. **通用提问**：`/chat` 默认通用模式可发送（走 `/chat/stream`），历史面板/导出正常；无 `?appKey=` 时无应用选择器。
2. **管理发布**：管理员仍可在 `/api/v1/ai-applications` 创建/校验/发布/灰度/撤灰/回退/停用；
   普通用户仍无法访问管理 GET（403）。
3. **撤权后旧链接**：撤销授权后，原应用 `?appKey=` 链接（若回退仅前端则回到通用问答；若保留后端则 403/不可用提示）；
   直接调用旧接口 `GET /{appKey}/resolve`、`GET /sessions/{id}`、`GET /runs/{id}`、`GET /runs/{id}/evidence` 仍拒绝（403/404）。
4. **他人会话**：跨用户/跨应用访问会话/运行/证据仍 404/403，列表索引 `total=0` 或 403。
5. **灰度/撤灰**：新解析按受众命中，撤灰后只走稳定版。
6. **回归**：首页其他 7 块、收藏、通用问答无回归；`git diff --check`；既有 `test_v15_int_04_apps.py` /
   `test_v152_app02_entry.py`（若保留后端）与前端 `ChatPage`/`HomeDashboardPage`/`i18n` 测试通过。

## 4. 回退失败/不确定时的处置

- 回退后若看到旧应用内容残留：检查是否来自通用 `chatStore` 的历史回放（`qa:chat:lastSessionId:*`）——按「清陈旧
  localStorage 指针」处理；应用模式本身无本地持久化。
- 若目录接口 5xx 导致首页卡片错误：属于独立卡片降级，不影响其他首页块；必要时关闭开关使 `/me` 路由回到 404（前端隐藏入口）。
- 出现任何越权迹象：停止受影响路径并上报 D2 / 安全负责人，不代签。
