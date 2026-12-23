"""Regression checks for PDF export. No Revit or graphical desktop required."""
import ast
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pikepdf
from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'lib'))
import xyz_pdfslim as slim


class PdfExport(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.png = self.root / 'sheet.png'
        self.pdf = self.root / 'sheet.pdf'

    def test_lossless(self):
        for colors in (5, 600):
            im = Image.new('RGB', (600, 400), 'white')
            for n in range(colors):
                im.putpixel((n, 123), (n % 256, n // 256, 200))
            im.save(self.png)
            slim.raster_sheet(pikepdf, self.png, self.pdf, 900, 600)
            with pikepdf.open(self.pdf) as pdf:
                page = pdf.pages[0]
                self.assertEqual(list(page.MediaBox), [0, 0, 900, 600])
                self.assertEqual(page.Resources.XObject.Sheet.DecodeParms.Predictor, 15)
                image = pikepdf.PdfImage(page.Resources.XObject.Sheet).as_pil_image()
                self.assertIsNone(ImageChops.difference(im, image.convert('RGB')).getbbox())

    def test_transparency(self):
        im = Image.new('RGBA', (600, 400), (0, 0, 0, 0))
        im.putpixel((8, 10), (0, 0, 0, 255))
        im.save(self.png)
        slim.raster_sheet(pikepdf, self.png, self.pdf, 900, 600)
        with pikepdf.open(self.pdf) as pdf:
            im = pikepdf.PdfImage(pdf.pages[0].Resources.XObject.Sheet).as_pil_image()
            self.assertEqual(im.getpixel((8, 10)), (0, 0, 0))
            self.assertEqual(im.getpixel((0, 0)), (255, 255, 255))

    def test_invalid_export(self):
        Image.new('RGB', (600, 400), 'white').save(self.png)
        for size in ((900, 600), (600, 900)):
            with self.assertRaises(ValueError):
                slim.raster_sheet(pikepdf, self.png, self.pdf, *size)

    def test_mixed_album(self):
        src = []
        for i in range(3):
            f = self.root / ('%d.pdf' % i)
            with pikepdf.new() as pdf:
                page = pdf.add_blank_page(page_size=(800+i, 600))
                page.Contents = pdf.make_stream(b'0 0 m 100 100 l S\n' * 40)
                pdf.save(f, compress_streams=False)
            src.append(str(f))
        job = self.root / 'job.json'
        job.write_text(json.dumps(dict(raw=src, out=str(self.pdf), raster=src[1:],
                                        keep_raw=True, title='test')), encoding='utf8')
        with patch.object(slim, 'Progress'), patch.object(slim, 'message'), \
             patch.object(slim.os, 'startfile', create=True):
            slim.main(job)
        with pikepdf.open(self.pdf) as pdf:
            self.assertEqual([p.MediaBox[2] for p in pdf.pages], [800, 801, 802])
            self.assertEqual([p.Contents.read_bytes().count(b' S') + p.Contents.read_bytes().count(b'\nS')
                              for p in pdf.pages], [1, 40, 40])

    def test_checked_only(self):
        script = ROOT / 'XYZ.tab/Publish.panel/PdfVector.pushbutton/script.py'
        fn = next(n for n in ast.parse(script.read_text(encoding='utf-8-sig')).body
                  if isinstance(n, ast.FunctionDef) and n.name == 'pick_raster')
        items = [SimpleNamespace(Id=i, UniqueId=str(i), SheetNumber=str(i), Name='plan') for i in [8, 9]]
        def show(options, **kw):
            self.assertTrue(kw['return_all'])
            options[0].state = True
            return options
        forms = SimpleNamespace(TemplateListItem=lambda label, checked: SimpleNamespace(state=checked),
                                SelectFromList=SimpleNamespace(show=show))
        settings = SimpleNamespace(get=lambda key: {}, set=lambda k, v: None)
        scope = dict(forms=forms, doc=SimpleNamespace(Title='doc'), iv=int, collection=lambda s: '')
        with patch.dict(sys.modules, pyrevit=SimpleNamespace(forms=forms), xyz_settings=settings):
            exec(compile(ast.Module(body=[fn], type_ignores=[]), str(script), 'exec'), scope)
            self.assertEqual(scope['pick_raster'](items), {8})
            forms.SelectFromList.show = lambda *a, **k: None
            self.assertIsNone(scope['pick_raster'](items))


if __name__ == '__main__':
    unittest.main()
