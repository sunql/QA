#!/usr/bin/env python3
"""Q4-B09 菜单管理与授权写路径联合验收（真实后端，纯标准库）。

范围
----
* NAV-04（仅补验收证据）：管理树真实读写 + **非法变更被拒绝后读回**。
* NAV-R06（仅补验收证据）：真实服务管理写入 / 撤权 / 移动。

硬约束
------
* 全部请求打**隔离后端**（默认 ``http://127.0.0.1:8019`` ⇒ 5434
  ``qa_metadata_test_q4b09``）；**绝不**指向 5433。
* 每条负例都必须验证「拒绝后状态未变」：树摘要 + 授权摘要 + 收藏摘要前后一致。
* 不代签、不改产品代码；本脚本只调后端 API，并在隔离库上做**可回滚**写动作。

探针
----
所有写动作都落在本包专用库的探针节点上（``group.q4b09*`` / ``item.q4b09*``），
脚本结束时全部删除，并把树/授权/收藏三类摘要与初始快照逐项比对。

用法
----
    python3 -I tools/check_menu_auth_write_q4b09.py \
        --base-url http://127.0.0.1:8019 \
        --snapshot-before evidence/fixture_snapshot_before.json \
        --json-out evidence/menu_auth_write_q4b09.json

退出码
------
    0 = 全部断言通过；1 = 有断言失败；2 = 环境/输入缺失。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ADMIN = "admin"           # DB 用户，角色 admin（可写）
LIMITED = "demo_quality"  # DB 用户，角色 user（受限）

ROLE_USER_ID = 36          # roles.code = 'user'
ORG_QUALITY_ID = 2         # organizations.code = 'quality'
USER_LIMITED_ID = 37       # users.username = 'demo_quality'

#: 探针节点（全部在结束时删除并复核摘要）。
PROBE_GROUP = "group.q4b09probe"        # 深度 2：挂中心下
PROBE_PAGE = "item.q4b09probe"          # 深度 3：页面，挂 PROBE_GROUP 下
PROBE_PAGE_DEEP = "item.q4b09probedeep"  # 拟挂页面下（深度 4，应被拒）
CYCLE_A = "group.q4b09cyclea"
CYCLE_B = "group.q4b09cycleb"
RACE_A = "group.q4b09racea"
RACE_B = "group.q4b09raceb"
RACE_C = "group.q4b09racec"
PROBE_ORG = "q4b09probeorg"

RESULTS: list[dict[str, Any]] = []


# --------------------------------------------------------------------------- #
# 断言记录
# --------------------------------------------------------------------------- #
def check(caseId: str, title: str, ok: bool, expected: str, actual: str,
          evidence: str = "", concern: str = "") -> bool:
    RESULTS.append({
        "id": caseId,
        "title": title,
        "ok": bool(ok),
        "expected": expected,
        "actual": actual,
        "evidence": evidence,
        "concern": concern,
    })
    mark = "OK  " if ok else "FAIL"
    print(f"{mark} {caseId} {title}")
    if not ok:
        print(f"       预期：{expected}")
        print(f"       实测：{actual}")
    if concern:
        print(f"       备注：{concern}")
    return bool(ok)


# --------------------------------------------------------------------------- #
# HTTP（纯标准库）
# --------------------------------------------------------------------------- #
class Client:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")

    def request(self, method: str, path: str, body: Any = None,
                user: str = ADMIN) -> tuple[int, Any]:
        url = f"{self.base}{path}"
        data = None
        headers = {"X-User-Id": user, "Accept": "application/json"}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8")
            try:
                payload = json.loads(raw) if raw else None
            except json.JSONDecodeError:
                payload = raw
            return exc.code, payload
        except urllib.error.URLError as exc:
            return 0, f"{type(exc).__name__}: {exc}"

    def get(self, path: str, user: str = ADMIN) -> tuple[int, Any]:
        return self.request("GET", path, None, user)

    def post(self, path: str, body: Any, user: str = ADMIN) -> tuple[int, Any]:
        return self.request("POST", path, body, user)

    def put(self, path: str, body: Any, user: str = ADMIN) -> tuple[int, Any]:
        return self.request("PUT", path, body, user)

    def delete(self, path: str, user: str = ADMIN) -> tuple[int, Any]:
        return self.request("DELETE", path, None, user)


def errText(payload: Any) -> str:
    if isinstance(payload, dict):
        parts = [payload.get("error"), payload.get("detail"), payload.get("message")]
        text = " | ".join(str(p) for p in parts if p)
        if text:
            return text
        return str(payload)
    return str(payload)


# --------------------------------------------------------------------------- #
# 摘要（树 / 授权 / 收藏）—— 用于「拒绝后状态未变」逐例比对
# --------------------------------------------------------------------------- #
def treeRows(client: Client) -> list[dict[str, Any]]:
    status, payload = client.get("/api/v1/menu-config/admin")
    if status != 200 or not isinstance(payload, list):
        raise RuntimeError(f"读取管理扁平行失败：status={status} payload={payload!r}")
    return payload


def treeDigest(rows: list[dict[str, Any]]) -> str:
    normalized = sorted(
        (
            r["code"], r.get("parentCode"), r.get("path"), r.get("visible"),
            r.get("sortOrder"), r.get("labelKey"),
        )
        for r in rows
    )
    return hashlib.sha256(json.dumps(normalized, ensure_ascii=False).encode()).hexdigest()[:16]


def grantsDigest(client: Client) -> str:
    payload: list[Any] = []
    for path in (f"/api/v1/roles/{ROLE_USER_ID}/permissions",
                 f"/api/v1/users/{USER_LIMITED_ID}/permissions",
                 f"/api/v1/organizations/{ORG_QUALITY_ID}/permissions"):
        payload.append((path, *client.get(path)))
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str).encode()
    ).hexdigest()[:16]


def favoritesDigest(client: Client) -> str:
    status, body = client.get("/api/v1/home/favorites", user=LIMITED)
    return hashlib.sha256(
        json.dumps([status, body], ensure_ascii=False, sort_keys=True, default=str).encode()
    ).hexdigest()[:16]


def treeSummary(client: Client) -> dict[str, str]:
    return {
        "tree": treeDigest(treeRows(client)),
        "grants": grantsDigest(client),
        "favorites": favoritesDigest(client),
    }


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def run(base: str, snapshotPath: Path) -> int:
    client = Client(base)
    print(f"目标后端：{client.base}\n")

    # ---------- 0) 环境前置 ----------
    status, payload = client.get("/api/v1/menu-config/navigation")
    if status != 200:
        print(f"FAIL 环境前置：GET /menu-config/navigation → {status} {errText(payload)}")
        return 2
    centers = payload.get("centers") or []
    warnings = payload.get("warnings") or []
    print(f"INFO 导航：{len(centers)} 中心，warnings={len(warnings)}")
    check("B09-ENV-01", "隔离后端可达且七中心导航开启（ENABLE_NAV_CENTERS）",
          status == 200 and len(centers) == 7,
          "200 且 centers=7", f"status={status} centers={len(centers)}",
          evidence=f"GET {client.base}/api/v1/menu-config/navigation")
    check("B09-ENV-02", "导航告警全为契约预期 OUTSIDE_CENTER（旧根保留）",
          bool(warnings) and all(w.get("reason") == "OUTSIDE_CENTER" for w in warnings),
          "全部 OUTSIDE_CENTER",
          f"{len(warnings)} 条，reason 集合={sorted({w.get('reason') for w in warnings})}",
          evidence="GET /api/v1/menu-config/navigation 的 warnings")

    # ---------- 1) 初始摘要 ----------
    before0 = treeSummary(client)
    print(f"INFO 初始摘要：{before0}\n")

    # ---------- 2) 管理树真实读写（NAV-04 正例） ----------
    status, created = client.post("/api/v1/menu-config", {
        "code": PROBE_GROUP, "labelKey": "q4b09.probe.group",
        "parentCode": "center.ops", "sortOrder": 9901,
    })
    check("B09-MENU-01", "创建分组（POST /menu-config）成功",
          status == 201, "201 Created", f"{status} {errText(created)}",
          evidence=f"POST /api/v1/menu-config {PROBE_GROUP}")

    rows = treeRows(client)
    parent1 = next((r.get("parentCode") for r in rows if r["code"] == PROBE_GROUP), None)
    check("B09-MENU-02", "创建后读回：分组挂在指定中心下",
          parent1 == "center.ops", "parentCode=center.ops", f"parentCode={parent1}",
          evidence="GET /api/v1/menu-config/admin")

    # 跨级移动：group 从 center.ops 移到 center.qa
    status, moved = client.put(f"/api/v1/menu-config/{PROBE_GROUP}",
                                {"parentCode": "center.qa"})
    check("B09-MENU-03", "跨级移动（改父级，跨中心）成功",
          status == 200, "200 OK", f"{status} {errText(moved)}",
          evidence=f"PUT /api/v1/menu-config/{PROBE_GROUP} {{parentCode:center.qa}}")

    rows = treeRows(client)
    parent1b = next((r.get("parentCode") for r in rows if r["code"] == PROBE_GROUP), None)
    check("B09-MENU-04", "移动后读回：新父级一致（刷新回读）",
          parent1b == "center.qa", "parentCode=center.qa", f"parentCode={parent1b}",
          evidence="GET /api/v1/menu-config/admin（重新拉取）")

    status, tree = client.get("/api/v1/menu-config/tree")

    def findNode(nodes: list[dict[str, Any]], code: str) -> dict[str, Any] | None:
        for node in nodes:
            if node.get("code") == code:
                return node
            hit = findNode(node.get("children") or [], code)
            if hit:
                return hit
        return None

    node = findNode(tree, PROBE_GROUP) if isinstance(tree, list) else None
    check("B09-MENU-05", "管理树（/tree）读回含新分组且父级正确",
          node is not None and node.get("parentCode") == "center.qa",
          "tree 中 parentCode=center.qa",
          f"found={node is not None} parentCode={(node or {}).get('parentCode')}",
          evidence="GET /api/v1/menu-config/tree")

    # 契约形状（实测确认）：中心(1) → 分组(2) → 页面(3)；
    # 分组**不能**挂在分组之下（DIRECTORY_DEPTH：「目录节点不能嵌套到第 3 层」）。
    status, page = client.post("/api/v1/menu-config", {
        "code": PROBE_PAGE, "labelKey": "q4b09.probe.page",
        "parentCode": PROBE_GROUP, "path": "/q4b09-probe", "sortOrder": 9904,
    })
    check("B09-MENU-06", "创建页面节点（深度 3，契约上限内）成功",
          status == 201, "201 Created", f"{status} {errText(page)}",
          evidence=f"POST /api/v1/menu-config {PROBE_PAGE}")

    # 成环用例：契约形状（分组只能挂中心）使「成环」在 API 路径不可构造。
    # 这里实测最接近的构造尝试（分组挂到另一个分组下），记录实际生效的规则。
    client.post("/api/v1/menu-config", {
        "code": CYCLE_A, "labelKey": "q4b09.cycle.a",
        "parentCode": "center.ops", "sortOrder": 9905})
    client.post("/api/v1/menu-config", {
        "code": CYCLE_B, "labelKey": "q4b09.cycle.b",
        "parentCode": "center.ops", "sortOrder": 9906})
    status, cycleSetup = client.put(f"/api/v1/menu-config/{CYCLE_B}",
                                    {"parentCode": CYCLE_A})
    check("B09-MENU-07", "成环构造尝试（分组挂到分组下）被前置规则拒绝",
          status == 422, "422（目录节点不可嵌套到第 3 层）",
          f"{status} {errText(cycleSetup)}",
          evidence=f"PUT /api/v1/menu-config/{CYCLE_B} {{parentCode:{CYCLE_A}}}",
          concern="成环（CYCLE）在当前契约形状下不可构造 ⇒ CYCLE 分支为纵深防御，"
                  "实测生效的是 DIRECTORY_DEPTH")

    # 删除守卫用例的靶子：动态挑「有授权」与「有收藏但无授权」的叶子。
    allRows = treeRows(client)
    grantedLeaf = next(
        (r["code"] for r in allRows if r.get("path") and r.get("hasGrants")), None)
    favoriteOnlyLeaf = next(
        (r["code"] for r in allRows
         if r.get("path") and r.get("favoriteCount", 0) > 0 and not r.get("hasGrants")),
        None)
    check("B09-MENU-08", "删除守卫用例靶子可用（存在有授权叶子 / 有收藏叶子）",
          grantedLeaf is not None and favoriteOnlyLeaf is not None,
          "至少各一个",
          f"granted={grantedLeaf} favoriteOnly={favoriteOnlyLeaf}",
          evidence="GET /api/v1/menu-config/admin 的 hasGrants / favoriteCount 字段")

    # ---------- 3) 非法变更逐例：拒绝 + 读回未变（NAV-04 核心） ----------
    negativeCases: list[dict[str, Any]] = [
        {
            "id": "B09-NEG-01", "title": "成环构造尝试：分组挂到另一个分组下（被拒）",
            "action": lambda: client.put(f"/api/v1/menu-config/{CYCLE_A}",
                                         {"parentCode": CYCLE_B}),
            "expectStatus": 422, "expectIn": "目录",
            "concern": "契约形状（分组只能挂中心）使真正成环不可构造；"
                       "此处记录实际生效的前置规则（DIRECTORY_DEPTH）",
        },
        {
            "id": "B09-NEG-02", "title": "孤儿：父级不存在（被拒）",
            "action": lambda: client.put("/api/v1/menu-config/item.chat",
                                         {"parentCode": "group.q4b09doesnotexist"}),
            "expectStatus": 404, "expectIn": "不存在", "concern": "",
        },
        {
            "id": "B09-NEG-03", "title": "层级越界：叶子挂到叶子下（深度 4 > 3 被拒）",
            "action": lambda: client.post("/api/v1/menu-config", {
                "code": PROBE_PAGE_DEEP, "labelKey": "q4b09.probe.toodeep",
                "parentCode": "item.chat", "path": "/q4b09-probe-deep"}),
            "expectStatus": 422, "expectIn": "父级必须是目录节点",
            "concern": "实测命中的是「父级必须是目录节点」；MAX_MENU_DEPTH(TOO_DEEP) 规则"
                       "在 API 路径被前置规则先行拦截 ⇒ 属纵深防御",
        },
        {
            "id": "B09-NEG-04", "title": "非法路径：path 不以 / 开头（被拒）",
            "action": lambda: client.post("/api/v1/menu-config", {
                "code": "item.q4b09badpath", "labelKey": "q4b09.probe.badpath",
                "parentCode": PROBE_GROUP, "path": "q4b09-bad-path"}),
            "expectStatus": 422, "expectIn": "path", "concern": "",
        },
        {
            "id": "B09-NEG-05", "title": "占用删除：删除含子项的中心（被拒）",
            "action": lambda: client.delete("/api/v1/menu-config/center.ops"),
            "expectStatus": 409, "expectIn": "子项", "concern": "",
        },
        {
            "id": "B09-NEG-06", "title": "占用删除：删除被授权引用的叶子（被拒）",
            "action": lambda: client.delete(f"/api/v1/menu-config/{grantedLeaf}"),
            "expectStatus": 409, "expectIn": "授权", "concern": "",
        },
        {
            "id": "B09-NEG-07", "title": "占用删除：删除被收藏引用的叶子（被拒）",
            "action": lambda: client.delete(f"/api/v1/menu-config/{favoriteOnlyLeaf}"),
            "expectStatus": 409, "expectIn": "收藏", "concern": "",
        },
        {
            "id": "B09-NEG-08", "title": "目录改页面：分组补 path（被拒）",
            "action": lambda: client.put(f"/api/v1/menu-config/{PROBE_GROUP}",
                                         {"path": "/q4b09-probe"}),
            "expectStatus": 422, "expectIn": "目录", "concern": "",
        },
        {
            "id": "B09-NEG-09", "title": "页面清空 path（被拒）",
            "action": lambda: client.put("/api/v1/menu-config/item.chat", {"path": None}),
            "expectStatus": 422, "expectIn": "path", "concern": "",
        },
        {
            "id": "B09-NEG-10", "title": "父级类型非法：分组挂到叶子下（被拒）",
            "action": lambda: client.post("/api/v1/menu-config", {
                "code": "group.q4b09underpage", "labelKey": "q4b09.probe.underpage",
                "parentCode": "item.chat"}),
            "expectStatus": 422, "expectIn": "父级必须是目录节点", "concern": "",
        },
    ]

    for case in negativeCases:
        before = treeSummary(client)
        status, payload = case["action"]()
        after = treeSummary(client)
        rejected = status == case["expectStatus"]
        unchanged = before == after
        text = errText(payload)
        detailOk = (case["expectIn"] == "") or (case["expectIn"] in text)
        check(case["id"], case["title"],
              rejected and unchanged and detailOk,
              f"HTTP {case['expectStatus']} 且拒绝后摘要不变（tree/grants/favorites）",
              f"HTTP {status}；摘要 {before} → {after}；detail={text[:180]}",
              evidence="拒绝后再次 GET /menu-config/admin + 三类授权/收藏摘要比对",
              concern=case.get("concern", "") if rejected and unchanged else
              ("拒绝码不符" if not rejected else "拒绝后状态发生变化"))

    # ---------- 3b) 并发旧版本：并发写入的串行化与「按最新状态重算后拒绝」 ----------
    # 说明：菜单写路径**没有乐观锁版本号**（menu_config 无 version/etag 列），
    # 并发安全靠「事务级 advisory lock + 提交后全量校验」——
    # 第二个写请求在第一个提交后**基于最新状态重算**，若其意图在新状态下非法则 422。
    # 下面两例分别覆盖「并发均合法（串行化、最终态唯一）」与「并发冲突（一个被拒）」。
    client.post("/api/v1/menu-config", {
        "code": RACE_A, "labelKey": "q4b09.race.a",
        "parentCode": "center.ops", "sortOrder": 9907})
    client.post("/api/v1/menu-config", {
        "code": RACE_B, "labelKey": "q4b09.race.b",
        "parentCode": "center.qa", "sortOrder": 9908})
    client.post("/api/v1/menu-config", {
        "code": RACE_C, "labelKey": "q4b09.race.c",
        "parentCode": "center.ops", "sortOrder": 9909})

    def treeShape(client: Client) -> dict[str, Any]:
        rows = treeRows(client)
        byCode = {r["code"]: r for r in rows}

        def hasCycle() -> bool:
            for code in byCode:
                local: set[str] = set()
                cur: str | None = code
                while cur is not None:
                    if cur in local:
                        return True
                    local.add(cur)
                    cur = (byCode.get(cur) or {}).get("parentCode")
            return False

        def depthOf(code: str) -> int:
            depth = 0
            cur: str | None = code
            while cur is not None:
                depth += 1
                cur = (byCode.get(cur) or {}).get("parentCode")
            return depth

        orphans = [r["code"] for r in rows
                   if r.get("parentCode") and r["parentCode"] not in byCode]
        return {
            "cycle": hasCycle(),
            "maxDepth": max((depthOf(c) for c in byCode), default=0),
            "orphans": orphans,
            "parentOf": {r["code"]: r.get("parentCode") for r in rows},
        }

    # 3b-1：同一页面并发移到两个不同分组（两者各自合法）
    client.post("/api/v1/menu-config", {
        "code": "item.q4b09racepage", "labelKey": "q4b09.race.page",
        "parentCode": RACE_A, "path": "/q4b09-race-page", "sortOrder": 9910})
    outcomesA: dict[str, int] = {}

    def raceMoveTo(name: str, parent: str) -> None:
        status, _ = client.put("/api/v1/menu-config/item.q4b09racepage",
                               {"parentCode": parent})
        outcomesA[name] = status

    t1 = threading.Thread(target=raceMoveTo, args=("->B", RACE_B))
    t2 = threading.Thread(target=raceMoveTo, args=("->C", RACE_C))
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    shapeA = treeShape(client)
    finalParent = shapeA["parentOf"].get("item.q4b09racepage")
    okRaceA = (
        sorted(outcomesA.values()) == [200, 200]
        and finalParent in (RACE_B, RACE_C)
        and not shapeA["cycle"]
        and shapeA["maxDepth"] <= 3
        and not shapeA["orphans"]
    )
    check("B09-NEG-11", "并发写同一节点到两个合法父级：串行化执行、最终态唯一且树合法",
          okRaceA,
          "两个 200，最终父级为其中一个，树无环/无孤儿/深度 ≤ 3",
          f"statuses={sorted(outcomesA.values())} outcomes={outcomesA} "
          f"finalParent={finalParent} cycle={shapeA['cycle']} "
          f"maxDepth={shapeA['maxDepth']} orphans={shapeA['orphans']}",
          evidence="两个并发 PUT /menu-config/item.q4b09racepage（不同父级）+ 事后树形检测",
          concern="菜单写路径无乐观锁版本号 ⇒ 「旧版本」不是独立错误码，"
                  "而是「基于最新状态重算后非法即 422」")

    # 3b-2：并发「移动页面进分组」与「删除该分组」⇒ 恰好一个被拒
    client.post("/api/v1/menu-config", {
        "code": "item.q4b09racepage2", "labelKey": "q4b09.race.page2",
        "parentCode": RACE_A, "path": "/q4b09-race-page-2", "sortOrder": 9911})
    outcomesB: dict[str, int] = {}

    def raceMoveIn() -> None:
        status, _ = client.put("/api/v1/menu-config/item.q4b09racepage2",
                               {"parentCode": RACE_B})
        outcomesB["move"] = status

    def raceDelete() -> None:
        status, _ = client.delete(f"/api/v1/menu-config/{RACE_B}")
        outcomesB["delete"] = status

    t1 = threading.Thread(target=raceMoveIn)
    t2 = threading.Thread(target=raceDelete)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    shapeB = treeShape(client)
    okRaceB = (
        sorted(outcomesB.values())[0] in (200, 204)
        and sorted(outcomesB.values())[1] in (404, 409)
        and not shapeB["cycle"]
        and shapeB["maxDepth"] <= 3
        and not shapeB["orphans"]
    )
    check("B09-NEG-12", "并发「移入分组」与「删除该分组」：恰好一个被拒且无部分写入",
          okRaceB,
          "一个成功、一个被拒（404/409），最终树合法",
          f"outcomes={outcomesB} cycle={shapeB['cycle']} maxDepth={shapeB['maxDepth']} "
          f"orphans={shapeB['orphans']}",
          evidence="并发 PUT（移入分组）+ DELETE（删分组）+ 事后树形检测",
          concern="失败方的拒绝码取决于提交顺序（分组先删 ⇒ 404；页面先移入 ⇒ 409 含子项）")

    # ---------- 4) 授权写路径（NAV-R06） ----------
    # 4.1 谁能写
    status, payload = client.put(f"/api/v1/users/{USER_LIMITED_ID}/permissions",
                                  {"menuCodes": ["item.chat"]}, user=LIMITED)
    check("B09-AUTH-01", "受限账号写授权被拒（403）",
          status == 403, "403 Forbidden", f"{status} {errText(payload)}",
          evidence=f"PUT /api/v1/users/{USER_LIMITED_ID}/permissions as {LIMITED}")
    status, payload = client.get("/api/v1/menu-config/admin", user=LIMITED)
    check("B09-AUTH-02", "受限账号读管理面被拒（403）",
          status == 403, "403 Forbidden", f"{status} {errText(payload)}",
          evidence=f"GET /api/v1/menu-config/admin as {LIMITED}")
    status, payload = client.put(f"/api/v1/roles/{ROLE_USER_ID}/permissions",
                                  {"menuCodes": []}, user=LIMITED)
    check("B09-AUTH-03", "受限账号写角色授权被拒（403）",
          status == 403, "403 Forbidden", f"{status} {errText(payload)}",
          evidence=f"PUT /api/v1/roles/{ROLE_USER_ID}/permissions as {LIMITED}")

    # 4.2 角色维度：写 → 读回
    status, roleBefore = client.get(f"/api/v1/roles/{ROLE_USER_ID}/permissions")
    originalRoleCodes = list(roleBefore.get("menuCodes") or []) if isinstance(roleBefore, dict) else []
    targetRoleCodes = sorted(set(originalRoleCodes) | {"item.chat", PROBE_PAGE})
    status, payload = client.put(f"/api/v1/roles/{ROLE_USER_ID}/permissions",
                                  {"menuCodes": targetRoleCodes})
    check("B09-AUTH-04", "角色维度授权写入成功（set-replace）",
          status == 204, "204 No Content", f"{status} {errText(payload)}",
          evidence=f"PUT /api/v1/roles/{ROLE_USER_ID}/permissions")
    status, roleAfter = client.get(f"/api/v1/roles/{ROLE_USER_ID}/permissions")
    readBack = sorted(roleAfter.get("menuCodes") or []) if isinstance(roleAfter, dict) else []
    check("B09-AUTH-05", "角色授权读回与写入完全一致",
          status == 200 and readBack == sorted(targetRoleCodes),
          f"读回 == 写入（{len(targetRoleCodes)} 码）",
          f"status={status} 读回 {len(readBack)} 码，写入 {len(targetRoleCodes)} 码",
          evidence=f"GET /api/v1/roles/{ROLE_USER_ID}/permissions")

    # 4.3 无隐式级联扩权：改角色授权不得改动用户/组织的直接授权
    userBefore = client.get(f"/api/v1/users/{USER_LIMITED_ID}/permissions")[1]
    orgBefore = client.get(f"/api/v1/organizations/{ORG_QUALITY_ID}/permissions")[1]
    client.put(f"/api/v1/roles/{ROLE_USER_ID}/permissions", {"menuCodes": originalRoleCodes})
    userAfter = client.get(f"/api/v1/users/{USER_LIMITED_ID}/permissions")[1]
    orgAfter = client.get(f"/api/v1/organizations/{ORG_QUALITY_ID}/permissions")[1]
    directSame = (userBefore.get("directGrants") == userAfter.get("directGrants")
                  and userBefore.get("organizationGrants") == userAfter.get("organizationGrants"))
    check("B09-AUTH-06", "无隐式级联扩权：改角色授权不改动用户/组织的直接授权",
          directSame and orgBefore == orgAfter,
          "用户的 directGrants / organizationGrants 与组织的直接授权均不变",
          f"directSame={directSame} orgEqual={orgBefore == orgAfter}",
          evidence="PUT /roles/36/permissions 前后分别 GET /users/37/permissions、/organizations/2/permissions",
          concern="用户的**有效**权限（menuCodes）会随角色授权变化，这是预期的合集语义；"
                  "不变的是**直接**授权（directGrants / organizationGrants）")

    # 4.4 拒绝路径：未知菜单码 → 422，且拒绝后状态未变
    before = treeSummary(client)
    status, payload = client.put(f"/api/v1/users/{USER_LIMITED_ID}/permissions",
                                  {"menuCodes": ["item.q4b09unknowncode"]})
    after = treeSummary(client)
    check("B09-AUTH-07", "授权写路径拒绝路径：未知菜单码被拒且状态未变",
          status == 422 and before == after,
          "422 且三类摘要不变",
          f"HTTP {status}；摘要 {before} → {after}；detail={errText(payload)[:180]}",
          evidence=f"PUT /api/v1/users/{USER_LIMITED_ID}/permissions {{menuCodes:[未知码]}} + 摘要比对")

    # 4.5 用户维度：授权 → 读回 → 撤权 → 读回
    status, userEffBefore = client.get(f"/api/v1/users/{USER_LIMITED_ID}/permissions")
    originalDirect = list(userEffBefore.get("directGrants") or []) if isinstance(userEffBefore, dict) else []
    status, payload = client.put(f"/api/v1/users/{USER_LIMITED_ID}/permissions",
                                  {"menuCodes": [PROBE_PAGE]})
    check("B09-AUTH-08", "用户维度授权写入成功",
          status == 204, "204 No Content", f"{status} {errText(payload)}",
          evidence=f"PUT /api/v1/users/{USER_LIMITED_ID}/permissions")
    status, userEff = client.get(f"/api/v1/users/{USER_LIMITED_ID}/permissions")
    check("B09-AUTH-09", "用户授权读回：有效权限含新授页面",
          status == 200 and PROBE_PAGE in (userEff.get("menuCodes") or []),
          f"menuCodes 含 {PROBE_PAGE}",
          f"status={status} directGrants={userEff.get('directGrants') if isinstance(userEff, dict) else None}",
          evidence=f"GET /api/v1/users/{USER_LIMITED_ID}/permissions")

    # 4.5b 授权在**七中心导航**上生效（受限账号的新导航应含被授页面）
    status, navLimited = client.get("/api/v1/menu-config/navigation", user=LIMITED)
    navCodes: set[str] = set()

    def collectCodes(nodes: list[dict[str, Any]]) -> None:
        for node in nodes:
            navCodes.add(node.get("code"))
            collectCodes(node.get("children") or [])

    if isinstance(navLimited, dict):
        collectCodes(navLimited.get("centers") or [])
        collectCodes(navLimited.get("utilities") or [])
    check("B09-AUTH-09B", "授权在七中心导航上生效（受限账号导航含被授页面）",
          status == 200 and PROBE_PAGE in navCodes,
          f"受限账号导航含 {PROBE_PAGE}",
          f"status={status} has={PROBE_PAGE in navCodes}（导航页节点 {len(navCodes)} 个）",
          evidence=f"GET /api/v1/menu-config/navigation as {LIMITED}")

    # 4.6 旧收藏直达仍受服务端限制：收藏 → 撤权 → 服务端不再返回
    status, favBefore = client.get("/api/v1/home/favorites", user=LIMITED)
    favoritesBefore = list(favBefore.get("codes") or []) if isinstance(favBefore, dict) else []
    status, payload = client.put("/api/v1/home/favorites",
                                  {"codes": sorted(set(favoritesBefore) | {PROBE_PAGE})},
                                  user=LIMITED)
    check("B09-AUTH-10", "受限账号收藏探针页面成功（可见口径内）",
          status == 200, "200 OK", f"{status} {errText(payload)}",
          evidence=f"PUT /api/v1/home/favorites as {LIMITED}")
    status, favWith = client.get("/api/v1/home/favorites", user=LIMITED)
    hasProbe = PROBE_PAGE in (favWith.get("codes") or []) if isinstance(favWith, dict) else False
    check("B09-AUTH-11", "收藏回读含探针页面",
          status == 200 and hasProbe, f"codes 含 {PROBE_PAGE}",
          f"status={status} has={hasProbe}", evidence=f"GET /api/v1/home/favorites as {LIMITED}")

    revokeStatus, revokePayload = client.put(
        f"/api/v1/users/{USER_LIMITED_ID}/permissions", {"menuCodes": originalDirect})
    status, favAfter = client.get("/api/v1/home/favorites", user=LIMITED)
    codesAfter = list(favAfter.get("codes") or []) if isinstance(favAfter, dict) else []
    check("B09-AUTH-12", "撤权后旧收藏直达仍受服务端限制（收藏不再出现在返回中）",
          revokeStatus == 204 and status == 200 and PROBE_PAGE not in codesAfter,
          f"撤权 204 且 codes 不含 {PROBE_PAGE}",
          f"revoke={revokeStatus} {errText(revokePayload)[:120]}；"
          f"favorites status={status} has={PROBE_PAGE in codesAfter}",
          evidence="撤权（PUT /users/37/permissions）后 GET /api/v1/home/favorites"
                   "（服务端按可见口径过滤）")
    status, visibleMenu = client.get("/api/v1/menu-config", user=LIMITED)
    visibleCodes: set[str] = set()
    if isinstance(visibleMenu, dict):
        for sec in visibleMenu.get("sections") or []:
            visibleCodes.add(sec.get("code"))
            for child in sec.get("children") or []:
                visibleCodes.add(child.get("code"))
    check("B09-AUTH-13", "撤权后受限账号菜单面不再出现该页面",
          status == 200 and PROBE_PAGE not in visibleCodes,
          f"可见菜单不含 {PROBE_PAGE}",
          f"status={status} has={PROBE_PAGE in visibleCodes}",
          evidence=f"GET /api/v1/menu-config as {LIMITED}")

    # 4.7 组织维度
    # 4.7a 负例：存量组织的授权里含**旧根码**（ontologycon / serviceconfig），
    # 而写路径的合法集只含**叶子码**（MenuConfigService.leaf_codes）⇒
    # 存量授权**无法原样回写**（422 未知菜单 code）。这是写路径的既有限制。
    status, orgBefore = client.get(f"/api/v1/organizations/{ORG_QUALITY_ID}/permissions")
    originalOrgCodes = list(orgBefore.get("menuCodes") or []) if isinstance(orgBefore, dict) else []
    legacyInOrg = sorted(c for c in originalOrgCodes if not c.startswith("item."))
    before = treeSummary(client)
    status, payload = client.put(f"/api/v1/organizations/{ORG_QUALITY_ID}/permissions",
                                  {"menuCodes": originalOrgCodes})
    after = treeSummary(client)
    check("B09-AUTH-14", "存量组织授权原样回写被拒（旧根码不在写路径合法集内）且状态未变",
          status == 422 and before == after and bool(legacyInOrg),
          "422 且三类摘要不变（存量授权含旧根码）",
          f"HTTP {status}；旧根码={legacyInOrg}；detail={errText(payload)[:160]}；"
          f"摘要 {before['grants']} → {after['grants']}",
          evidence=f"PUT /api/v1/organizations/{ORG_QUALITY_ID}/permissions（存量原集合）"
                   " + 三类摘要比对",
          concern="⇒ 任何对存量组织的 set-replace 都会丢掉旧根码授权，且**无法用 API 回滚**")

    # 4.7b 正例：新建探针组织（授权集合只含叶子码）→ 写入 → 读回 → 删除组织
    status, orgCreated = client.post("/api/v1/organizations", {
        "code": PROBE_ORG, "name": "Q4-B09 探针组织", "sortOrder": 9999})
    probeOrgId = orgCreated.get("id") if isinstance(orgCreated, dict) else None
    check("B09-AUTH-15", "探针组织创建成功（隔离库内的临时主体）",
          status in (200, 201) and probeOrgId is not None,
          "201/200 且返回 id", f"{status} {errText(orgCreated)}",
          evidence=f"POST /api/v1/organizations code={PROBE_ORG}")
    if probeOrgId is not None:
        targetOrgCodes = sorted(set(originalOrgCodes) & set(
            c for c in originalOrgCodes if c.startswith("item.")) | {PROBE_PAGE})
        status, payload = client.put(f"/api/v1/organizations/{probeOrgId}/permissions",
                                      {"menuCodes": targetOrgCodes})
        check("B09-AUTH-16", "组织维度授权写入成功（叶子码集合）",
              status == 204, "204 No Content", f"{status} {errText(payload)}",
              evidence=f"PUT /api/v1/organizations/{probeOrgId}/permissions")
        status, orgAfter = client.get(f"/api/v1/organizations/{probeOrgId}/permissions")
        orgCodes = sorted(orgAfter.get("menuCodes") or []) if isinstance(orgAfter, dict) else []
        check("B09-AUTH-17", "组织授权读回与写入一致",
              status == 200 and orgCodes == targetOrgCodes,
              "读回 == 写入", f"status={status} 读回 {len(orgCodes)} 码，写入 {len(targetOrgCodes)} 码",
              evidence=f"GET /api/v1/organizations/{probeOrgId}/permissions")
        status, _ = client.delete(f"/api/v1/organizations/{probeOrgId}")
        check("B09-AUTH-18", "探针组织删除成功（授权随之清理）",
              status in (204, 200), "204/200", f"{status}", evidence=f"DELETE /api/v1/organizations/{probeOrgId}")

    # ---------- 5) 清理与摘要复原 ----------
    # 恢复收藏集合（去掉探针页面的收藏行），否则删除探针会被收藏守卫拦下。
    client.put("/api/v1/home/favorites", {"codes": favoritesBefore}, user=LIMITED)

    cleanupOrder = [
        "item.q4b09racepage", "item.q4b09racepage2", PROBE_PAGE, PROBE_PAGE_DEEP,
        PROBE_GROUP, CYCLE_A, CYCLE_B, RACE_A, RACE_B, RACE_C,
        "item.q4b09badpath", "group.q4b09underpage",
    ]
    cleanupNotes: list[str] = []
    for code in cleanupOrder:
        status, payload = client.delete(f"/api/v1/menu-config/{code}")
        cleanupNotes.append(f"{code}:{status}")
        if status not in (204, 404):
            print(f"WARN 清理 {code} 未成功：{status} {errText(payload)}")
    print(f"INFO 清理结果：{cleanupNotes}")

    after0 = treeSummary(client)
    check("B09-RESTORE-01", "探针清理后树/授权/收藏摘要恢复初始值",
          after0 == before0,
          f"摘要 == 初始 {before0}",
          f"最终 {after0}",
          evidence="删除全部探针节点并恢复收藏集合后重算三类摘要")

    if snapshotPath.exists():
        snapshot = json.loads(snapshotPath.read_text(encoding="utf-8"))
        live = treeRows(client)
        liveCodes = sorted(r["code"] for r in live)
        snapCodes = sorted(r["code"] for r in snapshot["tree"])
        check("B09-RESTORE-02", "清理后菜单行集合与克隆初始快照一致",
              liveCodes == snapCodes,
              f"{len(snapCodes)} 行完全一致",
              f"live={len(liveCodes)} snapshot={len(snapCodes)} 差集={sorted(set(liveCodes) ^ set(snapCodes))[:8]}",
              evidence=str(snapshotPath))

    # ---------- 汇总 ----------
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = [r for r in RESULTS if not r["ok"]]
    print(f"\n汇总：{passed}/{len(RESULTS)} 通过；失败 {len(failed)}")
    for r in failed:
        print(f"  FAIL {r['id']} {r['title']}｜预期 {r['expected']}｜实测 {r['actual']}")
    return 0 if not failed else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8019")
    parser.add_argument(
        "--snapshot-before",
        default=str(Path(__file__).resolve().parents[1] / "evidence" / "fixture_snapshot_before.json"),
    )
    parser.add_argument(
        "--json-out",
        default=str(Path(__file__).resolve().parents[1] / "evidence" / "menu_auth_write_q4b09.json"),
    )
    args = parser.parse_args()

    try:
        code = run(args.base_url, Path(args.snapshot_before))
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL 执行异常：{type(exc).__name__}: {exc}")
        code = 2

    out = Path(args.json_out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(RESULTS, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"证据已写出：{out}")
    return code


if __name__ == "__main__":
    sys.exit(main())
