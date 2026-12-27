"""GOV-01 · **数据 / 本体 / 知识质量联查**（V1.5.1 B 线第三批）。

模块地图
--------
- ``object_key``   统一对象标识（复用 ONT-07 的 ``ontology_object_key``）；
- ``rule_catalog`` **规则清单**（七类 × 规则，口径 SSOT）；
- ``checks``       七类只读检查（只 SELECT，只产标识级证据）；
- ``scanner``      扫描编排（去重 / 派发 / 复检关单 / 复发追溯）；
- ``visibility``   可见范围（计数与明细同尺 ⇒ 无差分泄露）；
- ``queries``      台账查询（明细 / 汇总 / 趋势 / 事件流水）；
- ``linkage``      反馈 ↔ 问题受权回链（``gov01-quality-link/v1``；D3/B4 共用）；
- ``context``      问题详情上下文（获准原运行 / 复检结果 / admin 反馈回链）。
"""

from __future__ import annotations
