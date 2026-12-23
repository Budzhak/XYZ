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

    def test_link_background_eligibility(self):
        # Main view 10 and dependents 11,12 share raster content. An image on
        # an unrelated sheet or view must not block a lightweight IFC background.
        script = ROOT / 'XYZ.tab/Publish.panel/PdfVector.pushbutton/script.py'
        fn = next(n for n in ast.parse(script.read_text(encoding='utf-8-sig')).body
                  if isinstance(n, ast.FunctionDef) and n.name == 'direct_views')
        images = []

        class Collector:
            def __init__(self, doc, view=None):
                self.view = view

            def OfClass(self, cls):
                return [i for i in images if self.view is None or i.OwnerViewId in (10, self.view)]

        views = {k: SimpleNamespace(Id=k, ViewType='plan', GetPrimaryViewId=lambda: 10,
                                    GetCategoryHidden=lambda rc: True) for k in (10, 11, 12)}
        views[10].GetPrimaryViewId = lambda: -1
        views[10].GetDependentViewIds = lambda: [11, 12]
        views[99] = SimpleNamespace(Name='arch.pdf')
        db = SimpleNamespace(FilteredElementCollector=Collector, ImageInstance=object,
                             ElementId=type('Id', (int,), {'InvalidElementId': -1}),
                             BuiltInCategory=SimpleNamespace(OST_RasterImages=1))
        scope = dict(DB=db, doc=SimpleNamespace(GetElement=views.get), iv=int, PLAN_TYPES=('plan',))
        exec(compile(ast.Module(body=[fn], type_ignores=[]), str(script), 'exec'), scope)
        sheets = [SimpleNamespace(GetAllPlacedViews=lambda: [11])]
        check = scope['direct_views']
        self.assertEqual(check(sheets), {})
        image = SimpleNamespace(Id=42, OwnerViewId=77, GetTypeId=lambda: 99, IsHidden=lambda v: False)
        images.append(image)
        self.assertEqual(check(sheets), {})
        for owner in (10, 11, 12):
            image.OwnerViewId = owner
            self.assertEqual(check(sheets), {11: 0})
        image.OwnerViewId = 10
        views[11].GetCategoryHidden = lambda rc: False
        self.assertEqual(check(sheets), {11: 1})
        image.IsHidden = lambda v: True
        self.assertEqual(check(sheets), {})
        views[99].Name = 'hidden.png'
        views[11].GetCategoryHidden = lambda rc: True
        self.assertEqual(check(sheets), {11: 0})

    def test_schedule_only_preserves_paths(self):
        src = self.root / 'revit.pdf'
        geometry = b'0.99608 0.99608 0.99608 RG\n1 1 m\n4 4 l\nS\n' * 105000
        block = b'BT\n/F1 10 Tf\n1 0 0 1 40 80 Tm\n(A) Tj\nET\n'
        with pikepdf.new() as pdf:
            page = pdf.add_blank_page()
            page.Resources.Font = pikepdf.Dictionary(F1=pikepdf.Dictionary(
                Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica,
                FirstChar=65, LastChar=65, Widths=[667]))
            page.Contents = pdf.make_stream(geometry + b'/Element7 BMC \n' + block + b'EMC \n' + block)
            pdf.save(src)
        with patch.object(slim, 'fix_text', side_effect=AssertionError('unexpected full parse')):
            info = slim.slim_file((src, self.pdf, .02, .05, ['/Element7'], .96, False))[2]
        self.assertEqual(info[0][4], 1)
        with pikepdf.open(self.pdf) as pdf:
            stream = pdf.pages[0].Contents.read_bytes()
            self.assertTrue(stream.startswith(geometry))
            self.assertTrue(stream.endswith(block))
            self.assertIn(b'0.96 0 0 1 40 80 Tm', stream)

    def test_vector_quality(self):
        script = ROOT / 'XYZ.tab/Publish.panel/PdfVector.pushbutton/script.py'
        fn = next(n for n in ast.parse(script.read_text(encoding='utf-8-sig')).body
                  if isinstance(n, ast.FunctionDef) and n.name == 'export_options')
        db = SimpleNamespace(PDFExportOptions=SimpleNamespace, ZoomType=SimpleNamespace(Zoom=1),
                             ColorDepthType=SimpleNamespace(Color=1), RasterQualityType=SimpleNamespace(High=1),
                             PDFExportQualityType=SimpleNamespace(DPI300=300, DPI600=600))
        scope = dict(DB=db)
        exec(compile(ast.Module(body=[fn], type_ignores=[]), str(script), 'exec'), scope)
        for dpi in (300, 600):
            opts = scope['export_options'](dpi)
            self.assertEqual(opts.ExportQuality, dpi)
            self.assertFalse(opts.AlwaysUseRaster)
            self.assertEqual(opts.ZoomPercentage, 100)

    def test_modes_and_mixed_sheets(self):
        script = ROOT / 'XYZ.tab/Publish.panel/PdfVector.pushbutton/script.py'
        fn = next(n for n in ast.parse(script.read_text(encoding='utf-8-sig')).body
                  if isinstance(n, ast.FunctionDef) and n.name == 'export_plan')
        sheets = [SimpleNamespace(Id=k, GetAllPlacedViews=lambda k=k: [k*10]) for k in (7, 8)]
        scans = []
        def links(doc, sheet, instances, direct):
            scans.append(sheet.Id)
            return [SimpleNamespace(Id=sheet.Id*10)]
        db = SimpleNamespace(FilteredElementCollector=lambda d: SimpleNamespace(OfClass=lambda c: []),
                             RevitLinkInstance=object)
        scope = dict(DB=db, doc=object(), iv=int, direct_views=lambda v: {},
                     xyz_snap=SimpleNamespace(link_views=links))
        exec(compile(ast.Module(body=[fn], type_ignores=[]), str(script), 'exec'), scope)
        plan = scope['export_plan']
        self.assertEqual(plan(sheets, 'raster', set()), ({7, 8}, [], {}, {70, 80}, [], []))
        self.assertEqual(plan(sheets, 'vector', set()), (set(), sheets, {}, set(), [], []))
        self.assertEqual(plan(sheets, 'vector', {7}), ({7}, sheets[1:], {}, {70}, [], []))
        self.assertFalse(scans)
        ras, vec, _, protected, _, pairs = plan(sheets, 'hybrid', {7})
        self.assertEqual((ras, vec, protected, scans), ({7}, sheets[1:], {70, 80}, [8]))
        self.assertEqual([(s.Id, v.Id) for s, v in pairs], [(8, 80)])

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
