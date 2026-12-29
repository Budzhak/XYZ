# -*- coding: utf-8 -*-
"""The catalogue view must count only representatives of verified sales units."""
from __future__ import unicode_literals

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib'))
from xyz_roof import span_order as order


class Object(object):
    def __init__(self, **values):
        self.__dict__.update(values)


class Definition(object):
    def __init__(self, guids):
        self.IncludeLinkedFiles = True
        self.available = [Object(FieldType='instance', ParameterId=Object(Value=k)) for k in guids]
        self.columns = []
        self.filters = []
        self.sort = []

    def GetSchedulableFields(self):
        return self.available

    def AddField(self, f):
        key = 'count' if f == 'count' else f.ParameterId.Value
        column = Object(FieldId=key, IsHidden=False)
        self.columns.append(column)
        return column

    def AddFilter(self, condition):
        self.filters.append(condition)

    def AddSortGroupField(self, field):
        self.sort.append(field)


class Member(object):
    def __init__(self, eid, values):
        self.Id = eid
        self.values = values

    def get_Parameter(self, field):
        return Object(AsString=lambda: self.values[field])


class OrderTests(unittest.TestCase):
    def setUp(self):
        self.real = order.DB
        self.kit = dict(order=[dict(sku='09369002', name='TSC 41×41×3000', qty=1),
                               dict(sku='09135002', name='TPB 5F2', qty=2)], parts=[])
        self.keys, self.els = {}, []
        for i, (row, batch, flag) in enumerate(((0, 'a', '1'), (0, 'a', '0'),
                                                (1, 'b', '1'), (1, 'c', '1'), (None, '', '0'))):
            sale = self.kit['order'][row] if row is not None else dict(sku='', name='')
            part = dict(sku=sale['sku'], key=str(i), stock=sale['name'], batch=batch, purchase=flag)
            self.kit['parts'].append(part)
            self.keys[part['key']] = Object(Value=100+i)
            if flag == '1':
                self.els.append(Member(self.keys[part['key']], dict(part)))
        self.fields = dict((k,n) for n,k in enumerate(('sku','stock','uid','purchase','batch')))
        self.definition = Definition(self.fields.values())
        for el in self.els:
            el.values = dict((self.fields[k],v) for k,v in el.values.items() if k in self.fields)
        self.views = []
        self.doc = Object(Regenerate=lambda: None)

        def schedule(doc, cat):
            self.assertIs(doc, self.doc)
            self.assertEqual(cat, 'generic')
            v = Object(Id='order',Definition=self.definition)
            self.views.append(v)
            return v

        def collect(doc, vid):
            self.assertEqual(vid,'order')
            return Object(WhereElementIsNotElementType=lambda: self.els)

        order.DB = Object(
            Category=Object(GetCategory=lambda doc,c: Object(Id=c)),
            BuiltInCategory=Object(OST_GenericModel='generic'),
            ViewSchedule=Object(CreateSchedule=schedule), ElementId=Object(InvalidElementId=-1),
            SharedParameterElement=Object(Lookup=lambda d,g: Object(Id=Object(Value=g))),
            ScheduleFieldType=Object(Instance='instance',Count='count'),
            ScheduleFieldDisplayType=Object(Totals='sum'),
            ScheduleHorizontalAlignment=Object(Center='center'),
            ScheduleFilterType=Object(Equal='='), ScheduleFilter=lambda *args: args,
            ScheduleSortGroupField=lambda f: f, FilteredElementCollector=collect)

    def tearDown(self):
        order.DB = self.real

    def create(self):
        return order.create(self.doc,self.kit,'ПР-2','frame-uid',self.keys,self.fields)

    def test_schedule(self):
        v = self.create()
        self.assertEqual(v.Name, 'db_Рама_ПР-2 · Каталог Termoclip · Часть комплекта')
        self.assertEqual(self.views,[v])
        d = self.definition
        self.assertEqual([f.ColumnHeading for f in d.columns if not f.IsHidden],
                         ['Артикул','Изделие Termoclip / заготовка','Кол., шт.'])
        self.assertEqual([f.FieldId for f in d.columns if f.IsHidden],[2,3])
        self.assertEqual(d.filters,[(2,'=','frame-uid'),(3,'=','1')])
        self.assertEqual(d.sort,[0])
        self.assertFalse(d.IsItemized or d.IncludeLinkedFiles)
        self.assertTrue(d.ShowGrandTotal and d.ShowGrandTotalTitle)
        self.assertEqual(d.GrandTotalTitle,'Итого')
        self.assertEqual(d.columns[2].DisplayType,'sum')
        self.assertEqual(len(order._representatives(self.kit,self.keys)),3)

    def test_no_catalogue_no_schedule(self):
        self.kit = dict(parts=[self.kit['parts'][-1]], order=[])
        self.assertIsNone(self.create())
        self.assertEqual([], self.views)

    def test_reject_duplicate_and_unapproved_units(self):
        part = self.kit['parts'][2]
        saved = dict(part)
        for override in (dict(sku=''), dict(sku='unknown'),dict(batch='a'),dict(batch=''),
                         dict(stock='Wrong name'), dict(purchase='0')):
            part.update(override)
            self.assertRaises(ValueError,self.create)
            part.update(saved)
        self.kit['parts'][1]['purchase'] = '1'
        self.assertRaises(ValueError,self.create)
        self.assertFalse(self.views)

    def test_inconsistent_rows_and_blocked_kit(self):
        self.kit['blocked']=['Пересечение']
        self.assertRaises(ValueError,self.create)
        self.kit['blocked']=[]
        row = self.kit['order'][0]
        for qty in (0,-1,1.3,True,2):
            row['qty'] = qty
            self.assertRaises(ValueError,self.create)
        row['qty']=1
        self.kit['order'].append(dict(row))
        self.assertRaises(ValueError,self.create)
        self.assertFalse(self.views)

    def test_check_result_and_fields(self):
        self.els[0].values[self.fields['stock']] = 'Wrong name'
        self.assertRaises(ValueError,self.create)
        self.els.pop(0)
        self.assertRaises(ValueError,self.create)
        self.els.append(Member(Object(Value=9999),self.els[0].values))
        self.assertRaises(ValueError,self.create)
        self.definition.available=[]
        self.assertRaises(ValueError,self.create)


if __name__ == '__main__':
    unittest.main()
