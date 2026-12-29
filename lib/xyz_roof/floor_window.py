# -*- coding: utf-8 -*-
"""The dialog reads a snapshot of the current composition. No Revit writes."""
from __future__ import unicode_literals
from System.Windows import Thickness, SystemParameters, FontWeights, TextAlignment
from System.Windows.Controls import TextBlock, Grid, ColumnDefinition
from System.Windows.Markup import XamlReader
from System.Windows.Media import BrushConverter
from System.Windows import GridLength, GridUnitType
from .beam_window import read
from . import floor_check as check, sheet_render, frame_request


def brush(hexcode):
    return BrushConverter().ConvertFromString(hexcode)


def line(values,header=False,focus=False,over=False,tips=()):
    row=Grid()
    row.Background=brush('#FFE8E1' if over else '#E6F1FB' if focus else '#F0F5F1' if header else '#FFFFFF')
    for j,(value,weight) in enumerate(zip(values,(.8,1.08,1.06,1.26))):
        col=ColumnDefinition()
        col.Width=GridLength(weight,GridUnitType.Star)
        row.ColumnDefinitions.Add(col)
        t=TextBlock()
        t.Text=value
        if tips:t.ToolTip=tips[j]
        if j>1:t.TextAlignment=TextAlignment.Right
        t.Foreground=brush('#952C16' if over else '#1F4330')
        if header or focus or over:t.FontWeight=FontWeights.SemiBold
        t.Margin=Thickness(5.,5.,5.,5.)
        t.FontSize=12. if header else 14.
        Grid.SetColumn(t,j)
        row.Children.Add(t)
    return row


class FloorWindow(object):
    def __init__(self,editor,selection=None):
        self.window=w=XamlReader.Parse(read('floor_view').replace('XYZ_THEME_URI',editor.beam_theme))
        w.Owner=editor.window
        w.Width=min(w.Width,SystemParameters.WorkArea.Width-24)
        w.Height=min(w.Height,SystemParameters.WorkArea.Height-35)
        for k in ('caption export mark message load loadHint capacity capTitle capHint frame frameHint total totalHint '
                  'banner status hint weight confirmed refresh drawing ground supports notes footInfo profileInfo modelInfo').split():
            setattr(self,k,w.FindName(k))
        self.selection=selection or editor.data
        self.payload=editor.bill_panel.payload
        self.card=editor.active
        self.manual=editor.load.Text.strip()
        self.surface=editor.surface.SelectedIndex
        self.caption.Text=editor.headline.Text
        self.visuals=[]
        if self.payload['drawing']:
            self.drawing.Source=sheet_render.preview(self.payload['drawing'],red_beams=self.payload['red_beams'])
            self.visuals=[('Сборка и номера опор',self.drawing.Source)]
        self.export.Click+=self._save
        self.refresh.Click+=self.update
        self.weight.TextChanged+=self._pending
        self.confirmed.TextChanged+=self._pending
        for control,hint in [
            (self.load,'Масса выбранных изделий. Для расчёта берётся большее из массы выделения и введённой проектной нагрузки.'),
            (self.capacity,'Предел для оборудования и трасс при данной схеме. Если неизвестен, запросите допустимую массу с учётом балок, креплений и основания.'),
            (self.frame,'По длинам и массе профилей Termoclip, плюс опоры. Введённая масса в сборе заменяет оценку.'),
            (self.total,'Сумма вертикальных усилий всех опор. 1 кгс — сила, с которой груз массой 1 кг давит на опору.')]:
            control.ToolTip=hint
        self.initial=self.message.Text
        self.update()

    def _pending(self,*args):
        self.result=None
        self.export.IsEnabled=False
        self.message.Text=self.initial
        self.status.Text='Изменились данные. Нажмите Enter для пересчёта.'
        self.banner.Background=brush('#FFF3D9')
        self.status.Foreground=brush('#744207')
        self.supports.Children.Clear()
        self.hint.Text=self.notes.Text=self.ground.Text=self.footInfo.Text=self.profileInfo.Text=self.modelInfo.Text=''
        for t in (self.capacity,self.capHint,self.frame,self.frameHint,self.total,self.totalHint):
            t.Text=''

    def update(self,*args):
        self._pending()
        try:
            a=check.evaluate(self.payload,self.selection,self.surface,self.manual,
                             self.weight.Text,self.confirmed.Text,self.card)
        except ValueError as exc:
            self.status.Text=exc.args[0]
            return
        self.status.Text=a['status']
        self.hint.Text=a['hint']
        self.load.Text=check.mass(a['known']) if a['known'] else 'Уточнить'
        self.loadHint.Text=('Для расчёта '+check.mass(a['q']) if a['complete'] and a['manual'] else
                            'Уточните массу трассы' if a['review'] else 'По выделению' if a['complete'] else 'Масса известна не полностью')
        self.capacity.Text=check.mass(a['limit']) if a['limit'] else 'Уточнить'
        self.capHint.Text=a['source']
        self.capTitle.Text='Предел всей рамы'
        if a['study'] and not a['limit']:
            self.capTitle.Text='Проверены профили и опоры' if a['foot_kg'] is not None else 'Проверены только профили'
            self.capacity.Text='≈ '+check.mass(a['partial_limit'])
            self.capHint.Text='Предел всей рамы уточнить'
            self.capacity.ToolTip='Предел по проверенной части эскиза. Узлы, стойки и основание могут ограничить раму раньше.'
        elif a['limit'] and a['partial_limit']<a['limit']:
            self.capTitle.Text='Предел по проверенной части'
            self.capacity.Text='≈ '+check.mass(a['partial_limit'])
            self.capHint.Text=a['source']+' '+check.mass(a['limit'])
            self.capacity.ToolTip='Меньший из пределов по опорам, профилям и всей раме. Уточните противоречие у производителя.'
        else:
            self.capacity.ToolTip='Допустимая масса оборудования и участка системы для этой схемы. Сверьте стойки, балки, узлы и основание.'
        self.frame.Text=('' if a['weight'] else '≈ ')+check.mass(a['frame'])
        self.frameHint.Text='Введено вручную' if a['weight'] else 'Профили и опоры без крепежа'
        self.total.Text='≈ '+check.fmt(a['q']+a['frame'])+' кгс' if a['q'] else 'Уточнить'
        self.totalHint.Text='С учётом веса рамы' if a['weight'] else 'Без веса крепежа'
        self.ground.Text=check.SURFACES[a['surface']]+'   ·   Силы в кгс'
        tips=('Номер на схеме сборки слева.','Габарит подошвы.','Как сильно эта опора давит на основание.','Рекомендуемая нагрузка на одну опору по альбому Termoclip, с. 9. Уточните основание.')
        self.supports.Children.Add(line(('Опора','Размер, мм','Вниз, кгс','Ориентир, кгс'),True,tips=tips))
        self.footInfo.Text=('Только по опорам — около %s кг полезной нагрузки. Балки и узлы проверяются отдельно.'%check.fmt(a['foot_kg']) if a['foot_kg'] is not None else
                            'Уточните массу, положение и основание опор для оценки нагрузки.')
        for p in a['rows']:
            v,cap=p['value'],p['bound']
            comments=('Номер на эскизе. Координаты центра от середины рамы в мм. X %s, Y %s.'%(check.fmt(p['x']),check.fmt(p['y'])),
                      'Опора TSS, артикул '+p['key']+'. Размеры подошвы в мм.',
                      ('Примерно как вес груза %s кг на этой опоре. Сила %s кН.'%(check.fmt(v),check.assembly.mm(v*check.KGF))) if v is not None else 'Нужно уточнить распределение веса.',
                      ('Ориентир для одной опоры %s кН.'%check.fmt(cap*check.KGF)) if cap else 'Укажите основание в окне рамы.')
            row=line((p['name'],p['size'],check.fmt(v),check.fmt(cap)),False,
                     v is not None and abs(v-a['peak']['value'])<.001,bool(v and cap and v>cap+1.e-7),comments)
            row.ToolTip='Артикул %s · X %s мм  Y %s мм'%(p['key'],check.fmt(p['x']),check.fmt(p['y']))
            self.supports.Children.Add(row)
        study=a['study']
        if study:
            peak=study['peak']
            self.profileInfo.Text=('По балкам и траверсам — около %s кг (%s · %s). Прогиб %s равен %s мм из %s мм.'%
                      (check.fmt(study['limit']),study['name'],study['reason'],peak['label'],check.assembly.mm(peak['sag']),check.assembly.mm(peak['limit'])))
            self.modelInfo.Text='Для одного блока на двух траверсах приняты шарнирные опоры. Проверяем прогиб до 1/200 пролёта и напряжение до 160 МПа. '
            if a['foot_kg'] is not None:
                self.footInfo.Text='Только по опорам — около %s кг. Предел всей рамы может быть ниже.'%check.fmt(a['foot_kg'])
        else:self.modelInfo.Text='В эскизе рама жёсткая, все опоры одинаково податливы. '
        self.modelInfo.Text+='Вес приложен по центру габарита. Учтены смещение, масса профилей и опор. Подтвердите точки контакта, узлы, устойчивость, основание и внешние нагрузки. До монтажа нужна проверка конструктора.'
        self.notes.Text='\n'.join('• '+t for t in a['notes'])
        if a['fail']:
            self.banner.Background=brush('#FFE8E1')
            self.status.Foreground=brush('#892A15')
        elif a['limit'] and a['surface'] and a['weight'] and a['complete'] and not a['notes']:
            self.banner.Background=brush('#E3F5E7')
            self.status.Foreground=brush('#175C24')
        self.result=a
        self.export.IsEnabled=True

    def request(self):
        if not self.result:raise ValueError('Пересчитайте нагрузки.')
        mark=self.mark.Text.strip()
        if not mark:raise ValueError('Укажите марку рамы.')
        if len(self.visuals)==1:
            self.visuals.append(('Взрыв-схема и позиции ведомости',
                sheet_render.preview(self.payload['drawing'],True,red_beams=self.payload['red_beams'])))
        return check.report(self.payload,self.result,mark),self.visuals

    def _save(self,*args):
        try:
            data,visuals=self.request()
            path=frame_request.save(self.window,data,visuals)
            if path:
                self.message.Text='Запрос сохранён. Путь к файлу во всплывающей подсказке.'
                self.message.ToolTip=path
        except Exception as exc:
            self.message.Text='Не удалось сохранить запрос. '+unicode(exc)
