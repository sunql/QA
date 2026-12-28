#!/usr/bin/env python3
"""由 docs/nav/ui/coverage.json 生成 UI-06 逐页报告骨架（review.md + report/index.html）。

只读 coverage.json，不修改矩阵；改前/改后实图由 nav-ui-real.spec.ts 写入
docs/nav/ui/shots/，本脚本仅按 coverage.json 的 shots 字段生成相对链接。
离线可打开：HTML 内联样式、无外部依赖。
"""

from __future__ import annotations

import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
UI_DIR = ROOT / "docs" / "nav" / "ui"
COVERAGE = UI_DIR / "coverage.json"

STATUS_LABEL = {
    "待验": "待验",
    "PASS": "PASS",
    "FAIL": "FAIL",
    "BLOCKED": "BLOCKED",
    "N/A": "N/A",
}


def _shots_links(row: dict, link_prefix: str) -> tuple[str, str]:
    before = row.get("shots", {}).get("before") or []
    after = row.get("shots", {}).get("after") or []
    def render(items: list[str]) -> str:
        if not items:
            return "—"
        parts = []
        for item in items:
            name = html.escape(Path(item).name)
            href = html.escape(f"{link_prefix}{item}")
            parts.append(f'<a href="{href}">{name}</a>')
        return "<br>".join(parts)
    return render(before), render(after)


def _md_shots(row: dict) -> tuple[str, str]:
    before = row.get("shots", {}).get("before") or []
    after = row.get("shots", {}).get("after") or []
    def fmt(items: list[str]) -> str:
        if not items:
            return "—"
        return "、".join(f"[{Path(item).name}]({item})" for item in items)

    return fmt(before), fmt(after)


def render_review_md(data: dict) -> str:
    counts = data.get("counts", {})
    status_counts_all: dict[str, int] = {}
    for row in data.get("rows", []):
        status_counts_all[row.get("status", "待验")] = status_counts_all.get(row.get("status", "待验"), 0) + 1
    before_count = sum(1 for row in data.get("rows", []) if row.get("shots", {}).get("before"))
    after_count = sum(1 for row in data.get("rows", []) if row.get("shots", {}).get("after"))
    lines = [
        "# UI-06 · 真实截图与逐页对照报告",
        "",
        "> 由 `docs/nav/tools/build_ui06_report.py` 从 `docs/nav/ui/coverage.json` 生成。",
        f"> 状态：**改前实拍已回填 {before_count} 行 / 改后实拍 {after_count} 行**；"
        "PASS 须有同路由同身份改后实图与人工可核对的差异结论，未采集不得填 PASS。",
        "> 约束：真实浏览器 + 已授权测试身份 + 真实隔离后端；禁止 mock/静态 HTML/替换样式。",
        "",
        f"- 候选 SHA：`{data.get('candidate', {}).get('sha', '')}`（分支 `{data.get('candidate', {}).get('branch', '')}`）",
        f"- 生成日期：{data.get('generatedAt', '')}",
        f"- 行数分母：**{counts.get('total', 0)}**（授权叶 {counts.get('leafRows', 0)} + 补充状态 {counts.get('stateRows', 0)}；"
        f"F 五档 {counts.get('focusRows', 0)} / D 两档 {counts.get('desktopRows', 0)}；隐藏 {counts.get('hiddenRows', 0)}；退役 {counts.get('retiredCodes', 0)}）",
        "- 视口：D=1440x900、1920x1080；F=上述两档 + 1280x800、1024x768、390x844（触屏）",
        "- 统一规范：浅色、中文、100% 缩放、deviceScaleFactor=1，保留完整导航与滚动位置",
        "",
        "## 状态汇总",
        "",
    ]
    status_counts: dict[str, int] = {}
    for row in data.get("rows", []):
        status_counts[row.get("status", "待验")] = status_counts.get(row.get("status", "待验"), 0) + 1
    lines.append("| 状态 | 行数 |")
    lines.append("|---|---:|")
    for key in data.get("statusEnum", ["待验", "PASS", "FAIL", "BLOCKED", "N/A"]):
        lines.append(f"| {STATUS_LABEL.get(key, key)} | {status_counts.get(key, 0)} |")
    lines += ["", "## 核对结论（与 menu-map / App.tsx / nav_config_v1.json）", ""]
    rec = data.get("reconciliation", {})
    for note in rec.get("notes", []):
        lines.append(f"- {note}")
    lines.append(f"- 授权导航核对：{rec.get('authorizedNavVerification', '')}")
    lines += [
        "",
        "## 退役项（保留原因，不删除）",
        "",
        "| 码 | 路径 | 原因 |",
        "|---|---|---|",
    ]
    for item in data.get("retired", []):
        lines.append(f"| `{item.get('code')}` | `{item.get('path')}` | {item.get('reason')} |")
    if data.get("added"):
        lines += ["", "## 新增页面（追加编号）", ""]
        for item in data["added"]:
            lines.append(f"- {item}")
    lines += [
        "",
        "## 逐页台账",
        "",
        "| 编号 | 中心 | 名称 | 最终路由 | 档位 | 前提 | 原型 | 状态 | 改前图 | 改后图 | 差异/说明 | 责任线 | 复测图 |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in data.get("rows", []):
        before, after = _md_shots(row)
        diff = row.get("diff") or row.get("note") or "待采整改前实图"
        lines.append(
            "| {id} | {center} | {name} | `{path}` | {tier} | {cond} | {ref} | {status} | {before} | {after} | {diff} | {owner} | {retest} |".format(
                id=row.get("id", ""),
                center=row.get("center", ""),
                name=row.get("name", ""),
                path=row.get("path", ""),
                tier=row.get("tier", ""),
                cond=row.get("condition", ""),
                ref=row.get("reference", ""),
                status=row.get("status", "待验"),
                before=before,
                after=after,
                diff=diff,
                owner=row.get("owner", "A/B/C 分页 / D 汇总"),
                retest=row.get("retest", "—"),
            )
        )
    lines.append("")
    return "\n".join(lines)


def render_report_html(data: dict) -> str:
    rows = data.get("rows", [])
    status_options = data.get("statusEnum", ["待验", "PASS", "FAIL", "BLOCKED", "N/A"])
    body_rows = []
    for row in rows:
        before, after = _shots_links(row, "../")
        note = row.get("note") or row.get("diff") or "待采整改前实图"
        body_rows.append(
            "<tr>"
            f"<td class='id'>{html.escape(row.get('id', ''))}</td>"
            f"<td>{html.escape(row.get('center', ''))}</td>"
            f"<td>{html.escape(row.get('name', ''))}</td>"
            f"<td><code>{html.escape(row.get('path', ''))}</code></td>"
            f"<td>{html.escape(row.get('tier', ''))}</td>"
            f"<td>{html.escape(row.get('condition', ''))}</td>"
            f"<td>{html.escape(row.get('focus', ''))}</td>"
            f"<td class='status status-{html.escape(row.get('status', '待验'))}'>{html.escape(row.get('status', '待验'))}</td>"
            f"<td>{before}</td><td>{after}</td>"
            f"<td>{html.escape(note)}</td>"
            "</tr>"
        )
    counts = data.get("counts", {})
    html_doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>UI-06 逐页对照报告</title>
<style>
  :root {{ color-scheme: light; }}
  body {{ font-family: -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif; margin: 0; padding: 24px; color: #1f2328; background: #fff; }}
  h1 {{ font-size: 22px; margin: 0 0 8px; }}
  .meta {{ color: #57606a; font-size: 13px; line-height: 1.7; margin-bottom: 16px; }}
  .stats {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 10px; margin: 16px 0; }}
  .stat {{ border: 1px solid #d0d7de; border-radius: 6px; padding: 10px 12px; }}
  .stat b {{ display: block; font-size: 20px; }}
  table {{ border-collapse: collapse; width: 100%; font-size: 13px; }}
  th, td {{ border: 1px solid #d0d7de; padding: 6px 8px; vertical-align: top; text-align: left; }}
  th {{ background: #f6f8fa; position: sticky; top: 0; }}
  tr:nth-child(even) td {{ background: #fafbfc; }}
  code {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; }}
  .status {{ font-weight: 600; white-space: nowrap; }}
  .status-PASS {{ color: #1a7f37; }}
  .status-FAIL {{ color: #cf222e; }}
  .status-BLOCKED {{ color: #9a6700; }}
  .status-N/A {{ color: #6e7781; }}
  .hint {{ background: #fff8c5; border: 1px solid #d4a72c; border-radius: 6px; padding: 10px 12px; font-size: 13px; margin: 12px 0; }}
</style>
</head>
<body>
<h1>UI-06 · 真实截图与逐页对照报告</h1>
<div class="meta">
  候选 SHA：<code>{html.escape(data.get('candidate', {}).get('sha', ''))}</code> ·
  分支：<code>{html.escape(data.get('candidate', {}).get('branch', ''))}</code> ·
  生成日期：{html.escape(data.get('generatedAt', ''))}<br>
  规范：浅色 / 中文 / 100% 缩放 / deviceScaleFactor=1；D 两档桌面，F 五档（含 390×844 触屏）；禁止 mock/静态 HTML/替换样式。
</div>
<div class="hint">状态：改前实拍已回填；PASS 须有整改后同路由同身份实图与人工核对差异；未部署/无账号/接口异常记 BLOCKED，隐藏项 N/A 附不可见证据。</div>
<div class="stats">
  <div class="stat"><b>{counts.get('total', 0)}</b>矩阵行</div>
  <div class="stat"><b>{counts.get('leafRows', 0)}</b>授权叶</div>
  <div class="stat"><b>{counts.get('stateRows', 0)}</b>补充状态</div>
  <div class="stat"><b>{counts.get('focusRows', 0)}</b>F 五档</div>
  <div class="stat"><b>{counts.get('hiddenRows', 0)}</b>隐藏项</div>
  <div class="stat"><b>{counts.get('retiredCodes', 0)}</b>退役项</div>
</div>
<table>
  <thead><tr>
    <th>编号</th><th>中心</th><th>名称</th><th>最终路由</th><th>档位</th><th>前提</th>
    <th>检查重点</th><th>状态</th><th>改前图</th><th>改后图</th><th>差异/说明</th>
  </tr></thead>
  <tbody>
    {''.join(body_rows)}
  </tbody>
</table>
<p class="meta">状态枚举：{html.escape(' / '.join(status_options))} · N/A 仅用于隐藏或退役项并附不可见证据。</p>
</body>
</html>
"""
    return html_doc


def main() -> None:
    data = json.loads(COVERAGE.read_text(encoding="utf-8"))
    (UI_DIR / "review.md").write_text(render_review_md(data), encoding="utf-8")
    report_dir = UI_DIR / "report"
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "index.html").write_text(render_report_html(data), encoding="utf-8")
    print(f"generated review.md + report/index.html for {len(data.get('rows', []))} rows")


if __name__ == "__main__":
    main()
