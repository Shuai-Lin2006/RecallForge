"""Deterministic local caching for expensive render stages."""

import io
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock

from PIL import Image

from termfinale import assets


def _png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (8, 8), (250, 10, 20)).save(out, format="PNG")
    return out.getvalue()


class RenderCacheTests(unittest.TestCase):
    def test_pptx_slide_cache_skips_libreoffice_on_second_call(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ, {"TERMFINALE_CACHE_DIR": tmp}
        ):
            run = Mock()

            def fake_run(cmd, **kwargs):
                run(cmd, **kwargs)
                outdir = Path(cmd[cmd.index("--outdir") + 1])
                (outdir / "deck.pdf").write_bytes(b"%PDF-fake")
                return SimpleNamespace(returncode=0, stderr="")

            render = Mock(side_effect=lambda *a, **k: (_png(), 8, 8))
            with patch.object(assets.subprocess, "run", side_effect=fake_run), patch.object(
                assets, "render_pdf_page", side_effect=render
            ):
                first = assets.render_pptx_slides_via_soffice(
                    b"same-deck", [0, 1], scale=2.0
                )
                second = assets.render_pptx_slides_via_soffice(
                    b"same-deck", [0, 1], scale=2.0
                )
            self.assertEqual(set(first), {0, 1})
            self.assertEqual(first, second)
            self.assertEqual(run.call_count, 1)
            self.assertEqual(render.call_count, 2)

    def test_changed_deck_invalidates_slide_cache(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ, {"TERMFINALE_CACHE_DIR": tmp}
        ):
            calls = []

            def fake_run(cmd, **kwargs):
                outdir = Path(cmd[cmd.index("--outdir") + 1])
                (outdir / "deck.pdf").write_bytes(b"%PDF-fake")
                calls.append(cmd)
                return SimpleNamespace(returncode=0, stderr="")

            with patch.object(assets.subprocess, "run", side_effect=fake_run), patch.object(
                assets, "render_pdf_page", return_value=(_png(), 8, 8)
            ):
                assets.render_pptx_slides_via_soffice(b"deck-v1", [0], scale=2.0)
                assets.render_pptx_slides_via_soffice(b"deck-v2", [0], scale=2.0)
            self.assertEqual(len(calls), 2)

    def test_ingest_cache_skips_parser_and_restores_assets(self):
        from termfinale import documents

        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ, {"TERMFINALE_CACHE_DIR": tmp}
        ):
            source = Path(tmp) / "note.md"
            source.write_text("# 导数\n导数描述变化率。\n", encoding="utf-8")
            image = Path(tmp) / "figure.png"
            buf = io.BytesIO()
            Image.new("RGB", (32, 32), (250, 10, 20)).save(buf, format="PNG")
            image.write_bytes(buf.getvalue())
            ledger_one, store_one = documents.ingest_with_assets([source, image])
            self.assertTrue(ledger_one.assets)
            original = store_one.get_bytes(ledger_one.assets[0].id)
            with patch.object(
                documents,
                "_ingest_internal",
                side_effect=AssertionError("cache miss"),
            ):
                ledger_two, store_two = documents.ingest_with_assets([source, image])
            self.assertEqual(ledger_one, ledger_two)
            self.assertEqual(
                store_two.get_bytes(ledger_two.assets[0].id), original
            )
            # A changed source must miss the cache and reparse.
            source.write_text("# 导数\n改过的内容。\n", encoding="utf-8")
            ledger_three, _ = documents.ingest_with_assets([source, image])
            self.assertNotEqual(ledger_three, ledger_one)
