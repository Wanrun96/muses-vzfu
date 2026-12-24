# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Legend: manual layer tree, styling, size measurement and final placement."""

from __future__ import annotations

from typing import Any, Dict, Optional, Sequence, Tuple

from qgis.core import (
    Qgis,
    QgsLayerTree,
    QgsLayerTreeLayer,
    QgsLayoutItemLegend,
    QgsLayoutItemPicture,
    QgsLayoutPoint,
    QgsLegendRenderer,
    QgsLegendStyle,
    QgsMapLayerLegendUtils,
    QgsRasterLayer,
)
from qgis.PyQt.QtCore import Qt

from ..exceptions import LayoutValidationError
from ..models import LayoutCandidate, Rect, TypographyConfig
from ..rendering.factory import place
from ..rendering.session import RenderSession
from ..styling.typography import text_format
from ..text import is_raster_band_label, wrap_legend_label
from ..validation.readability import NOTES_GAP_MM, check_legend_fit, notes_top

_BOLD_STYLES = (QgsLegendStyle.Title, QgsLegendStyle.Subgroup)
MIN_PICTURE_WIDTH_MM = 80.0
MAX_PICTURE_WIDTH_MM = 106.0


class LegendComponent:
    name = "legend"

    def __init__(self, typography: TypographyConfig) -> None:
        self._typography = typography

    def create(
        self, layout: Any, map_item: Any, layers: Sequence[Any], label_size: float
    ) -> Tuple[Any, Any]:
        """Legend with a fixed (manual) layer tree, styled and added to the layout.

        Returns ``(legend, layer_tree_root)``. The legend model does not own
        the root: the caller must keep it referenced while the layout lives,
        otherwise Python frees it and QGIS crashes on the dangling tree.
        """
        legend = QgsLayoutItemLegend(layout)
        legend.setTitle(self._typography.legend_title)
        legend.setLinkedMap(map_item)
        if hasattr(Qgis, "LegendSyncMode"):
            legend.setSyncMode(Qgis.LegendSyncMode.Manual)
        else:
            legend.setAutoUpdateModel(False)
        root = self._populate(legend, layers)
        legend.setWrapString(self._typography.legend_wrap_string)
        legend.setEqualColumnWidth(False)
        legend.setResizeToContents(True)
        legend.setMaximumSymbolSize(self._typography.legend_max_symbol_size)
        self._style(legend, label_size)
        layout.addLayoutItem(legend)
        return legend, root

    def _populate(self, legend: Any, layers: Sequence[Any]) -> Any:
        root = QgsLayerTree()
        for layer in layers:
            root.addLayer(layer)
        legend.model().setRootGroup(root)
        for layer in layers:
            node = root.findLayer(layer.id())
            if node is None:
                continue
            wrapped = wrap_legend_label(layer.name())
            if layer.name() != wrapped:
                # A layer-named node renames the layer itself; the next render attempt
                # then wrapped the wrapped name again (errors/E10). Keep the layer name.
                node.setUseLayerName(False)
                node.setName(wrapped)
            if isinstance(layer, QgsRasterLayer):
                self._filter_raster_nodes(legend, node)
                continue
            entries = legend.model().layerLegendNodes(node)
            if len(entries) > 20:
                # Large geological legends can fill a whole column on their own.
                # Use the same split policy for measurement and actual rendering.
                node.setLegendSplitBehavior(
                    QgsLayerTreeLayer.AllowSplittingLegendNodesOverMultipleColumns
                )
            elif len(entries) == 1 and layer.name() != wrapped:
                # A single-symbol legend displays the embedded symbol label
                # even if the layer tree title has already been wrapped.
                if entries[0].data(Qt.ItemDataRole.DisplayRole) == layer.name():
                    QgsMapLayerLegendUtils.setLegendNodeUserLabel(node, 0, wrapped)
                    legend.model().refreshLayerLegend(node)
        return root

    @staticmethod
    def _filter_raster_nodes(legend: Any, node: Any) -> None:
        """Hide generic band/RGB entries and wrap the remaining class labels."""
        nodes = legend.model().layerLegendNodes(node)
        labels = [str(item.data(Qt.ItemDataRole.DisplayRole) or "") for item in nodes]
        keep = [i for i, text in enumerate(labels) if not is_raster_band_label(text)]
        QgsMapLayerLegendUtils.setLegendNodeOrder(node, keep)
        for index in keep:
            wrapped = wrap_legend_label(labels[index])
            if labels[index] != wrapped:
                QgsMapLayerLegendUtils.setLegendNodeUserLabel(node, index, wrapped)
        legend.model().refreshLayerLegend(node)

    def set_label_size(self, legend: Any, label_size: float) -> None:
        """Restyle the legend for a label size (measuring or a candidate's font)."""
        self._style(legend, label_size)

    def _style(self, legend: Any, label_size: float) -> None:
        typography = self._typography
        sizes = {
            QgsLegendStyle.Title: typography.legend_title_size,
            QgsLegendStyle.Group: typography.legend_group_size,
            QgsLegendStyle.Subgroup: typography.legend_subgroup_size,
            QgsLegendStyle.SymbolLabel: label_size,
        }
        for style, size in sizes.items():
            legend.rstyle(style).setTextFormat(
                text_format(typography.font_family, size, style in _BOLD_STYLES)
            )
        legend.setSymbolWidth(typography.legend_symbol_width)
        legend.setSymbolHeight(typography.legend_symbol_height)

    @staticmethod
    def minimum_size(legend: Any, render_context: Any) -> Any:
        renderer = QgsLegendRenderer(legend.model(), legend.legendSettings())
        return renderer.minimumSize(render_context)

    def measure(
        self,
        legend: Any,
        render_context: Any,
        max_columns: int,
        notes_height: float,
        notes_gap: float,
        picture: Optional[Tuple[str, float]] = None,
    ) -> Dict[int, Tuple[float, float]]:
        """Minimum (width, height) per column count, including the notes below."""
        sizes = {}
        for columns in range(1, max_columns + 1):
            legend.setColumnCount(columns)
            size = self.minimum_size(legend, render_context)
            width, height = size.width(), size.height()
            if picture is not None:
                width = max(width, MIN_PICTURE_WIDTH_MM)
                height += NOTES_GAP_MM + MIN_PICTURE_WIDTH_MM / picture[1]
            sizes[columns] = (width, height + notes_height + notes_gap)
        return sizes

    def build(
        self,
        session: RenderSession,
        candidate: LayoutCandidate,
        notes_height: float,
        picture: Optional[Tuple[str, float]] = None,
    ) -> float:
        """Place the legend; return the top of the notes block under it."""
        legend, legend_rect = session.legend, candidate.legend_rect
        # The legend is created before the candidate is known (it must be
        # measured), so the opaque panel boxes are added after it. Raise it
        # above them or it is drawn hidden under the white panel background.
        session.layout.moveItemToTop(legend)
        if candidate.legend_font_size is not None:
            self._style(legend, candidate.legend_font_size)
        legend.setColumnCount(candidate.legend_columns)
        legend.attemptMove(QgsLayoutPoint(legend_rect.x, legend_rect.y))
        legend.adjustBoxSize()
        actual = legend.sizeWithUnits()
        # sizeWithUnits() can still be 0 x 0 here (seen on QGIS 4.2.3), which made the
        # width check compare 0 mm (E10). Use the renderer's minimum size.
        minimum = self.minimum_size(legend, session.render_context)
        width = max(actual.width(), minimum.width())
        height = max(actual.height(), minimum.height())
        check = check_legend_fit(width, height, notes_height, legend_rect)
        session.built.record_checks([check])
        if check.failed:
            raise LayoutValidationError(check.details[0])
        session.built.place(
            self.name,
            Rect(legend_rect.x, legend_rect.y, width, height),
            "panel",
        )
        session.built.record(self.name)
        top = notes_top(legend_rect, height)
        if picture is None:
            return top
        path, ratio = picture
        gap = NOTES_GAP_MM if notes_height else 0
        space = legend_rect.bottom - top - notes_height - gap
        width = min(legend_rect.width, space * ratio, MAX_PICTURE_WIDTH_MM)
        if width < MIN_PICTURE_WIDTH_MM - 0.5:
            raise LayoutValidationError("Insufficient legend space for the picture")
        box = Rect(
            legend_rect.x + (legend_rect.width - width) / 2,
            top + (space - width / ratio) / 2,
            width,
            width / ratio,
        )
        item = QgsLayoutItemPicture(session.layout)
        item.setPicturePath(path)
        place(item, box)
        session.factory.add(item)
        session.built.place("legend_picture", box, "panel")
        session.built.record("legend_picture")
        return box.bottom + gap
