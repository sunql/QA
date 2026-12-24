"""GOV-01 · **数据 / 本体 / 知识质量联查**（V1.5.1 B 线第三批）。

模块地图
--------
- ``object_key``   统一对象标识（复用 ONT-07 的 ``ontology_object_key``）；
- ``rule_catalog`` **规则清单**（七类 × 规则，口径 SSOT）；
- ``checks``       七类只读检查（只 SELECT，只产标识级证据）；
- ``scanner``      扫描编排（去重 / 派发 / 复检关单 / 复发追溯）；
- ``visibility``   可见范围（计数与明细同尺 ⇒ 无差分泄露）；
- ``queries``      台账查询（明细 / 汇总 / 趋势 / 事件流水）。
"""

from __future__ import annotations
