# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import base64
import io
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib'))
from xyz_roof import frame_request as req

PNG = base64.b64decode(b'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')


class RequestTests(unittest.TestCase):
    def test_self_contained_empty(self):
        h = req.render({})
        self.assertIn('Нужен подбор по эскизу',h)
        self.assertNotIn('<img ',h)
        self.assertNotIn('https://',h)
        self.assertNotIn(' type="submit"',h)
        self.assertNotIn(' checked',h.split('<script>')[0])
        self.assertIn('Позиции для закупки',h)

    def test_escaped_private(self):
        bad = '"><script>alert(1)</script><a href="x">'
        h = req.render(dict(title=bad, status=bad, mark=bad, order=[(bad,bad,bad,bad)],
                            summary=[(bad,bad)],tables=[(bad,[bad],[[bad]])], questions=[bad],
                            notes=[bad,'Путь C:\\Users\\User\\Сам проект.rvt',r'\\host\secret\plans.rvt'],
                            sources=['javascript:alert(1)','file:///tmp/x','https://termoclip.ru/x?y=1&z=2']),
                       [(bad,PNG)])
        self.assertEqual(h.count('<script>'),1)
        self.assertNotIn('javascript:',h)
        self.assertNotIn('secret',h)
        self.assertNotIn('Сам проект',h)
        self.assertIn('&lt;script&gt;',h)
        self.assertIn('https://termoclip.ru/x?y=1&amp;z=2',h)

    def test_cards_roundtrip(self):
        page=req.render(dict(order=[('012345','Подвес',1,'шт.')],mark='ПР-05'),
                        [('Рама',bytearray(PNG)),('Схема',PNG)])
        pics = re.findall(r'base64,([^"]+)',page)
        self.assertEqual([base64.b64decode(s.encode('ascii')) for s in pics],[PNG,PNG])
        self.assertEqual(page.count('012345'),1)
        self.assertIn('data-mark="ПР-05"',page)
        self.assertIn('data-rows="1"',page)

    def test_invalid_visual_and_table_rejected(self):
        self.assertRaises(ValueError,req.render,{},[('Недопустимый формат',b'no')])
        self.assertRaises(ValueError,req.render,dict(tables=[('Состав',['Поз.'],[['1','2']])]))

    @unittest.skipUnless(sys.version_info[0]>=3,'Browser script tested under Node and CPython')
    def test_quote_csv(self):
        import shutil,subprocess
        if not shutil.which('node'):
            self.skipTest('Node unavailable')
        js = req._JS.split('  function csvCell',1)[1].split('  function values',1)[0]
        code='function csvCell'+js+r"""
var s=csv([['1','012345','  =2+2','+2','-2','@A','\t+1','a";\n=2','\u200B=1']]);
if (s!=='\ufeff"1";"012345";"\'=2+2";"\'+2";"\'-2";"\'@A";"\'+1";"a""; =2";"\'\u200B=1"\r\n') throw Error(s);
"""
        subprocess.check_call(['node','-e',code])


if __name__=='__main__':
    unittest.main()
