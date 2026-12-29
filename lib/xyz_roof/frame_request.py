# -*- coding: utf-8 -*-
"""One offline request per frame. No model changes, network or automatic orders."""
from __future__ import unicode_literals
import base64
import datetime
import io
import math
import os
import re

try:
    _text = unicode
except NameError:
    _text = str

# A pathname in a Revit property or an exception can contain personal details.
_PATH = re.compile(r'(?i)file:/{1,3}|(?:^|[^a-z])[a-z]:[\\/]|\\\\[^\\]+\\|(?:^|\s)/(?:users|home|mnt|tmp)/')
_BADNAME = re.compile(r'[\\/:*?"<>|\x00-\x1f\u202a-\u202e\u2066-\u2069]')


def _clean(value):
    if value is None:
        return ''
    s = _text(value).replace('\0', '')
    return 'Локальный путь скрыт' if _PATH.search(s) else s


def _e(value):
    return (_clean(value).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
            .replace('"', '&quot;').replace("'", '&#39;'))


def _stamp(data):
    mark = _BADNAME.sub('_', _clean(data.get('mark')))[:58].strip(' .')
    return 'Рама' + (' ' + mark if mark else '') + ' ' + datetime.date.today().isoformat()


def _image(obj):
    if isinstance(obj, (bytes, bytearray)):
        raw = bytearray(obj)
        if len(raw) < 33 or raw[:8] != bytearray(b'\x89PNG\r\n\x1a\n') or raw[12:16] != bytearray(b'IHDR'):
            raise ValueError('Ожидается изображение в формате PNG.')
        return base64.b64encode(raw).decode('ascii')
    from System import Convert
    from System.IO import MemoryStream
    from System.Windows.Media.Imaging import BitmapSource, BitmapFrame, PngBitmapEncoder
    image = obj if isinstance(obj, BitmapSource) else _snapshot(obj)
    encoder = PngBitmapEncoder()
    encoder.Frames.Add(BitmapFrame.Create(image))
    stream = MemoryStream()
    try:
        encoder.Save(stream)
        return Convert.ToBase64String(stream.ToArray())
    finally:
        stream.Dispose()


def _snapshot(element):
    from System.Windows import Rect, Size
    from System.Windows.Media import (Brushes, DrawingVisual, PixelFormats,
                                       Stretch, VisualBrush, VisualTreeHelper)
    from System.Windows.Media.Imaging import RenderTargetBitmap
    element.UpdateLayout()
    width, height = element.ActualWidth, element.ActualHeight
    if width <= 0 or height <= 0:
        if VisualTreeHelper.GetParent(element) is None:
            element.Measure(Size(4096.,4096.))
            size = element.DesiredSize
            element.Arrange(Rect(0.,0.,size.Width,size.Height))
            element.UpdateLayout()
            width, height = element.ActualWidth, element.ActualHeight
        if width <= 0 or height <= 0:
            raise ValueError('Эскиз скрыт. Откройте вид с эскизом и повторите выгрузку.')
    # The source may have a non-zero layout offset or live in a Viewbox.
    # Sample its local rectangle on white without reparenting or resizing it.
    area = Rect(0.,0.,width,height)
    brush = VisualBrush(element)
    brush.Stretch = Stretch.Fill
    content = VisualTreeHelper.GetDescendantBounds(element)
    if content.IsEmpty:
        raise ValueError('В эскизе нет видимых деталей. Откройте вид и повторите выгрузку.')
    tile = DrawingVisual()
    draw = tile.RenderOpen()
    try:
        draw.DrawRectangle(Brushes.White, None, area)
        draw.DrawRectangle(brush, None, content)
    finally:
        draw.Close()
    zoom = min(2., 4608./max(width,height))
    dst = RenderTargetBitmap(int(math.ceil(width*zoom)),int(math.ceil(height*zoom)),
                             96.*zoom,96.*zoom,PixelFormats.Pbgra32)
    dst.Render(tile)
    dst.Freeze()
    return dst


def _field(label, hint=''):
    return ('<div role="textbox" aria-multiline="true" aria-label="%s" data-help="%s" '
            'class="edit" contenteditable="plaintext-only"></div>') % (_e(label), _e(hint))


def _grid(headers, rows, raw=False):
    size = len(headers)
    body = []
    for row in rows:
        if len(row) != size:
            raise ValueError('В таблице не совпадает число ячеек и заголовков.')
        cells = ''.join('<td>'+ (v if raw else _e(v)) +'</td>' for v in row)
        body.append('<tr>'+cells+'</tr>')
    if not body:
        return '<p>Нет данных для этой таблицы.</p>'
    head = ''.join('<th scope="col">'+_e(h)+'</th>' for h in headers)
    return ('<div class="scroll"><table class="%s"><thead><tr>%s</tr></thead><tbody>%s'
            '</tbody></table></div>') % ('wide' if size > 6 else '',head,''.join(body))


def _reply(data):
    items = ['<section id="answer"><h2>Ответ производителя</h2>',
             '<p>Укажите условия, при которых эта рама подходит. Внесите изменения в комплект и сохраните ответ для проектировщика.</p>',
             '<fieldset><legend>Решение по предложенной схеме</legend>']
    for i, label in enumerate(['Подтверждаю','С изменениями','Нужны данные','Не подходит']):
        items.append('<label><input type="radio" name="decision" value="%d"> %s</label>' % (i,label))
    items.append('</fieldset><div class="fields">')
    pairs = [('Организация и специалист','Фамилия и контакт'), ('Дата и номер ответа',''),
             ('Допустимая масса на раме, кг','При этой раскладке'),('Основание и крепёж','Материал, тип, условия монтажа')]
    for label, hint in pairs:
        items.append('<div><b>'+label+'</b>'+_field(label,hint)+'</div>')
    items.append('</div>')
    for i, q in enumerate(data.get('questions') or []):
        label = 'Вопрос %d' % (i+1)
        items.append('<div class="item"><b>%d. %s</b>%s</div>' % (i+1,_e(q),_field(label,'Ответ и условия')))
    items.append('<h3>Комплект к поставке</h3>')
    items.append('<p>В первом столбце дан перечень для сверки. Впишите принятые артикулы, названия, количество, единицы и цены с валютой. Укажите весь крепёж и недостающие позиции.</p>')
    rows = []
    order = data.get('order') or []
    if not order:
        items.append('<p>Нужен подбор по эскизу. Внесите весь комплект в таблицу ниже.</p>')
    for sku,name,qty,unit in list(order)+[('', '', '', '')]:
        source = '<b>%s</b><br>%s · %s %s'%(_e(sku),_e(name),_e(qty),_e(unit)) if sku else 'Дополнение'
        rows.append([source]+[_field(k) for k in ('Артикул','Наименование','Количество','Единица','Цена за единицу с валютой')])
    items.append('<div id="products">'+_grid(['Запрошено','Артикул','Наименование','Кол-во','Ед.','Цена за ед.'],rows,True)+'</div>')
    items.append('<button id="add" type="button">Добавить позицию</button>')
    items.append('<div class="fields">')
    for label in ('Итого с валютой и условиями НДС','Срок поставки и срок действия цены'):
        items.append('<div><b>'+label+'</b>'+_field(label)+'</div>')
    items.append('</div><div class="item"><b>Ограничения, изменения и недостающие данные</b>'
                 +_field('Замечания','Приложите подтверждающий расчёт и предложение на весь комплект.')+'</div>')
    items.append('<p>Перед заказом согласуйте изменения схемы, проверьте расчёт с конструктором и сверьте итоговый состав с предложением производителя.</p>'
                 '<label class="signed"><input id="complete" type="checkbox"> Я подтверждаю полноту состава поставки и указанные условия.</label>'
                 '<div class="tools"><button type="button" class="save">Сохранить ответ</button>'
                 '<button type="button" id="csv">Позиции для закупки · CSV</button></div>'
                 '<p id="message" role="status">Для выгрузки CSV заполните и сохраните подтверждённый ответ. Затем откройте сохранённый файл.</p></section>')
    return ''.join(items)


def _links(urls):
    links = []
    for url in urls or []:
        # Keep citations text-only. Opening the request must not load other sites.
        url = _clean(url)
        if re.match(r'^https?://[a-zA-Z0-9._-]+(?:/[^\s\\<>]*)?$',url):
            links.append('<li>'+_e(url)+'</li>')
    if not links:
        return ''
    return '<section class="sources"><h2>Источники</h2><ol>'+''.join(links)+'</ol></section>'


def render(data, visuals=()):
    title = _e(data.get('title') or 'Рама под оборудование')
    mark = _e(data.get('mark') or 'Марку уточнить')
    date = datetime.date.today().strftime('%d.%m.%Y')
    html = ['<!doctype html><html lang="ru"><head><meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width,initial-scale=1">',
            '<meta http-equiv="Content-Security-Policy" content="default-src &#39;none&#39;; '
            'img-src data:; style-src &#39;unsafe-inline&#39;; script-src &#39;unsafe-inline&#39;; '
            'base-uri &#39;none&#39;; form-action &#39;none&#39;">',
            '<title>Запрос производителю · Рама · '+mark+'</title><style>'+_CSS+'</style></head>',
            '<body data-file="'+_e(_stamp(data))+'" data-mark="'+mark+'" data-rows="%d">'%len(data.get('order') or []),
            '<nav><a href="#answer">К ответу производителя ↓</a>'
            '<button type="button" class="print">Печать / PDF</button>'
            '<button type="button" class="save">Сохранить ответ</button></nav>',
            '<main><header><span>XYZ &nbsp; / &nbsp; Рама</span><span id="kind">Запрос производителю</span><time>'+date+'</time></header>',
            '<h1>'+mark+' &nbsp;·&nbsp; '+title+'</h1>',
            '<p class="lead">Просим проверить схему крепления, указать допустимую нагрузку и предложить полный комплект с ценой и сроком поставки.</p>']
    if data.get('summary'):
        html.append('<dl>'+''.join('<div><dt>'+_e(k)+'</dt><dd>'+_e(v)+'</dd></div>' for k,v in data['summary'])+'</dl>')
    if data.get('status'):
        html.append('<aside><b>Предварительная оценка</b><br>'+_e(data['status'])+'</aside>')
    for caption,obj in visuals or []:
        html.append('<figure><figcaption>%s</figcaption><img alt="%s" src="data:image/png;base64,%s"></figure>' %
                     (_e(caption),_e(caption),_image(obj)))
    if data.get('notes'):
        html.append('<section><h2>Исходные данные и ограничения</h2><ul>'+''.join(
            '<li>'+_e(n)+'</li>' for n in data['notes'])+'</ul></section>')
    for label, headers, rows in data.get('tables') or []:
        html.append('<section><h2>'+_e(label)+'</h2>'+_grid(headers,rows)+'</section>')
    html.extend([_links(data.get('sources')), _reply(data),
                 '<footer>XYZ &nbsp; / &nbsp; Рама &nbsp; · &nbsp; '+mark+' &nbsp; · &nbsp; '+date+
                 '<span>Для согласования. Заказ оформляется отдельно.</span></footer></main>',
                 '<script>'+_JS+'</script></body></html>'])
    return ''.join(html)


def write(path, data, visuals=()):
    path = os.path.abspath(_text(path))
    page = render(data, visuals)
    with io.open(path, 'w', encoding='utf-8') as stream:
        stream.write(page)
    return path


def save(owner, data, visuals=()):
    from Microsoft.Win32 import SaveFileDialog
    dlg = SaveFileDialog()
    dlg.Title = 'Сохранить запрос производителю'
    dlg.DefaultExt = '.html'
    dlg.Filter = 'Веб-страница (*.html)|*.html'
    dlg.FileName = 'Запрос ' + _stamp(data) + '.html'
    dlg.AddExtension = dlg.OverwritePrompt = True
    ok = dlg.ShowDialog(owner) if owner else dlg.ShowDialog()
    if ok:
        return write(dlg.FileName, data, visuals)
    return None


_CSS = """
*{box-sizing:border-box}
body{margin:0;color:#1b3025;background:#eef2f0;font:15px/1.45 'Segoe UI',sans-serif;overflow-wrap:anywhere}
main,nav{max-width:1080px;margin:auto}
main{padding:0 40px 24px;background:white;box-shadow:0 6px 45px #1a2c2313}
nav,header,footer{display:flex;align-items:center;gap:14px;flex-wrap:wrap}
nav{padding:16px 0}
a{color:#246035;text-underline-offset:4px;margin-right:auto}
button{color:#214b2e;border:1px solid #c1d0c6;background:white;cursor:pointer;border-radius:20px;padding:8px 18px;font:inherit;font-weight:600}
.save{color:white;background:#2c7437;border-color:#2c7437}
button:hover{box-shadow:0 2px 6px #163c2355}
header{margin:0 -40px;background:#1e2b23;color:white;font-size:17px;font-weight:600;padding:18px 40px}
header span:first-child{padding-right:18px;border-right:1px solid #7d9789}
time{margin-left:auto;font-size:14px;color:#c4dfcd}
h1,h2,h3{line-height:1.2;break-after:avoid}
h1{font-size:30px;margin:26px 0 8px;letter-spacing:-.4px}
h2{font-size:22px;margin:28px 0 14px;padding-top:16px;border-top:2px solid #bed2c6}
h3{font-size:18px;margin:24px 0 8px}
p{margin:8px 0 14px}
.lead{font-size:17px;color:#3f5c4d}
dl{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1px;border:1px solid #d5e0d9;background:#d5e0d9;margin-top:22px}
dl>div{background:#f5f9f6;padding:10px 14px}
dt{color:#465f51;font-size:13px}
dd{font-size:20px;font-weight:600;line-height:1.25;margin:3px 0}
aside{padding:12px 16px;border-left:4px solid #c1862b;background:#fff7e6;color:#633f0e}
figure{margin:18px 0;border:1px solid #d4dfd6}
figcaption{padding:8px 12px;font-weight:600;background:#eff5f0}
img{display:block;width:100%;max-height:720px;object-fit:contain}
ul,ol{padding-left:22px}
li{padding-left:4px;margin-bottom:5px}
.scroll{overflow-x:auto}
table{width:100%;border-spacing:0;border-collapse:collapse;font-size:14px;font-variant-numeric:tabular-nums}
th,td{text-align:left;vertical-align:top;padding:7px 8px;border:1px solid #cedbd3;white-space:pre-line}
th{background:#e5efe8;color:#284937;vertical-align:middle}
tbody tr:nth-child(even){background:#f6f9f7}
.sources ol{font-size:12px;color:#476253}
#answer h2{color:#246338;border-top:3px solid #286138}
fieldset{display:flex;flex-wrap:wrap;gap:10px 20px;margin:12px 0;border:1px solid #abbeaf;padding:12px}
legend{font-weight:600;padding:0 4px}
input{accent-color:#23672f}
.fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:16px 0}
.item{margin:14px 0}
.edit{margin-top:5px;background:white;border:1px solid #9db9a6;border-radius:4px;padding:7px 8px;white-space:pre-wrap;min-height:40px}
.edit:empty:before{content:attr(data-help);color:#587564;font-weight:400}
.edit:focus{outline:2px solid #268444}
#answer table{table-layout:fixed}
#answer th:nth-child(1){width:25%}
#answer th:nth-child(2){width:16%}
#answer th:nth-child(3){width:24%}
#answer th:nth-child(4){width:10%}
#answer th:nth-child(5){width:8%}
#answer th:nth-child(6){width:17%}
#add{margin-top:8px}.signed{display:block;font-weight:600;margin:10px 0}
.tools{display:flex;flex-wrap:wrap;gap:8px}
#message{font-size:14px;color:#516455}
#message.warn{color:#94310b}
td .edit{margin:0}
footer{border-top:1px solid #cddcd2;margin-top:24px;padding-top:12px;font-size:13px;color:#46584d}
footer span{margin-left:auto}
@media screen and (max-width:1100px){nav{padding:12px}}
@media screen and (max-width:720px){
main{padding:0 14px 18px}header{margin:0 -14px;padding:14px;gap:8px;font-size:15px}
nav a{width:100%}button{font-size:14px;padding:8px 12px}
h1{font-size:24px}h2{font-size:19px}dd{font-size:16px}
dl{grid-template-columns:repeat(2,minmax(0,1fr))}
.fields{grid-template-columns:1fr}
table{min-width:500px}.wide{min-width:740px}
}
@page{size:A4 portrait;margin:13mm 12mm 14mm}
@media print{
body{background:white;color:#19281f;font-size:10pt;line-height:1.28;print-color-adjust:exact;-webkit-print-color-adjust:exact}
main{max-width:none;padding:0;box-shadow:none}
nav,button,#message{display:none}
header{background:white;color:#1c3425;margin:0;padding:0 0 8px;border-bottom:2px solid #294c36}
time{color:#1c3425}
h1{font-size:17pt;margin:12px 0 5px}
h2{font-size:13pt;margin:14px 0 8px;padding-top:9px}
h3{font-size:12pt;margin-top:12px}
.lead{font-size:11pt}
dl{margin:12px 0}dl>div{padding:7px 10px}dt{font-size:9pt}dd{font-size:12pt}
aside{padding:8px}figure{margin:12px 0}img{max-height:157mm}
.scroll{overflow:visible}
table{font-size:9pt}.wide{font-size:8.5pt}th,td{padding:4px}
tr,figure,li,aside,fieldset,.fields,.item,dl{break-inside:avoid}
thead{display:table-header-group}
table,ul,ol{break-before:avoid}
.sources ol{font-size:8pt}
#answer{break-before:page}
#answer h2{margin-top:0}
fieldset,.fields,.item{margin:8px 0}fieldset{padding:6px;gap:4px 12px}.fields{gap:8px}
.edit{min-height:25px;padding:4px;margin-top:3px}.edit:empty:before{content:none}
td .edit{margin:0}
footer{font-size:9pt}
}
"""

# Preserve answers as escaped plain text and checked attributes so the file
# round-trips offline. Never paste HTML, run model data or submit a form.
_JS = r"""
(function () {
  'use strict';
  function download(name, data, mime) {
    var link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob([data], {type:mime+';charset=utf-8'}));
    link.download = name;
    link.click();
    setTimeout(function () { URL.revokeObjectURL(link.href); }, 20000);
  }
  var edited = false;
  function changed() {
    edited=true;
    document.getElementById('complete').checked=false;
  }
  document.addEventListener('input',function(e) {
    if (e.target.id==='complete') edited=true;
    else changed();
  });
  document.getElementById('add').addEventListener('click',function () {
    var body=document.querySelector('#products tbody');
    var tr=body.lastElementChild.cloneNode(true);
    tr.querySelectorAll('.edit').forEach(function(el) {el.textContent='';});
    body.appendChild(tr);
    changed();
    tr.querySelector('.edit').focus();
  });
  function save() {
    var copy = document.documentElement.cloneNode(true);
    var values = document.querySelectorAll('.edit');
    copy.querySelectorAll('.edit').forEach(function (item, i) {
      item.textContent = values[i].innerText;
    });
    var choices = document.querySelectorAll('input');
    copy.querySelectorAll('input').forEach(function (item, i) {
      item.toggleAttribute('checked', choices[i].checked);
    });
    copy.querySelector('body').dataset.reply='1';
    copy.querySelector('#message').textContent='Для закупки используйте согласованный комплект с ценой и сроком.';
    copy.querySelector('#message').className='';
    copy.querySelector('#kind').textContent = 'Ответ производителя';
    copy.querySelector('title').textContent = 'Ответ производителя · ' + document.body.dataset.file;
    download('Ответ '+document.body.dataset.file+'.html','<!doctype html>\n'+copy.outerHTML,'text/html');
  }
  function csvCell(value) {
    var text = String(value).replace(/[\x00-\x1f\x7f\u0085\u2028\u2029]/g,' ').trim();
    // Guard formulas after invisible/control characters. Quote all fields.
    if (/^[\s\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]*[=+@\-＝＋＠－]/.test(text)) text="'"+text;
    return '"'+text.replace(/"/g,'""')+'"';
  }
  function csv(rows) {
    return '\ufeff'+rows.map(function(r) { return r.map(csvCell).join(';'); }).join('\r\n')+'\r\n';
  }
  function values(el) {
    return Array.from(el.querySelectorAll('.edit'),function(f){return f.innerText.trim();});
  }
  function exportRows() {
    var notice=document.getElementById('message');
    function reject(msg) {notice.className='warn';notice.textContent=msg;}
    if (!document.querySelector('input[name="decision"][value="0"]:checked') ||
        !document.getElementById('complete').checked) return reject('Нужно явное подтверждение схемы и полноты комплекта. Изменения требуют повторного согласования.');
    if (edited || document.body.dataset.reply!=='1') return reject('Сохраните ответ и откройте полученный файл. Выгрузка доступна из сохранённого ответа.');
    var groups=document.querySelectorAll('.fields');
    var details=values(groups[0]).concat(values(groups[1]));
    if (details.some(function(v) {return !v;}) ||
        !/^\d+(?:[,.]\d+)?$/.test(details[2]) || !(Number(details[2].replace(',','.'))>0))
        return reject('Заполните данные специалиста, дату, допустимую массу числом в кг, крепёж, итог и срок поставки.');
    var rows=[['Марка рамы','Решение','Производитель и специалист','Дата и номер','Допустимая масса, кг','Основание и крепёж','Итого и НДС','Срок','Артикул','Наименование','Количество','Ед.','Цена за ед.']];
    var productRows=document.querySelectorAll('#products tbody tr');
    for (var i=0;i<productRows.length;i++) {
      var cells=values(productRows[i]);
      if (i>=Number(document.body.dataset.rows) && !cells.some(Boolean)) continue;
      if (cells.some(function(v){return !v;}) || !/^\d+(?:[,.]\d+)?$/.test(cells[2]) ||
          !(Number(cells[2].replace(',','.'))>0) || !/\d/.test(cells[4]))
          return reject('Проверьте строку '+(i+1)+'. Введите артикул, название, количество числом больше нуля, единицу и цену с валютой.');
      rows.push([document.body.dataset.mark,'Подтверждаю'].concat(details,cells));
    }
    if (rows.length<2) return reject('Производитель должен указать хотя бы одну позицию.');
    download('Комплект '+document.body.dataset.file+'.csv',csv(rows),'text/csv');
    notice.className='';
    notice.textContent='Выгружено позиций — '+(rows.length-1)+'. Для сохранения начальных нулей импортируйте артикул в Excel как текст. Заказ оформляется отдельно.';
  }
  document.getElementById('csv').addEventListener('click',exportRows);
  document.querySelectorAll('.save').forEach(function (btn) {btn.addEventListener('click',save);});
  document.querySelector('.print').addEventListener('click',function () {window.print();});
})();
"""
