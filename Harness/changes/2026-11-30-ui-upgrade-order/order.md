# 执行顺序（2026-11-30 用户确认）

后续工作按此顺序执行：

1. **推送 main**（批 2a + A5 + 基线）—— 已完成（`e91e65ae` → origin）
2. **UI 优化**：依据 `docs/UI/`（Easy_AI_Plat_UI设计规范与前端改造方案_V1.0.md + UI-task.md），独立分支（`feat/easy-ai-plat-ui-v1`）按 UI-task.md 七个任务实施，完成并验证后提交合并。
3. **批 2b 格式引擎**：UI 完成后启动 —— 引擎选型数据驱动（A5 基准已就绪：Docling vs PaddleOCR 各跑一遍基准，谁的解出块让 hit@3 更高用谁）。

约束（UI-task.md §二）保持不变：不换框架、不引新组件库、不动业务 API/DB/权限机制、保留 /chat 默认入口、内部部署标识仍为 QA-System。
