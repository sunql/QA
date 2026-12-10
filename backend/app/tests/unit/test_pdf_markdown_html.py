

def test_strong_and_em_map_to_b_and_i_with_content_kept():
    """<strong>/<em> 必须映射成 <b>/<i> 且**内容保留**（2026-12-10 用户反馈）。

    旧实现把 strong/em 当非白名单标签剥除——连内容一起吞 ⇒ 导出 PDF 的分析
    报告里加粗的关键数字整段消失（"共得到 ，采购总额合计（约…）"式残句）。
    """
    from app.services.pdf_markdown_html import sanitizeInlineHtml

    out = sanitizeInlineHtml("<strong>162 家供应商</strong>，共 <em>3.9 亿</em> 元")
    assert "<b>162 家供应商</b>" in out
    assert "<i>3.9 亿</i>" in out
    # 内容不得丢
    assert "162 家供应商" in out and "3.9 亿" in out


def test_markdown_bold_survives_html_to_blocks():
    """markdown **加粗** 走完整链路后文字必须还在（端到端钉子）。"""
    import markdown as md_lib
    from app.services.pdf_markdown_html import htmlToBlocks

    md = md_lib.Markdown(extensions=["tables", "fenced_code", "sane_lists"])
    html = md.convert("共得到 **162 家供应商**，采购总额合计 **3,926 元**。")
    blocks = htmlToBlocks(html)
    joined = "".join(inner for _, inner in blocks)
    assert "162 家供应商" in joined
    assert "3,926 元" in joined
