"""Milvus 同步 SDK 的超时常量（单点定义，供各 milvus_* 模块共用）。

**为什么必须有**（2026-12-13 实测）：

``pymilvus`` 的 ``Collection.flush()`` **默认不设超时**（``timeout=None``）⇒
服务端迟迟不把 segment 落成 sealed 时，调用线程会**永久阻塞**：

- 本地：integration shard 跑到 ``test_insert_embeddings_dual`` 时卡在
  ``grpc_handler._wait_for_flushed``，半小时无进展（我当时按下 SIGABRT 才
  拿到栈）；
- CI：同一位置触发 pytest 的 faulthandler 5 分钟超时，随后 job 撞 90 分钟
  上限被 cancel ⇒ 失败集合为空 ⇒ 闸门判 UNUSABLE_JOBS。

⇒ flush 必须带超时：超时**抛错**（调用方按 best-effort 降级/重试）远好于把
请求线程或 worker 永久挂死。

阈值取 120s：集成测试的 flush 实测在秒级；120s 足以覆盖「配额排队 + 服务端
抖动」，又不会让线上写路径长时间卡住（写路径本身还有集合级写锁串行化）。
"""

from __future__ import annotations

import os

#: ``Collection.flush()`` / ``delete()`` 等同步 SDK 调用的超时（秒）。
#:
#: 可用 ``MILVUS_FLUSH_TIMEOUT_SECONDS`` 覆盖（CI/本地排查时临时放宽）；
#: 非法值回落到默认，不让配置错误把写路径打挂。
DEFAULT_FLUSH_TIMEOUT_SECONDS = 120.0


def flushTimeoutSeconds() -> float:
    """返回 flush 超时（秒）；环境变量非法时回落默认值。"""
    raw = os.environ.get("MILVUS_FLUSH_TIMEOUT_SECONDS")
    if not raw:
        return DEFAULT_FLUSH_TIMEOUT_SECONDS
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_FLUSH_TIMEOUT_SECONDS
    return value if value > 0 else DEFAULT_FLUSH_TIMEOUT_SECONDS
