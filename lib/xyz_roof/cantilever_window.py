# -*- coding: utf-8 -*-
"""Review two wall-mounted consoles without committing geometry or placing an order."""
from __future__ import unicode_literals
from System.Windows import SystemParameters, MessageBox, TextWrapping
from System.Windows.Controls import TextBlock
from System.Windows.Markup import XamlReader
from .beam_window import read, visible
from .beam_plot import _line, _shape, _dot, _label, _brush
from . import cantilever as c

_INK='20372B'
_MUTED='52695C'
_G='23734D'
_BEAM='226892'
_F='A0470D'
_CLOUD='E7F1EC'


def box(canvas,x,y,w,h,fill,edge):
    _shape(canvas,[(x,y),(x+w,y),(x+w,y+h),(x,y+h)],fill,edge,1.3)


def arrow(canvas,x,y,xx,yy,color):
    from math import hypot
    d=hypot(xx-x,yy-y)
    if d<1.:
        return
    a,b=(xx-x)/d,(yy-y)/d
    _line(canvas,x,y,xx-5*a,yy-5*b,color,2.4)
    _shape(canvas,[(xx,yy),(xx-9*a-4*b,yy-9*b+4*a),(xx-9*a+4*b,yy-9*b-4*a)],color)


def draw(canvas,r):
    canvas.Children.Clear()
    # Two distinct orthographic sketches. Each view has its own horizontal scale.
    def t(s,x,y,col=_INK,size=13.,bold=False,center=.5):
        hint=None
        if s.startswith('До центра'):
            hint='Расстояние от стены до линии действия веса груза. При увеличении вылета растёт момент.'
        elif s.startswith('Между осями'):
            hint='Расстояние между консолями вдоль стены. Сдвиг груза перераспределяет нагрузку между ними.'
        elif s.startswith('Вылет'):
            hint='Полная длина консоли от стены до свободного торца.'
        elif s.startswith(('Левая','Правая')):
            hint='Часть общего груза над этой консолью. Её собственный вес учтён в усилии вниз по стене.'
        elif s.startswith(('Центр','Груз')):
            hint='Здесь приложен вес всего груза. Масса самих консолей учтена дополнительно.'
        elif s=='Вырыв':
            hint=_HELP['pull']
        elif s=='Вниз':
            hint=_HELP['shear']
        elif s=='Прижатие':
            hint='Нижняя часть пластины давит на стену. Вместе с верхним креплением она удерживает консоль от поворота.'
        elif x==360:
            hint='Расстояние между верхним рядом анкеров и центром зоны прижатия пластины. Большее плечо уменьшает вырыв.'
        _label(canvas,s,x,y,col,size,bold,center,hint)
    def dim(a,b,y,v):
        for x in (a,b):
            _line(canvas,x,y-5,x,y+5,_MUTED)
        _line(canvas,a,y,b,y,_MUTED)
        t(v,(a+b)*.5,y+15,_MUTED,12.5)
    _line(canvas,337,10,337,286,'DCE7DE')
    t('Спереди',165,17,_INK,15.,True)
    t('Вид сбоку  ·  схема сил',530,17,_INK,15.,True)
    box(canvas,32,93,266,72,'EDF3F7','809CA5')
    t('Груз   '+c.quantity(r['load'],'кг',2),165,130,_INK,15.,True)
    x=165+266*r['dx']/r['width']
    arrow(canvas,x,44,x,92,_F)
    t('Центр тяжести',max(67,min(x,263)),35,_F,12.5)
    d=133.*r['spacing']/r['width']
    for i,axis in enumerate((165-d,165+d)):
        row=r['rows'][i]
        box(canvas,axis-12,166,24,17,_BEAM,_BEAM)
        arrow(canvas,axis,184,axis,217,_G)
        cx=(89,241)[i]
        t(row['side']+'  '+c.quantity(row['payload'],'кг'),cx,234,_G,13.,True)
    dim(165-d,165+d,262,'Между осями  '+c.quantity(r['spacing'],'мм'))
    # Wall forces are the forces applied to the wall, not support reactions on the arm.
    a=414.
    sc=283./max(r['length'],r['gap']+r['depth'])
    b=a+sc*r['length']
    eq=a+sc*r['gap']
    loadx=a+sc*r['reach']
    box(canvas,a-19,50,18,190,'ECF1EE','84998A')
    for i in range(13):
        y=51+i*13
        _line(canvas,a-18,y+13,a-2,y,'B3C5BA')
    box(canvas,a,87,7,141,'607889','456074')
    box(canvas,a+7,155,max(1,b-a-7),10,_BEAM,_BEAM)
    box(canvas,eq,106,r['depth']*sc,48,'EDF3F7','809CA5')
    arrow(canvas,loadx,67,loadx,105,_F)
    dim(a,loadx,44,'До центра  '+c.quantity(r['reach'],'мм'))
    _dot(canvas,a+4,94,5,_G)
    arrow(canvas,a+5,94,a+65,94,_F)
    t('Вырыв',a+70,93,_F,13.,True,0.)
    _dot(canvas,a+4,219,5,_G)
    arrow(canvas,a+67,219,a+8,219,_G)
    t('Прижатие',a+71,219,_G,13.,True,0.)
    arrow(canvas,a+15,166,a+15,205,_BEAM)
    t('Вниз',a+24,188,_BEAM,13.,True,0.)
    _line(canvas,386,94,386,219,_MUTED)
    for y in (94,219):
        _line(canvas,382,y,391,y,_MUTED)
    t('Плечо',360,141,_MUTED,12.)
    t(c.fmt(r['z']) if r['z'] else '?',360,160,_MUTED,12.,True)
    t('мм',360,178,_MUTED,12.)
    dim(a,b,262,'Вылет  '+c.quantity(r['length'],'мм'))


_HELP = {
    'shear':'Сила, с которой вес груза и одной консоли сдвигает крепление вниз по стене.',
    'pull':'Усилие, вытягивающее весь верхний ряд анкеров этой консоли. Зависит от вылета груза и плеча крепления.',
    'moment':'Насколько груз поворачивает консоль. 1 кгс·м даёт груз массой 1 кг на плече 1 м.',
}


class CantileverWindow(object):
    def __init__(self,owner,data,theme):
        self.data=data
        self.window=w=XamlReader.Parse(read('cantilever').replace('XYZ_THEME_URI',theme))
        if owner is not None:
            w.Owner=owner
        w.Width=min(w.Width,SystemParameters.WorkArea.Width-24)
        w.Height=min(w.Height,SystemParameters.WorkArea.Height-35)
        self.fields=('load spacing gap dx dy length own arm_cg z wall arm shear pull moment').split()
        for name in self.fields+('scope footer confirmed apply save drawing mark headline banner reason titleL titleR '
                                'detailL detailR explain notes info size turn product part custom').split():
            setattr(self,name,w.FindName(name))
        self.result=None
        self.busy=True
        for length,sku,own in c.PRODUCTS:
            self.product.Items.Add('TCA 41×41×2    ·    %d мм    ·    %s'%(length,sku))
        self.product.Items.Add('Свой вариант по чертежу')
        items=data['items']
        self.scope.Text='   ·   '.join(i.get('name','') for i in items)
        self.scope.ToolTip=self.scope.Text
        self.defaults()
        s=c.suggested(data)
        preset=s['load']
        self.load.Text=c.fmt(float(preset),5) if preset is not None else ''
        self.info.ToolTip='Сумма масс выбранных изделий. При наличии сети учитываются доступные слои и стыки.'
        self.info.Text=('Масса выделения '+c.quantity(s['known'],'кг',2)+'. ' if s['known'] is not None else
                        'Есть элементы без массы. ')+('Нагрузка введена вручную в «Раме».' if data.get('manual_load_kg') else
                        'Учтите изоляцию, стыки, крепёж и общий настил.')
        if data.get('mass_enriched'):
            self.info.Text='По участку с учтёнными стыками и слоями · '+c.quantity(s['known'],'кг',2)+'.'+(' Вручную задана нагрузка.' if data.get('manual_load_kg') else '')
        if data.get('warnings'):
            self.info.Text+=' Проверьте выделение.'
            self.info.ToolTip='\n'.join(data['warnings'])
        self.product.SelectionChanged+=self.choose
        self.turn.SelectionChanged+=self.rotate
        self.inputs={}
        for key in self.fields:
            item=getattr(self,key)
            self.inputs[item]=key
            item.TextChanged+=self.changed
        self.confirmed.Click+=self.update
        self.apply.Click+=self.update
        self.save.Click+=self.export
        self.busy=False
        self.update()

    def defaults(self):
        s=c.suggested(self.data,self.turn.SelectedIndex)
        self.size.Text='По стене %s мм  ·  Глубина %s мм'%(c.fmt(s['width']),c.fmt(s['depth']))
        for key in ('spacing','dx','dy','gap'):
            getattr(self,key).Text=c.fmt(s[key],4)
        self.product.SelectedIndex=s['index']
        self.custom_fields()

    def custom_fields(self):
        custom=self.product.SelectedIndex==len(c.PRODUCTS)
        self.custom.Visibility=visible(custom)
        if custom:
            self.part.Text='Укажите массу и размеры из чертежа.'
            self.arm_cg.Text=''
        else:
            l,sku,m=c.PRODUCTS[self.product.SelectedIndex]
            self.part.Text='Termoclip · одна %s кг. Проверьте вылет.'%c.fmt(m,2)
            self.arm_cg.Text=c.fmt(l*.5)
        self.arm_cg.ToolTip='Положение по умолчанию — половина длины. Уточните по чертежу производителя.'

    def clear_limits(self):
        for key,_,_ in c.LIMITS:
            getattr(self,key).Text=''
        self.confirmed.IsChecked=False

    def rotate(self,*args):
        if not self.busy:
            self.busy=True
            try:
                self.defaults()
                self.z.Text=''
                self.clear_limits()
            finally:
                self.busy=False
            self.update()

    def choose(self,*args):
        if not self.busy:
            self.busy=True
            try:
                self.custom_fields()
                self.z.Text=''
                self.clear_limits()
            finally:
                self.busy=False
            self.update()

    def changed(self,sender,args):
        if self.busy:
            return
        self.busy=True
        try:
            self.confirmed.IsChecked=False
            if self.inputs[sender] in ('spacing','gap','dx','dy','length','own','arm_cg','z','wall'):
                self.clear_limits()
        finally:
            self.busy=False
        self.update()

    def options(self):
        opt=dict((k,getattr(self,k).Text.strip()) for k in self.fields)
        return dict(opt,index=self.product.SelectedIndex,turn=self.turn.SelectedIndex,
                    confirmed=bool(self.confirmed.IsChecked))

    def message(self,title,reason,state):
        bg,fg={'pass':('E0F5E6','135B29'),'fail':('FFE5E1','8B221C'),
               'layout':('FFE5E1','8B221C')}.get(state,('FFF6E1','773A09'))
        self.banner.Background=_brush(bg)
        self.headline.Foreground=_brush(fg)
        self.headline.Text=title
        self.reason.Text=reason

    def update(self,*args):
        if self.busy:
            return
        self.save.IsEnabled=False
        self.result=None
        self.footer.Text='Вертикальная статика. Для монтажа нужна проверка конструктора. Запрос сохраняется на диск.'
        self.footer.ToolTip=None
        try:
            r=c.calculate(self.data,self.options())
            draw(self.drawing,r)
            g=r['governs']
            if r['capacity'] is not None:
                cause='Ограничивает %s консоль · %s. При изменении вылета проверьте пределы заново.'%(g['side'].lower(),g['label'].lower()) if abs(r['dx'])>.0001 else 'Обе консоли нагружены поровну. Ограничивает проверка «%s».'%g['label']
            else:
                cause=r['notes'][0] if r['notes'] else 'Уточните пределы.'
            self.message(r['title']+'   ·   '+c.answer(r),cause,r['state'])
            for j,row in enumerate(r['rows']):
                suffix='L' if j==0 else 'R'
                getattr(self,'title'+suffix).Text=row['side']+' консоль   ·   груз '+c.quantity(row['payload'],'кг')
                panel=getattr(self,'detail'+suffix)
                panel.Children.Clear()
                for name,k,unit in [('Вниз по стене','shear','кгс'),('Вырыв верхнего ряда','pull','кгс'),('Момент у стены','moment','кгс·м')]:
                    value=row[k]
                    val=c.quantity(value,unit) if value is not None else 'уточнить'
                    if r['limits'][k] is not None and value is not None:
                        val='{} из {} {}'.format(c.fmt(value,2),c.fmt(r['limits'][k],2),unit)
                    txt=TextBlock()
                    txt.Text='%s    %s'%(name,val)
                    txt.TextWrapping=TextWrapping.Wrap
                    txt.LineHeight=20.
                    txt.ToolTip=_HELP[k]
                    if value is not None:
                        txt.ToolTip+='\n'+c.fmt(value*c.G/1000.,4)+(' кН·м' if k=='moment' else ' кН')
                        if r['limits'][k] is not None and value>r['limits'][k]:
                            txt.Foreground=_brush('972514')
                    panel.Children.Add(txt)
            known=[d['pull'] for d in r['rows'] if d['pull'] is not None]
            extra=('Наибольшая сила вырыва верхнего ряда примерно равна весу груза %s кг. '%c.fmt(max(known)) if known else
                   'Чем дальше груз от стены, тем сильнее он вытягивает верхнее крепление. ')
            self.explain.Text=extra+'Усилие относится ко всему ряду одной консоли. Делить его поровну между анкерами нельзя. Нижняя часть пластины прижимается к стене.'
            self.notes.Text='\n'.join([s for s in [c.partial(r)]+r['notes'] if s and s!=cause])
            self.result=r
            self.save.IsEnabled=True
        except Exception as exc:
            self.message('Проверьте исходные данные',exc.args[0] if exc.args else str(exc),'layout')
            self.drawing.Children.Clear()
            self.detailL.Children.Clear()
            self.detailR.Children.Clear()
            for item in (self.titleL,self.titleR,self.notes,self.explain):
                item.Text=''

    def export(self,*args):
        if self.result is None:
            return
        try:
            from . import frame_request as req
            file=req.save(self.window,c.request(self.data,self.result,self.mark.Text.strip()),
                          [('Распределение груза и усилия на стену',self.drawing)])
            if file:
                self.footer.Text='Запрос сохранён. '+file
                self.footer.ToolTip=file
        except Exception as exc:
            MessageBox.Show(self.window,'Не удалось сохранить запрос. %s'%exc,'Рама')


def show(owner,data,theme):
    from pyrevit import revit
    CantileverWindow(owner,c.enrich(data,revit.doc),theme).window.ShowDialog()
