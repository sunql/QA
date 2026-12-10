"""PDF 中文字体解析：优先微软雅黑，缺字体文件时回落 reportlab 内置 STSong-Light。

为什么不再直接用 STSong-Light：它是 CID 字体，**不嵌字形**，阅读器需要额外
装 FontPack，没装的（多数浏览器内置查看器、手机端）会把中文显示成方框。微软
雅黑是 TrueType，reportlab 会按需嵌入子集，任何阅读器都能直接显示。

字体文件探测顺序：msyh（微软雅黑，**不可再分发**，运维自备，放到 compose
挂载点 ``/app/fonts``）→ **Noto Sans SC（OFL 许可，随仓库/镜像分发）**。镜像
``Dockerfile.backend`` 经 ``COPY backend/`` 把 ``backend/fonts`` 带到 ``/app/fonts``
⇒ 生产/本地/镜像内**恒有可嵌入的 TrueType 中文字体**，不再依赖运维放文件。
（2026-12-10 生产实测：centos7 compose 无 fonts 挂载 ⇒ 旧链路回落 STSong-Light
⇒ 中文在浏览器/手机查看器显示方框。）可用 ``PDF_CJK_FONT_PATH`` /
``PDF_CJK_BOLD_FONT_PATH`` 显式指定路径。

缺文件、文件损坏都只是回落旧外观，**绝不让 PDF 导出整体失败** —— 导出的主
功能是问答内容，字体是外观。
"""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont

logger = logging.getLogger(__name__)

_FONT_PATH_ENV = "PDF_CJK_FONT_PATH"
_BOLD_FONT_PATH_ENV = "PDF_CJK_BOLD_FONT_PATH"

# 家族名：正文样式统一用它，``<b>`` / ``<i>`` 由 registerFontFamily 映射
_FAMILY = "MicrosoftYaHei"
#: Noto 兜底字体的家族名（OFL 许可，随镜像分发；TrueType 轮廓 ⇒ reportlab 可嵌字形）
_NOTO_FAMILY = "NotoSansSC"
_FALLBACK_FONT_NAME = "STSong-Light"

# backend/app/services/pdf_fonts.py → parents[2] == backend/
_BACKEND_ROOT = Path(__file__).resolve().parents[2]
# 探测顺序：容器挂载点 → 仓库内本地约定目录
_DEFAULT_DIRS = (
    "/app/fonts",
    str(_BACKEND_ROOT.parent / "docker" / "fonts"),
    str(_BACKEND_ROOT / "fonts"),
)
_DEFAULT_BASENAMES = ("msyh.ttc", "msyh.ttf", "NotoSansSC-Regular.ttf")
_DEFAULT_BOLD_BASENAMES = ("msyhbd.ttc", "msyhbd.ttf", "NotoSansSC-Bold.ttf")

_lock = threading.Lock()
_family: str | None = None


def ensureCjkFont() -> str:
    """返回可用的中文字体家族名（首次调用时探测并注册）。"""
    global _family
    if _family is not None:
        return _family
    with _lock:
        if _family is None:
            _family = _register()
        return _family


def _register() -> str:
    regular = _resolveEnvFontPath(_FONT_PATH_ENV) or _scanDefaultDirs(_DEFAULT_BASENAMES)
    if regular is None:
        logger.info("未找到 PDF 中文字体文件，回落 %s", _FALLBACK_FONT_NAME)
        _registerCidFallback()
        return _FALLBACK_FONT_NAME

    # 家族名跟着命中的字体走：msyh（含 env 显式指定）= MicrosoftYaHei，Noto = NotoSansSC。
    # 消费方（pdf_export_service / evaluation_report_export_service）只用 ensureCjkFont()
    # 的返回值，不硬编码家族名 ⇒ 新增兜底字体不需要改任何调用点。
    #
    # ⚠️ bold 解析**跟随正体的家族**（family 不混搭）：env 强制正体 ⇒ bold 只认 env
    # （2026-12-10 实战教训：env 只设正体时 bold 回落到默认目录的 NotoSansSC-Bold ⇒
    # 注册出 MicrosoftYaHei-Bold = Noto 文件的混搭家族，reportlab 注册表进程级持久，
    # 一个用例污染后续所有用例）。
    envForced = bool(os.environ.get(_FONT_PATH_ENV, "").strip())
    family = _FAMILY if envForced or regular.name.lower().startswith("msyh") else _NOTO_FAMILY
    if envForced:
        bold = _resolveEnvFontPath(_BOLD_FONT_PATH_ENV)
    elif family == _NOTO_FAMILY:
        bold = _scanDefaultDirs(("NotoSansSC-Bold.ttf",))
    else:
        bold = _scanDefaultDirs(("msyhbd.ttc", "msyhbd.ttf"))

    try:
        pdfmetrics.registerFont(_loadFont(family, regular))
        if bold is not None:
            pdfmetrics.registerFont(_loadFont(f"{family}-Bold", bold))
    except Exception:
        # 字体文件可能是别的 TrueType（不是字体集合）、也可能损坏；都回落
        logger.warning(
            "PDF 中文字体加载失败：%s，回落 %s", regular, _FALLBACK_FONT_NAME, exc_info=True
        )
        _registerCidFallback()
        return _FALLBACK_FONT_NAME

    # 雅黑/Noto 静态字重都没有斜体变体：斜体/粗斜体一律指向正体（或粗体），
    # 否则 <i> 找不到字体
    boldName = f"{family}-Bold" if bold is not None else family
    pdfmetrics.registerFontFamily(
        family, normal=family, bold=boldName, italic=family, boldItalic=boldName
    )
    logger.info("PDF 中文字体：%s（粗体：%s）", regular, bold or "同正体")
    return family


def _resolveEnvFontPath(envName: str) -> Path | None:
    """env 显式路径（无效只警告）；未设置 / 文件不存在 ⇒ None。"""
    explicit = os.environ.get(envName, "").strip()
    if explicit:
        path = Path(explicit)
        if path.is_file():
            return path
        logger.warning("%s 指向的文件不存在：%s", envName, explicit)
    return None


def _scanDefaultDirs(basenames: tuple[str, ...]) -> Path | None:
    """逐默认目录探测 basenames（先命中先返回）。"""
    for directory in _DEFAULT_DIRS:
        for basename in basenames:
            candidate = Path(directory) / basename
            if candidate.is_file():
                return candidate
    return None


def _loadFont(name: str, path: Path) -> TTFont:
    """``.ttc`` 是字体集合，雅黑的 regular/bold 分别在第 0 个子字体。"""
    return TTFont(name, str(path), subfontIndex=0)


def _registerCidFallback() -> None:
    # 重复注册不报错，但仍兜一层：字体注册的任何异常都不该让导出失败
    try:
        pdfmetrics.registerFont(UnicodeCIDFont(_FALLBACK_FONT_NAME))
    except Exception:
        logger.debug("STSong-Light 注册跳过", exc_info=True)
