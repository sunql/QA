"""测试薄封装：拿到 document_parser 惰性再导出的 _parsePptx。"""
from __future__ import annotations


def parsePptxForTest(content: bytes):
    from app.services import document_parser

    return document_parser._parsePptx(content)
