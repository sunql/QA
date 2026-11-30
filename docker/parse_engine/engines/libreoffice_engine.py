"""LibreOffice Calc adapter: BIFF8 ``.xls`` → ``.xlsx`` (批 2b-iii-a).

Why LibreOffice
---------------
BIFF8 drawing/merge structures are legal OOXML only after LibreOffice's
in-process importer rewrites them, so the worker runs the converted
``.xlsx`` through the same DrawingML extractor as native workbooks
(``source_type=converted_xls``).  The sidecar owns the conversion so the
isolated, resource-bounded worker does not need LibreOffice on its own image.

Macro / external-link policy (V0.2 §3 禁用宏和外链)
--------------------------------------------------
``soffice --headless --convert-to`` imports the workbook and writes OOXML; it
**never executes** workbook macros or VBA.  A document's Basic macros only run
when explicitly invoked (or through document-event dispatch in an interactive
session); headless batch conversion does not establish that session, so the
conversion is macro-free by construction.  External links are likewise not
fetched during a conversion — they remain as link records in the output.

Concurrency
-----------
LibreOffice serializes on a per-user profile; two ``soffice`` processes sharing
one profile fail or lock.  Every call therefore gets its own throw-away
``UserInstallation`` profile inside the temporary directory.  The HTTP layer
still holds a conversion lock so the sidecar never runs two conversions at
once (bounded RAM/CPU next to resident torch+paddle weights).

This module imports only the standard library, so it is safe to import in the
offline contract-test environment.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path

from engines.common import InvalidXlsError

#: Default LibreOffice launcher on PATH (Debian ``libreoffice-calc``).
DEFAULT_SOFFICE_BINARY = "soffice"
#: Env override used by tests/smoke to point at a specific install.
SOFFICE_BINARY_ENV = "PARSE_SOFFICE_BINARY"

#: LibreOffice output keeps the input stem, so fix the input name.
INPUT_FILENAME = "input.xls"
OUTPUT_FILENAME = "input.xlsx"

#: Accepted container signatures: BIFF8 ``.xls`` is an OLE2 compound file;
#: ``.xlsx`` (tolerated for mislabelled uploads) is a ZIP.  Anything else is
#: caller garbage — LibreOffice would happily re-interpret arbitrary bytes as
#: delimited text and emit a bogus sheet, so reject before spawning it.
OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
ZIP_MAGIC = b"PK\x03\x04"
WORKBOOK_MAGICS = (OLE2_MAGIC, ZIP_MAGIC)


class ConversionTimeoutError(RuntimeError):
    """Conversion exceeded the 300s budget ⇒ HTTP 500 (plan contract)."""


class ConverterUnavailableError(RuntimeError):
    """LibreOffice binary missing/broken in the image ⇒ HTTP 500."""


def _looksLikeWorkbook(xlsBytes: bytes) -> bool:
    return xlsBytes.startswith(WORKBOOK_MAGICS)


def _sofficeBinary() -> str:
    binary = os.environ.get(SOFFICE_BINARY_ENV, DEFAULT_SOFFICE_BINARY)
    if shutil.which(binary) is None:
        raise ConverterUnavailableError(
            f"LibreOffice binary {binary!r} not found on PATH "
            f"(set {SOFFICE_BINARY_ENV} or install libreoffice-calc)"
        )
    return binary


def _runConversion(
    binary: str, command: list[str], timeoutS: float
) -> subprocess.CompletedProcess:
    """Run soffice in its own process group and kill the whole tree on timeout.

    ``soffice`` is a launcher that may fork ``soffice.bin``; killing only the
    direct child would leave the real converter running.  ``start_new_session``
    makes the child a process-group leader, so ``killpg`` reaps the tree.
    """
    process = subprocess.Popen(
        [binary, *command],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        stdout, stderr = process.communicate(timeout=timeoutS)
    except subprocess.TimeoutExpired as exc:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.communicate()
        raise ConversionTimeoutError(
            f"LibreOffice conversion exceeded {timeoutS:.0f}s"
        ) from exc
    return subprocess.CompletedProcess(
        args=command,
        returncode=process.returncode,
        stdout=stdout,
        stderr=stderr,
    )


def convertXls(xlsBytes: bytes, *, timeoutS: float) -> tuple[bytes, list[str]]:
    """Convert BIFF8 ``.xls`` bytes to ``.xlsx`` bytes.

    Returns ``(xlsxBytes, warnings)``.  A corrupt/unreadable workbook raises
    :class:`InvalidXlsError` (HTTP 400); a missing binary raises
    :class:`ConverterUnavailableError` and a timeout raises
    :class:`ConversionTimeoutError` (both HTTP 500 at the boundary).
    """
    if not _looksLikeWorkbook(xlsBytes):
        raise InvalidXlsError(
            "input is not an OLE2 BIFF8 workbook or an XLSX ZIP container"
        )

    binary = _sofficeBinary()

    with tempfile.TemporaryDirectory(prefix="qa-xls-") as workDir:
        workPath = Path(workDir)
        inputPath = workPath / INPUT_FILENAME
        inputPath.write_bytes(xlsBytes)

        outputDir = workPath / "out"
        outputDir.mkdir()
        # A fresh profile per call: LibreOffice locks its user profile, so a
        # shared one serializes/fails across (even sequential) invocations.
        profileDir = workPath / "profile"
        profileDir.mkdir()

        command = [
            f"-env:UserInstallation={profileDir.as_uri()}",
            "--headless",
            "--norestore",
            "--nologo",
            "--nodefault",
            "--nolockcheck",
            "--convert-to",
            "xlsx",
            "--outdir",
            str(outputDir),
            str(inputPath),
        ]
        completed = _runConversion(binary, command, timeoutS)

        outputPath = outputDir / OUTPUT_FILENAME
        if (
            completed.returncode != 0
            or not outputPath.exists()
            or outputPath.stat().st_size == 0
        ):
            stderrTail = " ".join((completed.stderr or "").split())[-500:]
            raise InvalidXlsError(
                "LibreOffice could not convert the input "
                f"(rc={completed.returncode})"
                + (f": {stderrTail}" if stderrTail else "")
            )

        # Successful conversions emit no caller-actionable warnings; the field
        # is kept on the wire so future filter drops can be surfaced without a
        # contract change.
        return outputPath.read_bytes(), []
