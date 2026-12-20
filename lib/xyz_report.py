# -*- coding: utf-8 -*-
"""Отчёт о работе команды без окна (db, 20.12.2026).

Модальное окно после каждой команды тормозит работу: Revit стоит, пока окно
не закрывают, и каждое такое окно тянет тему XAML (отсюда «грузит систему»
и падение быстродействия).

Здесь отчёт уходит:
  * в журнал Revit (`Application.WriteJournalComment(text, timeStamp)`) — стоит
    ноль, ничего не блокирует, текст потом можно найти в journal.txt;
  * в служебный лог `%LOCALAPPDATA%\\Temp\\xyz_report.log` — чтобы отчёт можно
    было посмотреть, не открывая журнал Revit.

Модуль лёгкий (только Revit API, без WPF) — в отличие от xyz_forms, который
тянуть при каждом запуске команды незачем.

    import xyz_report
    xyz_report.report(uidoc, u'Выровнено марок: 1', short=u'выровнено 1', title=u'Выноски по оси')
"""
import os
import time


def _log_path():
    base = os.environ.get('LOCALAPPDATA', '')
    if base:
        return os.path.join(base, 'Temp', 'xyz_report.log')
    return os.path.join(os.environ.get('TEMP', '.'), 'xyz_report.log')


def report(uidoc, text, short=None, title=None):
    """Показать отчёт: журнал Revit + служебный лог. Без окон."""
    if not text:
        return
    head = u'{}\n'.format(title) if title else u''
    body = head + u'{}\n'.format(text)
    # журнал Revit: (текст, с временем)
    try:
        uidoc.Document.Application.WriteJournalComment(body, True)
    except Exception:
        pass
    # служебный лог: короткая строка + полный текст одной строкой
    try:
        import io
        line = short or text.split(u'\n')[0]
        if title:
            line = u'%s: %s' % (title, line)
        flat = u' / '.join([t for t in text.split(u'\n') if t])
        with io.open(_log_path(), 'a', encoding='utf-8') as f:
            f.write(u'%s | %s | %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), line, flat))
    except Exception:
        pass
