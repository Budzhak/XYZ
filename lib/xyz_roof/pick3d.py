# -*- coding: utf-8 -*-
"""Выбор ближайшей детали рамы в координатах Viewport3D."""
from __future__ import unicode_literals

import clr
for lib in ('WindowsBase', 'PresentationCore', 'PresentationFramework'):
    clr.AddReference(lib)

from System.Windows.Media import (HitTestFilterBehavior, HitTestResultBehavior,
                                  PointHitTestParameters, VisualTreeHelper)
from System.Windows.Media.Media3D import ModelVisual3D, RayMeshGeometry3DHitTestResult


def hit_part(scene, point):
    """Индекс в scene.frame.Children для e.GetPosition(scene.v) или None."""
    view = scene.v
    parts = scene.frame.Children
    if (not parts.Count or view.Camera is None or
            not (0 <= point.X < view.ActualWidth and 0 <= point.Y < view.ActualHeight)):
        return None

    hits = []

    def frame_only(visual):
        # Оборудование не заслоняет даже мелкий крепёж под ним.
        if isinstance(visual, ModelVisual3D) and visual.Content != scene.frame:
            return HitTestFilterBehavior.ContinueSkipSelfAndChildren
        return HitTestFilterBehavior.Continue

    def collect(hit):
        if isinstance(hit, RayMeshGeometry3DHitTestResult):
            i = parts.IndexOf(hit.ModelHit)
            if i >= 0:
                hits.append((hit.DistanceToRayOrigin, i))
        return HitTestResultBehavior.Continue

    # WPF учитывает камеру, поворот и смещение группы, локальные матрицы
    # деталей и отверстия в сетках. Одна сетка может быть у разных деталей.
    VisualTreeHelper.HitTest(view, frame_only, collect, PointHitTestParameters(point))
    return min(hits)[1] if hits else None
