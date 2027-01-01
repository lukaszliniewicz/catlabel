from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import tempfile
import unittest
from io import BytesIO
from unittest.mock import patch

from fastapi import HTTPException, Request, UploadFile

from catlabel.api.disconnect import run_until_disconnect
from catlabel.core.paths import APPLICATION_ROOT
from catlabel.services import uploads

# Text makes PDFium load fonts and glyphs, the state that threads corrupted.
_CONVERT_IN_THREADS = """
import sys
from concurrent.futures import ThreadPoolExecutor
from catlabel.services.uploads import _convert_uploaded_pdf_sync
from tests.test_pdf_concurrency import text_pdf

data = text_pdf(pages=3)
expected = _convert_uploaded_pdf_sync(data)
with ThreadPoolExecutor(6) as pool:
    results = list(pool.map(lambda _: _convert_uploaded_pdf_sync(data), range(12)))
sys.exit(0 if all(result == expected for result in results) else 3)
"""


def text_pdf(*, pages: int) -> bytes:
    lines = b"".join(
        b"(Line %d: The quick brown fox jumps over the lazy dog) Tj T*\n" % number
        for number in range(40)
    )
    content = b"BT /F1 9 Tf 11 TL 20 480 Td\n" + lines + b"ET"
    kids = b" ".join(b"%d 0 R" % (5 + index) for index in range(pages))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Count %d /Kids [%s] >>" % (pages, kids),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
    ]
    objects += [
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 500] /Contents 4 0 R "
        b"/Resources << /Font << /F1 3 0 R >> >> >>"
    ] * pages
    output = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    table = len(output)
    output += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    output += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    output += b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(objects) + 1)
    output += b"startxref\n%d\n%%%%EOF\n" % table
    return bytes(output)


class PdfConcurrencyTests(unittest.IsolatedAsyncioTestCase):
    def test_simultaneous_conversions_neither_crash_nor_differ(self) -> None:
        # A PDFium crash ends the process, so give it one of its own.
        with tempfile.TemporaryDirectory(prefix="catlabel-pdf-") as directory:
            result = subprocess.run(
                [sys.executable, "-c", _CONVERT_IN_THREADS],
                cwd=directory,
                env=os.environ | {"PYTHONPATH": str(APPLICATION_ROOT)},
                capture_output=True,
                text=True,
                check=False,
                timeout=120,
            )
        self.assertEqual(result.returncode, 0, msg=result.stderr[-2000:])

    async def test_a_cancelled_import_leaves_the_queue(self) -> None:
        upload = UploadFile(filename="label.pdf", file=BytesIO(text_pdf(pages=1)))
        with patch.object(uploads.pdfium, "PdfDocument") as open_document:
            with uploads._PDFIUM_LOCK:
                conversion = asyncio.create_task(uploads.convert_uploaded_pdf(upload))
                await asyncio.sleep(0.05)
                self.assertFalse(conversion.done())
                conversion.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await asyncio.wait_for(asyncio.shield(conversion), timeout=10)
            # A worker that was still queued would open the document now.
            await asyncio.get_running_loop().shutdown_default_executor()
        open_document.assert_not_called()

    async def test_disconnect_cancels_the_operation_and_waits_for_it(self) -> None:
        stopped: list[bool] = []

        async def operation() -> None:
            try:
                await asyncio.Event().wait()
            finally:
                await asyncio.sleep(0)
                stopped.append(True)

        async def receive() -> dict[str, str]:
            return {"type": "http.disconnect"}

        request = Request({"type": "http", "method": "POST", "headers": []}, receive)
        with self.assertRaises(HTTPException) as raised:
            await run_until_disconnect(request, operation())
        self.assertEqual(raised.exception.status_code, 499)
        self.assertEqual(stopped, [True])

    async def test_a_connected_client_receives_the_result(self) -> None:
        async def operation() -> str:
            return "done"

        async def receive() -> dict[str, str]:
            await asyncio.Event().wait()
            raise AssertionError

        request = Request({"type": "http", "method": "POST", "headers": []}, receive)
        self.assertEqual(await run_until_disconnect(request, operation()), "done")


if __name__ == "__main__":
    unittest.main()
