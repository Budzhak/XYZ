# -*- coding: utf-8 -*-
"""Standalone connector graph checks. No Revit session or third-party packages."""
import os
import sys
import unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'lib'))
from xyz_roof import beam_network as net


class NetworkTests(unittest.TestCase):
    def test_connections(self):
        run()

class Bag(object):
    def __init__(self, **kw):
        self.__dict__.update(kw)


class Id(object):
    def __init__(self, n):
        self.Value = n


class Spec(object):
    def Equals(self, other):
        return self is other


class P(object):
    def __init__(self, key, value, spec=None):
        self.Definition = Bag(Name=key, GetDataType=lambda: spec)
        self.HasValue = True
        self.StorageType = 1 if spec else 2
        self.value = value

    def AsString(self):
        return self.value if self.StorageType == 2 else None

    def AsValueString(self):
        return str(self.value)

    def AsDouble(self):
        return self.value


class Port(object):
    def __init__(self, owner, domain, kind='end'):
        self.Owner, self.Domain, self.ConnectorType = owner, domain, kind
        self.AllRefs, self.IsConnected = [], True
        self.real = []
        self.Shape, self.Radius = 0, 0.25
        owner.MEPModel.ConnectorManager.Connectors.append(self)

    def IsConnectedTo(self, other):
        return other in self.real


def link(a, b, d='air', kind='end', real=True):
    aa, bb = Port(a, d), Port(b, d, kind)
    aa.AllRefs.append(bb)
    bb.AllRefs.append(aa)
    if real:
        aa.real.append(bb)
        bb.real.append(aa)


class E(object):
    def __init__(self, n, category=1):
        self.Id = Id(n)
        self.Category = Bag(Id=Id(category), Name=u'Категория')
        self.UniqueId = 'U' + str(n)
        self.Name = 'N' + str(n)
        self.MEPModel = Bag(ConnectorManager=Bag(Connectors=[]))
        self.Parameters = []
        self.insulation, self.lining = [], []

    def GetTypeId(self):
        return Id(-self.Id.Value)

    def LookupParameter(self, name):
        for p in self.Parameters:
            if p.Definition.Name == name:
                return p
        return None


class Insulation(E):
    @staticmethod
    def GetInsulationIds(doc, eid):
        return doc.GetElement(eid).insulation

    @staticmethod
    def GetLiningIds(doc, eid):
        return doc.GetElement(eid).lining


class System(E):
    pass


class Doc(dict):
    def GetElement(self, eid):
        return self.get(eid.Value)


DB = Bag(BuiltInCategory=Bag(OST_DuctInsulations=4, OST_DuctLinings=5),
         ElementId=Id, ConnectorType=Bag(End='end', Curve='curve', Physical='physical'),
         ConnectorProfileType=Bag(Round=0), StorageType=Bag(Double=1, String=2, Integer=3),
         SpecTypeId=Bag(Mass=Spec(), Number=Spec(), Length=Spec()),
         UnitUtils=Bag(ConvertFromInternalUnits=lambda x, unit: x), UnitTypeId=Bag(Kilograms=0),
         Domain=Bag(DomainHvac='air', DomainPiping='pipe'),
         MEPSystem=System, InsulationLiningBase=Insulation, ElementType=type(None))


def mock_mass(e, typ, notes=None):
    if e.Id.Value == 1:
        return 125.0
    if e.Id.Value == 2 and notes is not None:
        notes.append(u'Элемент 2. Не указаны единицы массы. ADSK_Масса (тип) = 49 без единиц. Уточните массу вручную.')
    return None


def helpers():
    return Bag(DB=DB, _CATEGORIES={1: 'OST_MechanicalEquipment', 2: 'OST_DuctAccessory',
                                    3: 'OST_PipeCurves'},
               _id=lambda i: i.Value, _mass_kg=mock_mass, _part_of_frame=lambda e, t: False)


def graph():
    doc = Doc((n, E(n, 2)) for n in range(1, 21))
    doc[1].Category.Id.Value = 1
    doc[1].Parameters = [P('Unit weight', 125., DB.SpecTypeId.Mass)]
    doc[2].Parameters = [P(u'ADSK_Размер_Длина', 470. / 304.8, DB.SpecTypeId.Length)]
    doc[-2] = E(-2)
    doc[-2].Parameters = [P(u'ADSK_Марка', 'TEST-7'), P(u'Изготовитель', 'Factory'),
                          P(u'ADSK_Масса', 49., DB.SpecTypeId.Number)]
    doc[8], doc[9] = Insulation(8, 4), Insulation(9, 5)
    doc[2].insulation = [Id(8), Id(8)]
    doc[2].lining = [Id(9)]
    doc[8].Thickness = 10. / 304.8
    doc[10] = System(10)
    doc[11].SuperComponent = doc[2]
    doc[12] = E(12, 3)
    doc[12].Location = Bag(Curve=Bag(Length=2.0))
    for k in range(1, 6):
        link(doc[k], doc[k+1])
    link(doc[1], doc[1])
    link(doc[1], doc[2])
    link(doc[1], doc[8])
    link(doc[1], doc[10])
    link(doc[1], doc[11])
    link(doc[1], doc[12], 'pipe', 'curve')
    link(doc[1], doc[13], 'electric')
    link(doc[1], doc[14], 'pipe', 'logical')
    link(doc[1], doc[15], 'air', 'physical', False)
    link(doc[1], doc[16], 'air', 'physical')
    link(doc[8], doc[17])
    return doc


def check_graph():
    doc = graph()
    chosen, info = net.discover(doc, [dict(id=2),dict(id=2)], selected_only=True)
    assert set(r['id'] for r in chosen) == set(['2','8','9'])
    assert not info
    rows, warning = net.discover(doc, [dict(id=1, uid='U1'), dict(id='1')])
    by = dict((item['id'], item) for item in rows)
    assert len(by) == len(rows) == 9, rows
    assert set(int(k) for k in by) == set([1, 2, 3, 4, 5, 8, 9, 12, 16]), by
    assert by['1']['mass_kg'] == 125.0 and by['1']['selected']
    assert by['2']['mass_kg'] is None and not by['2']['selected']
    assert u'49 без единиц' in by['2']['info'] and '470' in by['2']['info']
    assert by['2']['model'] == 'TEST-7' and by['2']['maker'] == 'Factory'
    assert by['5']['via'] == '4' and by['9']['via'] == '2'
    assert '10 ' in by['8']['info'] and '609,6' in by['12']['info']
    assert by['12']['run_mm'] == 609.6
    assert by['2']['run_mm'] is None
    assert u'Вложенные' in warning and '36' in warning
    rows, warning = net.discover(doc, dict(items=[dict(id=1), dict(id=2), dict(id=6)]))
    assert [r['id'] for r in rows if r['selected']] == ['1', '2', '6']
    assert all(r['via'] is None for r in rows[:3])
    rows, warning = net.discover(doc, [dict(id=1, uid='another'), dict(id=99)])
    assert not rows and u'не полностью' in warning


def check_cap():
    doc = Doc((n, E(n)) for n in range(1, 57))
    for n in range(2, 57):
        link(doc[1], doc[n], 'pipe')
    rows, warning = net.discover(doc, [dict(id=1), dict(id=56)])
    assert len(rows) == 38 and rows[1]['id'] == '56'
    assert u'предел' in warning


def run(api=None):
    old = net._api
    try:
        net._api = api or helpers
        check_graph()
        check_cap()
        assert net.discover(None, [dict(id=1)])[0] == []
    finally:
        net._api = old
    print('OK beam_network')


if __name__ == '__main__':
    run()
