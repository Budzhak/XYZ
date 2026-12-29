# -*- coding: utf-8 -*-
"""Manual single beam. Only axial and flexural stresses, deflection, uplift."""
from __future__ import unicode_literals
from . import beam_loads as loads, span_readout as v, span_forces


def supports(r):
    # No hardware is selected in the manual solver.
    return span_forces.forces(dict(walls=True,kit=dict(parts=[])),0,dict(tie_kg=[0.,0.]),dict(r,at_support_kg=[0.,0.]))


def _good(r):
    return (r['max_abs_deflection_mm']<=r['span_mm']/200. and r['stress_mpa']<=160.
            and max(r['tie_kn'])*1000.<=160.*r['tie_mm2'] and max(r['uplift_kn'])<=1.e-8)


def estimate(r):
    if not r['applied_kn'] or r['pending']:
        return None
    profile=next(i for i,rec in enumerate(loads.PROFILES) if rec[0]==r['profile'])
    # Bisect on total force in kN. Searching a multiplier loses resolution
    # for large entries and can create individual trial forces above the input limit.
    shares=[(x,q/r['applied_kn']) for x,q in r['extra_loads'] if q>0.]
    def test(kn):
        src=[dict(id=str(n),mode=3,x1=x,force=q*kn) for n,(x,q) in enumerate(shares) if q*kn>0.]
        return _good(loads.study(src,r['span_mm'],profile,r['left'],r['right'],r['reach'],r['rise'],r['tie_mm2']))
    if not test(0.):
        return None
    lo,hi=0.,1.
    while test(hi):
        if hi>=1.e6:
            return None  # No bound in the range we can reliably test.
        lo,hi=hi,min(1.e6,hi*2.)
    for _ in range(22):
        mid=(lo+hi)*.5
        if test(mid):
            lo=mid
        else:
            hi=mid
    return lo/loads.G


def uplift(r):
    return [side for side,value in zip(v.SIDE,r['uplift_kn']) if value>1.e-8]


def status(r):
    notes=[]
    if uplift(r):
        notes.append('Отрыв — балка тянет крепление вверх (%s).'%', '.join(uplift(r)))
    if r['stress_mpa']>160.:
        notes.append('Перегружен профиль.')
    if r['max_abs_deflection_mm']>r['span_mm']/200.:
        notes.append('Слишком большой прогиб.')
    if max(r['tie_kn'])*1000.>160.*r['tie_mm2']:
        notes.append('Перегружена тяга.')
    if not r['extra_loads']:
        notes.append('Показан только собственный вес балки.')
    if r['pending']:
        notes.append('Осталось уточнить %d из %d.'%(len(r['pending']),len(r['by_id'])))
    elif r['extra_loads'] and not uplift(r):
        cap=estimate(r)
        if cap is not None:
            notes.append('Предел по профилю и тягам при том же расположении ≈ %s кг. Проверьте узлы.'%v.cap_fmt(cap))
        else:
            notes.append('Предел не определён. Проверьте опирание пустой балки и точки приложения сил.')
    if any(on and not t for on,t in zip((r['left'],r['right']),r['tie_kn'])):
        notes.append('Есть ненатянутая тяга.')
    return ' '.join(notes)


def hints(r):
    mass=('Назначено — часть веса, которую несёт эта балка.\n'
          'Сама балка весит %s. Всего на опорах ≈ %s.\n'
          'Вес тяг и крепежа здесь не добавляется автоматически.'%(
              v.mass(r['self_kn']/loads.G),v.mass(r['total_load_kn']/loads.G)))
    forces=('Из стены — тяга на вырыв. К стене — прижим. Вверх и вниз — сдвиг.\n'
            'Это силы на узел целиком. По ним нельзя судить о запасе одного анкера.\n'
            '1 кН ≈ 102 кгс. 1 кгс — вес груза массой 1 кг.\n'
            'Балка прогнулась на %s мм. Для сравнения берём 1/200 пролёта.'%
            v.fmt(r['max_abs_deflection_mm'],3))
    check=('Напряжение в профиле %s МПа из принятых для эскиза 160 МПа.\n'
           'Предел ищем, меняя все грузы в одной пропорции без их перемещения.\n'
           'Вес балки постоянный. Стену и анкеры проверяют отдельно.'%v.fmt(r['stress_mpa'],2))
    if r['pending']:
        check='Пока в расчёт не вошли элементы с номерами %s.\n'%', '.join(r['pending'][:8])+check
    if uplift(r):
        check='Даже при малом прогибе отрыв не допускается в этой схеме.\n'+check
    return mass,forces,check


def text(r):
    now=('Назначено ≈ %s кг   ·   Балка ≈ %s кг'%(v.fmt(r['applied_kn']/loads.G),v.fmt(r['self_kn']/loads.G)))
    if not _good(r):
        now+='   ·   Не проходит'+(' (отрыв)' if uplift(r) else '')
    elif r['pending']:
        now+='   ·   Нагрузка неполная'
    elif r['applied_kn']:
        now+='   ·   По сечению и прогибу проходит'
    items=supports(r)
    detail=[]
    for key in ('wall','brace'):
        row=['%s   %s, %s'%(v.SIDE[t['side']],v.direct(t),v.vert(t)) for t in items if t['key']==key]
        if row:
            detail.append(('Торец' if key=='wall' else 'Тяга')+'   ·   '+'   /   '.join(row))
    return now,'Силы на стену в кгс   ·   Прогиб %s из %s мм\n'%(v.fmt(r['max_abs_deflection_mm'],2),v.fmt(r['span_mm']/200.,2))+'\n'.join(detail)


def prepare(r,inputs):
    cap=None if uplift(r) else estimate(r)
    state,info=text(r)
    tables=[('Точки приложения сил',['Элемент','X от левой опоры, мм','Вниз, кгс'],
             [(item['name'],v.fmt(x,2),v.kgf(q)) for item in inputs for x,q in r['by_id'][item['id']]]),
            ('Силы на крепления в стенах, кгс',['Узел','Поперёк стены','Вдоль стены','Вместе'],
             [(v.name(t),v.direct(t),v.vert(t),v.kgf(t['total'])) for t in supports(r)])]
    notes=['Одна балка. Крепёж и собственная масса тяг не заданы. Предел всей конструкции требует проверки.',
           'Статика. Приняты 160 МПа, L/200. В расчёте предела масштабируются назначенные нагрузки при том же расположении. Вес балки постоянный.',v.SAFETY]
    if r['pending']:
        notes.append('Остались неназначенные нагрузки — '+', '.join(r['pending']))
    if r['separate']:
        notes.append('Вне балки — '+', '.join(r['separate']))
    if r['left'] or r['right']:
        notes.append('Вылет тяги %s мм, подъём %s мм, расчётная площадь %s мм².'%(v.fmt(r['reach']),v.fmt(r['rise']),v.fmt(r['tie_mm2'])))
    return dict(title='Балка между стенами · ручной расчёт',mark='Б-01',status=state,
                summary=[('Профиль',r['profile']),('Пролёт',v.fmt(r['span_mm'])+' мм'),
                         ('Прогиб',v.fmt(r['max_abs_deflection_mm'],3)+' мм'),
                         ('Предел только по балке и тягам','≈ '+v.cap_fmt(cap)+' кг' if cap is not None else 'нет оценки')],
                tables=[t for t in tables if t[2]],notes=notes,
                questions=['Проверьте профиль и узлы с учётом основания, вырыва и сдвига.',
                           'Укажите предел для данной схемы, нужные усиления и полный комплект с артикулами.'],
                order=[],sources=[v.UNIT_SOURCE,v.ANCHOR_SOURCE])