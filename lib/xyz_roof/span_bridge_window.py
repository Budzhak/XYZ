# -*- coding: utf-8 -*-
"""Preview a pair of existing parallel beams and two longitudinal members."""
from __future__ import unicode_literals
from System.Windows import SystemParameters, GridLength, GridUnitType, FontWeights, Thickness, TextAlignment
from System.Windows.Controls import TextBlock, Grid, ColumnDefinition, Canvas
from System.Windows.Markup import XamlReader
from . import span_bridge, span_bridge_plot, span_bridge_iso, span_readout as v, beam_plot, beam_loads
from .span_help import tip
from .beam_window import read, visible, fmt


class Bridge(object):
    def __init__(self,owner,theme,plan,mark):
        self.window=w=XamlReader.Parse(read('SpanBridge').replace('XYZ_THEME_URI',theme))
        if owner is not None:
            w.Owner=owner
        w.Width=min(w.Width,SystemParameters.WorkArea.Width-24)
        w.Height=min(w.Height,SystemParameters.WorkArea.Height-35)
        for key in ('scope request apply items source span less reset more rangeHint shift profile state info '
                    'after plotChoice explain model iso diagram drawing graph plot table note').split():
            setattr(self,key,w.FindName(key))
        self.plan,self.mark,self.data=plan,mark,None
        self.options=span_bridge.options(plan)
        self.busy=True
        for item in self.options:
            self.items.Items.Add(item['name']+' · '+str(item['id']))
        for profile in beam_loads.PROFILES:
            self.profile.Items.Add(profile[0])
        self.profile.SelectedIndex=2
        self.items.SelectedIndex=0 if self.options else -1
        self.busy=False
        self.items.SelectionChanged+=self.choose
        self.profile.SelectionChanged+=self.update
        self.plotChoice.SelectionChanged+=self.chart
        self.after.Click+=self.chart
        self.shift.TextChanged+=self.pending
        self.span.TextChanged+=self.pending
        self.apply.Click+=self.update
        self.less.Click+=lambda *a:self.move(-100.)
        self.more.Click+=lambda *a:self.move(100.)
        self.reset.Click+=lambda *a:self.move(0.)
        self.request.Click+=self.save
        for c,h in ((self.span,'Расстояние вдоль установки между осями двух балок. Обе оси смещаем поровну от середины.'),
            (self.shift,'Где находится центр тяжести вдоль установки. При нуле подвесы каждого ряда несут одинаковую долю.'),
            (self.source,'Берём две оси верхних балок и исходные точки подвеса выбранного элемента. Проверьте их по паспорту.'),
            (self.profile,'Ширина, высота и толщина стали в миллиметрах. Выбор меняет массу, прогиб и напряжения продольных профилей.'),
            (self.items,'В списке оборудование с точками подвеса на двух разных балках. Номер после имени — ID в модели.'),
            (self.request,'Сохранить запрос с планом, объёмной схемой и эпюрами независимо от выбранного вида.'),
            (self.plotChoice,'Откройте 3D-схему, план или эпюры для выбранной балки или продольного профиля.'),
            (self.after,'Снимите флажок, чтобы увидеть усилия и прогиб поперечной балки без продольных профилей.'),
            (self.reset,'Совместить балки с рядами точек подвеса. Останется только добавка веса продольных профилей.'),
            (self.more,'Раздвинуть балки по 50 мм в каждую сторону.'),(self.less,'Сдвинуть балки к центру на 50 мм каждую.')):
            tip(c,h)
        self.choose()

    def choose(self,*args):
        if self.busy:
            return
        if not self.options or self.items.SelectedIndex<0:
            self.clear('Нужна установка с двумя рядами подвесов на двух балках.')
            self.apply.IsEnabled=self.less.IsEnabled=self.more.IsEnabled=self.reset.IsEnabled=False
            return
        self.opt=o=self.options[self.items.SelectedIndex]
        self.busy=True
        self.shift.Text='0'
        self.span.Text=fmt(o['pitch_mm'])
        self.source.Text='Б%d и Б%d   ·   точек на установке %d\nМежду рядами %s мм'%(o['indices'][0]+1,o['indices'][1]+1,2*o['count'],v.fmt(o['pitch_mm']))
        self.rangeHint.Text=('От %s до %s мм. '%(v.fmt(o['pitch_mm']),v.fmt(o['max_span_mm'])) if o['max_span_mm']>o['pitch_mm']+.01 else 'Расстояние фиксировано. ')+(o.get('reason') or '')
        tip(self.rangeHint,'Расстояние между осями балок. Длину реза профиля и допустимый пролёт уточняют по узлам опирания.')
        self.busy=False
        self.update()

    def clear(self,msg):
        self.data=None
        self.request.IsEnabled=False
        self.iso.Children.Clear()
        self.drawing.Children.Clear()
        self.plot.Children.Clear()
        self.table.Children.Clear()
        self.state.Text=msg
        self.info.Text=self.note.Text=self.scope.Text=self.explain.Text=''
        self.state.ToolTip=self.info.ToolTip=self.scope.ToolTip=None
        self.after.IsEnabled=self.plotChoice.IsEnabled=False

    def pending(self,*args):
        if not self.busy:
            self.clear('Нажмите Enter, чтобы сравнить варианты.')

    def move(self,step):
        o=self.opt
        try:
            now=float(self.span.Text.strip().replace(',','.'))
        except ValueError:
            now=o['pitch_mm']
        span=min(o['max_span_mm'],max(o['pitch_mm'],now+step)) if step else o['pitch_mm']
        self.span.Text=fmt(span)
        self.update()

    def line(self,labels,hints,header=False):
        row=Grid()
        if header:
            row.Background=beam_plot._brush('E7F1EB')
        for i,(text,hint,width) in enumerate(zip(labels,hints,(2.3,1.,1.,1.35))):
            col=ColumnDefinition()
            col.Width=GridLength(width,GridUnitType.Star)
            row.ColumnDefinitions.Add(col)
            block=TextBlock()
            block.Text=text
            block.Margin=Thickness(7,4,7,4)
            if header or i==2:
                block.FontWeight=FontWeights.SemiBold
            if i:
                block.TextAlignment=TextAlignment.Right
            tip(block,hint)
            Grid.SetColumn(block,i)
            row.Children.Add(block)
        self.table.Children.Add(row)

    def compare(self,title,old,new,unit,helptext):
        def show(value):
            if value is None:
                return 'нужна сверка'
            return (v.cap_fmt(value) if unit=='кг' and old else v.fmt(value,2))+' '+unit
        change='—'
        if None not in (old,new):
            diff=new-old
            change='без изменения' if abs(diff)<.005 else ('+' if diff>0 else '')+v.fmt(diff,2)+' '+('п. п.' if unit=='%' else unit)
        self.line((title,show(old),show(new),change),
                  (helptext,'Без профилей. '+helptext,'С профилями. '+helptext,'Изменение относительно прямого подвеса. '+helptext))

    def update(self,*args):
        if self.busy or not self.options:
            return
        self.busy=True
        try:
            o=self.opt
            span=float(self.span.Text.strip().replace(',','.'))
            if abs(span-o['pitch_mm'])<.001:
                span=o['pitch_mm']
            if abs(span-o['max_span_mm'])<.001:
                span=o['max_span_mm']
            self.data=d=span_bridge.study(self.plan,o['id'],span,float(self.shift.Text.strip().replace(',','.')),self.profile.SelectedIndex)
            self.table.Children.Clear()
            self.more.IsEnabled=span<o['max_span_mm']-.01
            self.less.IsEnabled=span>o['pitch_mm']+.01
            self.scope.Text='%s    ·    Балок 2    ·    Продольных профилей %d'%(v.mass(d['kg']),d['count'])
            tip(self.scope,'Указана масса выбранной установки. Ниже сравниваем силы от неё и добавленных профилей.')
            self.state.Text=d['title']
            tip(self.state,'Сравнение по изгибу и прогибу профилей. Отдельно нужны данные соединений, стен или плиты.')
            self.info.Text='Профили добавляют %s. Проверьте соединения и крепления к основанию.'%v.mass(d['added_kg'])
            tip(self.info,'Собственная масса продольных профилей передаётся на обе балки. Для оценки новой схемы надо учесть и массу подобранных узлов.')
            self.line(('Сравнение','Без связей','Со связями','Разница'),
                      ('Одинаковый груз в обоих вариантах.','Исходное положение балок.','Добавлены продольные профили.','Из второго значения вычитаем первое.'),True)
            for k,idx in enumerate(d['indices']):
                self.compare('На Б%d от установки и связей'%(idx+1),d['before_kg'][k],d['after_kg'][k],'кгс',
                             'Сила от выбранного груза и продольных профилей на одну балку. Другие нагрузки здесь не показаны.')
            sag='Наибольший прогиб этой балки с учётом приходящихся на неё нагрузок. Чем меньше, тем жёстче.'
            for b in d['beams']:
                self.compare('Прогиб Б%d'%(b['index']+1),b['before']['max_abs_deflection_mm'],b['after']['max_abs_deflection_mm'],'мм',sag)
            self.compare('Загрузка профилей',d['before_ratio']*100.,d['after_ratio']*100.,'%',
                         'Наибольшая доля предела по напряжению и прогибу среди оцениваемых профилей. Выше 100% — превышение. Разница в процентных пунктах.')
            self.compare('По профилям и верхним узлам',d.get('before_known_kg'),d.get('after_known_kg'),'кг',
                         'Ориентир по массе выбранной установки при заданном центре тяжести. Все прочие нагрузки фиксированы. Учитываются только известные пределы. Нижние подвесы и новые стыки требуют проверки.')
            if d.get('after_by'):
                self.info.Text='Добавлено %s. Ограничение до изменения — %s, после — %s.'%(v.mass(d['added_kg']),d['before_by'] or 'уточнить',d['after_by'])
            self.note.Text='Сравнение при одном положении груза. '+' '.join(d['notes'])
            tip(self.note,'Подбор профилей и соединений требует проверки производителя. При изменении осей перепроверьте места опирания.')
            self.plotChoice.IsEnabled=True
            index=self.plotChoice.SelectedIndex
            self.plotChoice.Items.Clear()
            self.plotChoice.Items.Add('3D пары балок')
            self.plotChoice.Items.Add('План со связями')
            for j in d['indices']:
                self.plotChoice.Items.Add('Эпюры Б%d'%(j+1))
            for n in range(len(d['rails'])):
                self.plotChoice.Items.Add('Профиль '+('Л','Пр')[n])
            self.plotChoice.SelectedIndex=max(0,min(index,self.plotChoice.Items.Count-1))
            span_bridge_iso.draw(self.iso,d)
            span_bridge_plot.draw(self.drawing,d)
            self.request.IsEnabled=True
        except ValueError as exc:
            self.clear('Проверьте расстояние и сдвиг центра тяжести.' if 'float' in unicode(exc) else unicode(exc))
        finally:
            self.busy=False
        self.chart()

    def chart(self,*args):
        if self.busy or not self.data:
            return
        i=self.plotChoice.SelectedIndex
        self.after.Visibility=visible(i in (2,3))
        self.after.IsEnabled=i in (2,3)
        self.model.Visibility=visible(i==0)
        self.diagram.Visibility=visible(i==1)
        self.graph.Visibility=visible(i>=2)
        self.explain.Text='Наведите на точку подвеса, чтобы узнать усилие.' if i<2 else 'Наведите на эпюру, чтобы узнать значение в этой точке.'
        if i>=2:
            r=self.data['beams'][i-2]['after' if self.after.IsChecked else 'before'] if i<4 else self.data['rails'][i-4]['result']
            if i>=4 and self.data['seats_mm'][0]==0.:
                self.explain.Text='Груз передан прямо над опорами. Профиль гнётся только от своего веса.'
            self.plot.Children.Clear()
            beam_plot.draw(self.plot,r)

    def export_plan(self):
        # A collapsed Viewbox cannot be captured. Keep the current view intact.
        if self.drawing.IsVisible:
            return self.drawing
        canvas=Canvas()
        span_bridge_plot.draw(canvas,self.data)
        return canvas

    def save(self,*args):
        if self.data:
            from . import span_bridge_request
            span_bridge_request.save(self.window,self.data,self.export_plan(),self.mark)


def show(owner,theme,plan,mark):
    Bridge(owner,theme,plan,mark).window.ShowDialog()
