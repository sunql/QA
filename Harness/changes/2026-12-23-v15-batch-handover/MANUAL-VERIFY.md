# V1.5 / V1.5.1 手工验证手册（本地栈）

> 用途：参照本文逐项验证本批 18 个任务包的界面与接口行为。
> **本文的「期望」来自各包归档的场景组（C01–C09 / 11 项矩阵）**，即「验收判据」，不是对界面的像素级描述；
> 界面具体呈现以实际渲染为准（按钮文案、位置可能随实现微调），**判据不变**。
> 环境：本地栈（`http://localhost:5173` 前端 / `http://localhost:8000` 后端），镜像 = main `85d85138`+`958d3513`，迁移 **0232 (head)**。

---

## 0. 准备

### 0.1 确认栈状态
```bash
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system
curl -s -o /dev/null -w "health=%{http_code}\n" http://localhost:8000/api/v1/health   # 期望 200
docker exec qa-backend sh -c 'alembic current'      # 期望 0232 (head)
docker exec qa-backend sh -c 'alembic heads'        # 期望只有 1 行
docker ps --format '{{.Names}}\t{{.Image}}' | grep -E 'qa-backend|worker|qa-frontend'
# 期望：三个后端消费者 image_id 相同；frontend 另一个
```

### 0.2 开关状态（决定哪些界面有内容）
`docker/.env` 中本批已开启（容器内需 recreate 才生效）：
```
ENABLE_ANSWER_SAMPLES=true      ENABLE_CHAT_ANALYSIS=true
ENABLE_ONTOLOGY_MODELING=true   ENABLE_GOV_QUALITY_SCAN=true
ENABLE_OPS_METRICS=true         ENABLE_AI_APP_DESIGNER=true
ENABLE_AI_APPLICATIONS=true     ENABLE_OPEN_API_DOMAIN_PORT=true
```
**故意未开**（用于验证「默认关 = 行为不变」）：`ENABLE_SEMANTIC_QUERY`（C4）、`ENABLE_KNOWLEDGE_DRAFT`（草稿写路径）、`ENABLE_ONTOLOGY_ACTIONS`（沙箱）。

### 0.3 登录
本机 `AUTH_MODE=real` ⇒ **无 Bearer 一律 403**（这是正常的鉴权表现，不是功能故障）。
浏览器登录后取 token，供 curl 自检：
```bash
# 浏览器登录后从 DevTools / localStorage 取 accessToken
export TOKEN='<你的 accessToken>'
AUTH=(-H "Authorization: Bearer $TOKEN")
```

### 0.4 采购真值（口径基线，固定日 2026-12-14，单位「件」）
| 样本 | 组织/订单行 | 供应商 | 承诺日 | 订购/收货 | 正确结果 |
|---|---|---|---|---|---|
| D1 | A / PO01-10 | 甲 | 12-13 | 100，收 40+30 | 逾期 30 |
| D2 | A / PO01-20 | 甲 | 12-14 | 50，收 10 | **今天到期 ⇒ 不算逾期** |
| D3 | A / PO02-10 | 乙 | 12-12 | 60，收 60 | 已结清 |
| D4 | A / PO03-10 | 乙 | 无 | 20，收 0 | **缺日期 ⇒ 单列异常，不计入逾期** |
| D5 | B / PO01-10 | 甲 | 12-12 | 100，收 20 | 逾期 80，**A 看不见** |
| D6 | A / PO04-10 | 乙 | 12-11 | 80，收 60、冲销 10 | 逾期 30 |
| D7 | A / PO05-10 | 乙 | 12-10 | 20，收 0 | **已关闭 ⇒ 排除** |

**期望合计**：组织 A = **2 行 60 件**；追问供应商甲 = **1 行 30 件**；A+B = **3 行 140 件**。
**生产口径**：同期间同工厂同单位两行计划 100/50，完成 80/30 ⇒ **110/150 = 73.33%**（**不能平均行比例**：平均会得 75%）。

---

## 1. `/chat` —— 回答卡片 / 图表 / 证据 / 下钻 / 反馈（INT-03、CHAT-01、CHAT-02）

**入口**：`http://localhost:5173/chat`

| # | 步骤 | 期望（判据） |
|---|---|---|
| 1.1 | 提问一个能命中采购口径的问题（如「组织 A 的逾期多少件」），看回答区 | 回答被渲染成**回答卡片**，分区分隔：**结论 / 指标 / 数据时点 / 筛选范围 / 证据**；指标数值与 §0.4 一致 |
| 1.2 | 看指标区 | 数值 = 服务端返回（**前端不做算术**）；分母为 0 时显示 **「无数据」**而非 0% |
| 1.3 | 看图表区 | 时间序列⇒趋势图、分类比较⇒条形图；**单位不可比时回退表格**（不强行画图） |
| 1.4 | 翻页 / 改筛选 | **翻页不改变总量**（第 2 页 total 仍是 3、指标仍是 140） |
| 1.5 | 点证据区 | 证据与结论**分离显示**；点开能看到引用文档片段 |
| 1.6 | 对答案做反馈（点赞/点踩/写原因） | 反馈**关联 executionId**；缺执行号 / 自报 actor / 非法评分 ⇒ **422** |
| 1.7 | 断流/失败场景 | 流式**中断不显示「最终成功」**；请求失败**不伪造卡片** |
| 1.8 | 撤权场景（需管理员改该用户行级授权后重试） | 旧引用**打不开**（403 ⇒ 只显示「已失权」）；明细只剩新范围；**响应体不出现 140** |
| 1.9 | 「标准响应样本」面板（页面顶部，由 `ENABLE_ANSWER_SAMPLES` 控制） | 面板可见；样本端点未开时 404 |
| 1.10 | 下钻面板 | ⚠ **需问答负载带「业务对象码 / 指标键」才出现入口**（CHAT-01 已登记缺口）；出现后可下钻到行，**保留筛选** |

**curl 自检**（带 token）：
```bash
curl -s "${AUTH[@]}" http://localhost:8000/api/v1/answer-samples/capabilities | head -c 300
curl -s "${AUTH[@]}" -X POST http://localhost:8000/api/v1/chat-analysis/favorites \
  -H 'Content-Type: application/json' \
  -d '{"title":"A的逾期","question":"逾期多少","filters":{}}' | head -c 300
# 收藏只存「问题 + 筛选定义」，**不含结果**；重开时按当前权限重查
```

---

## 2. `/ontology` —— 多视图画布 / 影响预览 / 建模候选（ONT-07、ONT-08）

**入口**：`http://localhost:5173/ontology`

| # | 步骤 | 期望 |
|---|---|---|
| 2.1 | 打开本体页 | **多视图**：列表 / 卡片 / 层级树 / 画布**同一套对象标识**（同一对象在四视图里指向同一实体） |
| 2.2 | 画布上拖对象、连线 | 关系方向与基数可编辑；右侧可看**属性 / 物理映射 / 关联知识** |
| 2.3 | 建一条**继承环**（A 的父是 B、B 的父是 A） | **被拦截**（`CYCLIC_INHERITANCE`），提示指向环 |
| 2.4 | 把子类挂到**不存在/已失效**的父类 | **被拦截**（`MISSING_REFERENCE`） |
| 2.5 | 重复建同编码 | **被拦截**（`DUPLICATE_CODE`） |
| 2.6 | 基于**过期修订**提交 | **被拦截**（`STALE_REVISION`） |
| 2.7 | 建**合法业务环**（非继承环，如订单↔收货） | **不被拦**（`ok=true`）⇒ 只查继承环，不误伤业务环 |
| 2.8 | 只读账号看画布 | **看不到受限节点/边**；无写入口 |
| 2.9 | 影响预览 | 改前/改后差异可见；**生效版在草稿期间不变** |
| 2.10 | 落盘后重开 | 层级边逐条一致；**生效父类一个都没变**（草稿隔离） |

**curl 自检**：
```bash
curl -s "${AUTH[@]}" -X POST http://localhost:8000/api/v1/ontology-modeling/runs \
  -H 'Content-Type: application/json' -d '{}' | head -c 300
```
⚠ **已知限制**：语义关系连线**不能落草稿**（INT-02 草稿类型只覆盖类/属性）⇒ 返回 409 `ONT07_EDIT_NOT_DRAFTABLE`（**这是已登记的契约缺口，不是回归**）。

---

## 3. `/data-quality` —— 质量联查面板（GOV-01）

**入口**：`http://localhost:5173/data-quality`

| # | 步骤 | 期望 |
|---|---|---|
| 3.1 | 打开页面 | 新增**质量联查面板**：问题列表 / 责任人 / 批次 / 整改 / 复检 / 趋势 |
| 3.2 | 发起扫描（`ENABLE_GOV_QUALITY_SCAN`） | 扫遍数据/本体/文档/指标/知识五域；**非 admin ⇒ 403** |
| 3.3 | 同一对象 + 同一规则 + 同一版本**扫两次** | **只出现一条未解决问题**（去重键 = 对象+规则+版本） |
| 3.4 | 七类问题各造一正一反样本 | 数据空值/重复、资产责任缺失、本体孤立/失效映射、文档过期/解析失败、向量版本错位、指标依赖失效、回答证据缺失 —— 都能被扫出 |
| 3.5 | **未运行** vs **零问题** | 两者**分开显示**（未运行 ≠ 0 个问题）；某域扫描出错 ⇒ **该域不记零也不关单** |
| 3.6 | 修复问题后**复检** | 问题**关闭**；再次出现 ⇒ **复发重开**同一问题（**不新建**），前序历史保留 |
| 3.7 | 失权用户看面板 | **不能通过计数反推隐藏对象**（计数不泄露） |

---

## 4. `/ops-dashboard` —— 运营指标聚合（OPS-01）

**入口**：`http://localhost:5173/ops-dashboard`

| # | 步骤 | 期望 |
|---|---|---|
| 4.1 | 打开面板 | 指标：问答量 / 活跃用户 / 无答案 / 检索命中 / SQL 成功率 / 响应时间 / Token / 成本，按**应用·版本·模型·期间**切分 |
| 4.2 | 同一批含**重试·取消·拒绝·降级·多次模型调用**的执行 | **问答量按 executionId 去重**；**Token 按每次真实调用逐次计量**（重试不漏计） |
| 4.3 | 空期间 | 显示 **「无数据」**（三个比率值 null），**不显示 0%** |
| 4.4 | 重放一次正式评测 | **正式分母按唯一题数**（重复执行**不重复入题**） |

**curl 自检**：
```bash
curl -s "${AUTH[@]}" http://localhost:8000/api/v1/ops-metrics/summary | head -c 400
curl -s "${AUTH[@]}" http://localhost:8000/api/v1/ops-metrics/dictionary | head -c 200
```

---

## 5. `/retrieval-evals` —— 反馈闭环（OPS-01）

**入口**：`http://localhost:5173/retrieval-evals`

| # | 步骤 | 期望 |
|---|---|---|
| 5.1 | 打开评测页 | 新增**反馈面板**：反馈关联执行号 ⇒ 问题归因 / 争议裁定 / 题目审批 / 版本对比 / 修复重放 / 关闭 |
| 5.2 | 登记**未批准**样本并尝试正式重放 | **409 `CASE_NOT_APPROVED`** ⇒ 未批准样本不进正式分母 |
| 5.3 | 重放后看原案件 | `firstFailureNote` / 归属包**仍在**；事件流含 归因/批准/重放登记 |
| 5.4 | 版本对比 | 差异以数值呈现（调用数 / 延迟 / Token） |

---

## 6. `/status` —— 服务健康看板（OPS-02，常驻无开关）

**入口**：`http://localhost:5173/status`

| # | 步骤 | 期望 |
|---|---|---|
| 6.1 | 打开健康页 | 13 项探针：PG/Milvus/MinIO/Neo4j/外部数据源/LLM/Embedding/文档队列/索引延迟/后台任务/备份/迁移/服务版本 |
| 6.2 | 看状态标记 | **五态**：正常/异常/**未知**/**未配置**/**停用**；**未知 ≠ 正常**（未知不显示绿） |
| 6.3 | 停用一个可选组件（如 Neo4j） | 显示**停用**，**不误判全站故障**（required 全正常 ⇒ 站点正常） |
| 6.4 | 制造一次异常（如停 Milvus） | 探测报**异常**；**恢复后**转正常，并记录**最近成功时间** |
| 6.5 | 观察告警 | 同一异常**只告警一次**（去重）；恢复正常**发一次恢复通知**；**未知/未配置/停用不关闭告警周期**（缺数据不当恢复） |
| 6.6 | 看告警正文 | **不含**口令、连接串、密钥（响应只留 `host:port`） |

---

## 7. `/admin/ai-applications` —— 应用设计器八步向导（APP-01、P1-08）

**入口**：`http://localhost:5173/admin/ai-applications`

| # | 步骤 | 期望 |
|---|---|---|
| 7.1 | 点新建应用 | 打开**八步向导**：基本信息 → 本体对象 → 知识及指标 → 模型提示词 → 获准工具 → 角色 → 试运行评测 → 发布 |
| 7.1a | **新建对话框** | 除「应用稳定键 / 名称」外，还有「**负责人**」「**组织范围**」两个选择项；负责人候选来自**系统人员**，组织范围候选来自**系统组织**（下拉，不是自由文本） |
| 7.1b | 创建后看卡片 | 负责人 / 组织范围显示**刚选的值**（不再是「负责人空 / 全组织」）；组织范围留空才显示「全组织」 |
| 7.2 | 每步选择 | **只能选已获准资源**；**不能手填连接串 / 任意 SQL / 脚本 / 未批准工具**（输入即拒） |
| 7.3 | 提示词里写 `jdbc:…password=` | 被拒（凭据不入清单）；写 `SELECT…FROM` | 被拒 |
| 7.4 | 中途退出再进入 | **步骤恢复**；保存为草稿 |
| 7.5 | 复制已发布应用 | **另起新草稿**，原应用仍是已发布（**不覆盖**） |
| 7.6 | 重复保存 | **不重复发布**（版本表只有 1 行） |
| 7.7 | 两个管理员**同时**发布 | **只有一个成功**（另一个 409 版本冲突） |
| 7.8 | 资源失效 / 模型停用 | **无法上线**（预览阶段即报，**清单零写入**） |

### 7.9 「还没填完」与「填错了」的区别（2026-12-25 新增判据）

**判据的来源**：预览接口把两类问题分开报 —— **未填**（还没走到那一步）不阻断，**填错 / 资源失效**当场阻断。

| # | 步骤 | 期望 |
|---|---|---|
| 7.9.1 | 第 1 步什么都不填，直接点「下一步」 | **能往下走**（提示「待维护」清单，但**不阻断**）—— 第 7 步才需要选查询口径 |
| 7.9.2 | 看「问题清单」区块 | **清单要显示得出来**（字段 / 原因 / 处理建议）；⚠ 早期版本这里**空白**，因为接口 422 且前端把 `details` 丢了 |
| 7.9.3 | 填了**非法**查询口径（枚举外的值）/ 引用**已停用**的工具 | **当场阻断**，并指出是哪个字段 |
| 7.9.4 | 一路走到「发布」 | **任何未解决问题（含「待维护」）都被拦住** —— 发布的闸门不放宽 |
| 7.9.5 | 走完八步但仍缺查询口径就点发布 | **拒绝发布**；清单里能看到 `query.kind` 这一条 |

---

## 8. `/discovery-review` —— 建模候选溯源与处置（ONT-08）

**入口**：`http://localhost:5173/discovery-review`

| # | 步骤 | 期望 |
|---|---|---|
| 8.1 | 发起提取（选授权表/文档） | 产出候选：对象/属性/主外键/术语别名/指标文档关联/业务说明/规则候选 |
| 8.2 | 看每条候选 | 显示**来源 · 理由 · 冲突 · 相似对象** |
| 8.3 | 无来源的候选 | **不给「接受」**（后端会 409） |
| 8.4 | 接受一条 | **只生成草稿**（生效版不变）；草稿可到 `/ontology` 画布查看 |
| 8.5 | 驳回一条 | **拒绝历史保留**；重复提取**不制造同版重复候选** |
| 8.6 | 撤权后再看 | **不可查看受限依据** |
| 8.7 | 规则候选 | **只交 RULE-01 审阅**，本界面不发布规则 |

---

## 9. 附录 A：端点速查（带 token 期望 200 / 403 视鉴权）

| 能力 | 端点 | 开关 |
|---|---|---|
| 标准样本 | `GET /api/v1/answer-samples/capabilities` | ANSWER_SAMPLES |
| 分析收藏 | `GET/POST /api/v1/chat-analysis/favorites` | CHAT_ANALYSIS |
| 建模候选 | `POST /api/v1/ontology-modeling/runs`、`/candidates/{id}/accept|modify|merge|reject` | ONTOLOGY_MODELING |
| 质量扫描 | `POST /api/v1/governance/quality/scan`、`GET /governance/quality/issues` | GOV_QUALITY_SCAN |
| 运营指标 | `GET /api/v1/ops-metrics/{summary,dictionary,executions}` | OPS_METRICS |
| 反馈闭环 | `GET/POST /api/v1/ops-feedback/*` | OPS_METRICS |
| 健康报告 | `GET /api/v1/ops-health/{report,probes,alerts}` | 常驻 |
| 应用管理 | `GET/POST /api/v1/ai-applications` | AI_APPLICATIONS |
| 应用设计器 | `POST /api/v1/ai-applications/design/*` | AI_APP_DESIGNER |
| 开放面 | `POST /api/v1/open/apps/{appId}/query` | OPEN_API_DOMAIN_PORT + AI_APPLICATIONS |
| 草稿层 | `/api/v1/knowledge-drafts/*` | KNOWLEDGE_DRAFT（**故意未开** ⇒ 404） |
| C4 查询 | `POST /api/v1/semantic/query/plan` | SEMANTIC_QUERY（**故意未开**） |

## 10. 附录 B：已知非回归项（验证时不要误判为缺陷）
1. **采购本体绑定 seed 失败** —— THBI 源表 `DWD_PURCHASE_ORDER_DTL` 缺 `LINE_STATUS` 等状态列 ⇒ **既有缺口**；待到货/到货跟踪/基地过滤按 **fail-closed** 拒绝（不猜组织与关闭状态）。
2. **开放面无对象可查** —— `ai_applications` 表**无行**（无已发布应用）⇒ 需先建应用再验。
3. **`/chat` 下钻入口不出现** —— 问答负载缺「业务对象码 / 指标键」（CHAT-01 已登记缺口）。
4. **语义关系连线无法落草稿** —— 409 `ONT07_EDIT_NOT_DRAFTABLE`（INT-02 草稿类型只覆盖类/属性）。
5. **无凭据时一律 403** —— 本机 `AUTH_MODE=real`；**404 = 路由未注册（开关关）**，**403 = 已注册但未鉴权**。

## 11. 附录 C：验证完的收尾
```bash
# 恢复「默认关」基线（还原 docker/.env 并重建 backend）
cp ~/qa-local-backups/docker.env.<时间戳>.bak docker/.env
docker compose -f docker/docker-compose.yml up -d --no-build --force-recreate backend
```
