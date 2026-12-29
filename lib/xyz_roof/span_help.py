# -*- coding: utf-8 -*-
"""Short contextual help in the Revit WPF window."""
from __future__ import unicode_literals
import re
from System.Windows import TextWrapping
from System.Windows.Controls import TextBlock, ToolTipService
from System.Windows.Documents import Run
from . import span_readout as v

_FIELDS = {
    'steel_density':'Масса кубометра стали. Умножаем её на объём листа.',
    'sheet_mm':'Толщина металла воздуховода. При нуле подбираем её по размеру.',
    'insulation_density':'Масса кубометра изоляции. Нужна, когда в модели нет плотности материала.',
    'rail_kg_m':'Масса метра шины по контуру торца прямоугольного канала.',
    'corner_kg':'Масса одного уголка на стыке шин.',
    'clamp_kg':'Масса одной струбцины на стыке.',
    'pitch_mm':'Чем меньше расстояние между струбцинами, тем их больше и тем тяжелее стык.',
    'bolt_kg':'Масса болта вместе с крепежом на одно соединение.',
    'stub_mm':'Дополнительная длина металла за пределами развёртки фасонной детали.',
    'nipple_mm':'Длина соединительной вставки в круглом канале. Учитывается только на стыке с ниппелем.'
}


def tip(control, value):
    if not value:
        control.ToolTip=None
        return
    content=TextBlock()
    content.Text=value
    content.TextWrapping=TextWrapping.Wrap
    content.MaxWidth=324.
    content.FontSize=13.
    control.ToolTip=content
    ToolTipService.SetInitialShowDelay(control,235)
    ToolTipService.SetShowDuration(control,24000)
    ToolTipService.SetShowOnDisabled(control,True)


def pieces(block, explanations, default):
    text=block.Text
    if not text:
        return
    block.Inlines.Clear()
    for part in re.split(r'(\s+·\s+|\n)',text):
        if not part:
            continue
        chunk=Run(part)
        if part.strip() not in ('','·'):
            label=next((msg for name,msg in explanations if name in part),default)
            tip(chunk,label)
        block.Inlines.Add(chunk)
    tip(block,default)


def setup(win):
    for k,box in win.inputs.items():
        tip(box,_FIELDS.get(k,'Параметр для оценки массы трассы.'))
    for control,txt in (
        (win.kg,'Масса выбранного элемента в килограммах. Не добавляйте изоляцию второй раз. Отдельно учтены строки слоёв.'),
        (win.pitch,'Расстояние между левой и правой шпильками на одной балке. Меняет точки, где приложена нагрузка.'),
        (win.rise,'Насколько верх крепления тяги выше балки. Для скоб 45° подъём задан вылетом с учётом геометрии узла.'),
        (win.tie,'Площадь работающей части тяги. Чем она больше, тем меньше напряжение при той же силе.'),
        (win.profile,'Размеры профиля в мм. Увеличение высоты меняет и прогиб, и собственный вес балки.'),
        (win.tieMode,'Для каталожного варианта проверяем скобу по усилию вдоль тяги. Для свободного угла крепления нужно подобрать.'),
        (win.measure,'Пролёт измеряем между опорами поперёк трассы. Высоту до плиты считаем от верха группы.'),
        (win.seats,'Сколько веса элемент передаёт на каждую балку. X — расстояние от левой опоры до точки подвеса.'),
        (win.ref,'Значение из справочника для сравнения. Проверьте точную модификацию изделия.'),
        (win.who,'Название и идентификатор элемента Revit.'),
        (win.detail,'Из чего складывается масса выбранного элемента. Уточните материал, стыки, содержимое и изоляцию.'),
        (win.breakdown,'Сумма учтённых масс по группам. Знак вопроса означает, что часть изделий без массы.'),
        (win.select,'Номер балки и масса оборудования и трассы только на ней. Выбор меняет разрез и таблицу ниже.'),
        (win.scope,'Участок — общая масса оборудования, трассы, стыков и слоёв. Рама — отдельная масса металла и крепежа.'),
        (win.tieHint,'Горизонтальное расстояние до тяги и высота точки крепления относительно балки.')):
        tip(control,txt)


def summary(win,a):
    weight='Сумма масс оборудования и трассы на всех балках при текущей расстановке. Вес самой рамы указан отдельно.'
    total='Сколько можно подвесить на все балки вместе по заданным условиям. Масса рамы уже учтена. Если передвинуть груз, предел изменится.'
    partial=v.benchmark(a) or 'Оценка относится только к проверенным деталям. Данные для всей рамы перечислены на вкладке «Расчёт».'
    worst=v.worst_label(a)+'\nСравниваем, какая доля своего предела уже использована у каждой детали, крепления и у самой балки. Показываем наибольшую долю из доступных проверок. При равенстве открываем первую балку.'
    tip(win.worst,worst)
    win.worst.IsEnabled=bool(a['rows'])
    win.worst.Content='Где перегрузка?' if a['state']=='fail' else 'Где запас меньше?'
    descriptions=[('На раме',weight),('Предел всей',total),('Рама с крепежом',v.distribution(a)),('при тех',total),('≈',partial)]
    pieces(win.status,descriptions,total if a.get('capacity') is not None else worst)
    pieces(win.resultInfo,descriptions,total if a.get('capacity') is not None else partial)
    gaps='\n'.join(a['issues'][:4])
    if a['missing']:
        from .span_assessment import LABEL
        gaps+='\nНужны пределы для узлов и сечений\n'+'\n'.join(LABEL[k] for k in sorted(a['missing']))
    reason='Массу распределяем в прежних долях между теми же точками. Сосредоточить весь запас на одном подвесе нельзя.'
    pieces(win.reason,[('Запас',reason),('Сверх',reason),('Предел задаёт','Здесь первым будет достигнут предел при увеличении массы всех грузов в одинаковое число раз.')],
           (gaps.strip() or worst) if a['state']!='fail' else worst)
    for k,(field,note,box) in win.bounds.items():
        if not field.IsVisible and not note.Text:
            continue
        base=field.ToolTip
        if not isinstance(base,basestring):
            base=base.Text
        current='Слева сила, которая действует сейчас. Справа вводится допустимая сила. Номер Б показывает балку с наибольшим усилием.'
        unit='Укажите кгс на всё крепление с учётом сдвига.' if k.endswith('_pull') else 'Введите кН из паспорта или расчёта. 1 кН ≈ 102 кгс.'
        tip(note,base+'\n'+current+'\n'+unit)
        tip(box,base+'\n'+unit+(' Сейчас введено '+v.force(a['limits'][k])+' ≈ '+v.fmt(a['limits'][k],4)+' кН.' if k in a['limits'] else ''))


def beam(win,r,row,index):
    pieces(win.action,[('участок','Часть массы оборудования и трассы, которая приходится на выбранную балку.'),
        ('узлы','Суммарная масса деталей, нагружающих балку. Крепёж непосредственно на основании учтён у опор отдельно.'),
        ('балка','Масса самого профиля. При подборе предельной нагрузки масса металла остаётся постоянной.')],
        'Разрез балки Б%d. Значения здесь относятся только к ней. Ещё %s и %s кг непосредственно на опорах слева и справа.'%(
        index+1,v.fmt(r['at_support_kg'][0],2),v.fmt(r['at_support_kg'][1],2)))
    pieces(win.change,[('Предел','Для сравнения приняли одну двухсотую пролёта. Большее значение означает чрезмерный прогиб в этой модели.'),
        ('%', 'На сколько процентов изменилась величина прогиба относительно исходного варианта при той же нагрузке.')],
        'Прогиб — насколько опускается балка. Стрелка ведёт от исходного варианта к выбранному. Меньший прогиб означает более жёсткую балку.')
    if row:
        pieces(win.threshold,[('МПа','Напряжение в металле здесь сравниваем со 160 МПа. Чем меньше, тем меньше нагрузка на сечение.'),
             ('кгс','Действующая сила и введённый или каталожный предел этой детали. '+v.UNITS),
             ('%', 'Сколько процентов своего предела уже использует эта деталь. Если доля больше 100%, условие нарушено.')],
             'Какая проверка на выбранной балке ближе всего к пределу. '+v.simple_peak(row['peak']))
