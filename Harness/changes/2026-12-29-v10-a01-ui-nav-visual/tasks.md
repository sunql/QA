# V1.0 A01 · tasks

| # | 任务（任务书 §2 / 验收） | 状态 | 证据 / 说明 |
|---|---|---|---|
| T01 | 读取总控/任务书/核查清单/视觉标准/原型/规则；确认 G380 与已合并实现 | PASS | `baseline.md` §1–§2；main `d3d6731a`；#393 在途 |
| T02 | 按 #380 最终 diff + 参考原型复核 DEV-01–20 与既有 58 项台账；已满足项填回归证据，不重造 | PASS | `verification.md` §4–§5；82/82 checks；未改产品代码 |
| T03 | 对真正未满足项最小整改（含 DEV-10/17 的用户口径） | PASS（无新增整改） | DEV-02/15 已由 #381 `cd3eb943`（PR #393）修复、按口径不重复造；DEV-10 WAIT_USER；DEV-17 用户决定保留中文 —— 见 `baseline.md` §3 |
| T04 | 验证七中心 / 29 组 / 页面菜单注册及启用开关（不硬编码数量，以已迁移入口为准） | PASS | `verification.md` §6；实际 7 中心 / 29 组 / 57 唯一页（60 呈现）+ 1 utility；`warnings=0` |
| T05 | 检查路由刷新、返回、当前中心高亮、折叠/展开、菜单权限、无重复透视入口 | PASS | `verification.md` §6.2–§6.3；真实浏览器 + 6 身份矩阵 |
| T06 | 1440×900 实际部署入口测量：64px 通栏、内容基线约 239px、灰缝/标题层级/工具栏/列表首屏/溢出/toast 单发 | PASS | `verification.md` §3；通栏 64px、首排卡片 top=239px；灰缝/标题色为 #381 外部依赖（实测值已登记）；toast 单发沿用 UI-V15-B + 单测 |
| T07 | 反例：缺省/关闭开关、普通用户权限、无横向溢出、无重复弹窗/重复透视入口 | PASS | `verification.md` §6.4–§6.5；ENABLE_NAV_CENTERS=false → 404 `NAV_CENTERS_DISABLED` + 旧壳；AI/编排默认关；未授权路由无高亮 |
| T08 | 普通用户建模入口可见性：验证服务端 403；若越权立即阻断并最小修复 | PASS（无越权；记录 UI-V10 后续） | buyer_proc 可见「新建对象并建模」；`POST business-objects` / `ontology/classes` / `ontology/properties` / `object-workbench fields/kpis` 全 403；`modeling-check` 只读 200（契约） |
| T09 | 1440×900 真实完整截图，附浏览器/角色/路由/缩放/SHA | PASS | `evidence/A01_*.png` + `a01-nav-visual-metrics-d3d6731a.json` + `screenshot-manifest.json` |
| T10 | 开发版页面与后端实际连接；前端单测 + tsc + E2E；后端相关回归 | PASS | `verification.md` §2（tsc 0；vitest 409/4239；E2E 15/15 + 真实 12 行；后端 pytest 316 passed/exit 0） |
| T11 | 既有证据只读保留：不重拍/不覆盖 UI-V15-A/B；不修改历史文件 | PASS | `git status` 仅新增本包目录；未触碰 `docs/nav/**` |
| T12 | i18n 约束：不修改 `frontend/src/i18n/*.ts`；需要新 key 时列清单 | PASS（零诉求） | 本包无新文案；DEV-17 用户决定保留中文 |
| T13 | 六件套 + 分支提交推送（不开 PR、不合并、不生产发布） | PASS | 见 `summary.md` §6（commit/分支/推送结果） |
| T14 | 清理：临时后端/前端进程按需停用；隔离库保留供复检 | PASS | 已停 5182/5183/18002/18003；5173/8000/5180/18000/18001 未触碰；见 `rollback.md` §3 |
