# -*- coding: utf-8 -*-
"""Черновики легенды (lib/xyz_legend_gfx.py).

Временные виды «db_Черновик…», которые создаёт этот же инструмент, нужно убрать
из проекта — чужие легенды («db_УО_*») не трогаем.

06.12.2026: предпросмотр легенды и миниатюры графов сняты по решению инженера.
Вместе с ними ушли выгрузка PDF, нарезка растров и внешний интерпретатор — плагин
больше ни от чего внешнего не зависит. Осталась только уборка черновиков.
"""
from __future__ import division

import xyz_legend as L

DRAFT_PREFIX = u'db_Черновик'
DRAFT_NAME = u'db_Черновик db_Легенда_Обозначений'


# ---------------------------------------------------------------- черновик
def drafts(doc):
    """Черновые легенды этого инструмента (префикс «db_Черновик»)."""
    res = []
    for v in L.legends(doc):
        try:
            if (v.Name or u'').startswith(DRAFT_PREFIX):
                res.append(v)
        except Exception:
            pass
    return res


def drop_drafts(doc):
    """Убрать черновики (свои). Чужие легенды («db_УО_*») не трогаем."""
    n = 0
    for v in drafts(doc):
        try:
            doc.Delete(v.Id)
            n += 1
        except Exception:
            pass
    return n
