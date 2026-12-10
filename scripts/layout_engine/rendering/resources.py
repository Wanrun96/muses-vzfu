# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""QGIS project layer bookkeeping for sheet rendering.

Duck-typed against ``QgsProject``/``QgsMapLayer`` (no PyQGIS import), so the
ownership rules are unit-testable with fakes.
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Any, FrozenSet, Iterable, Iterator

_LOGGER = logging.getLogger(__name__)


class ProjectResources:
    """Registers sheet layers in a project and removes only the sheet's own layers.

    Layers registered by other code (shared resources) are never removed:
    ownership is decided from the layers the sheet itself declares.
    """

    def __init__(self, project: Any) -> None:
        self._project = project

    def register(self, layer: Any) -> None:
        """Make a layer known to the project without adding it to the layer tree."""
        self._project.addMapLayer(layer, False)

    @staticmethod
    def owned_ids(layers: Iterable[Any]) -> FrozenSet[str]:
        return frozenset(
            layer.id() for layer in layers if layer is not None and layer.isValid()
        )

    def release(self, layer_ids: Iterable[str]) -> None:
        for layer_id in layer_ids:
            if self._project.mapLayer(layer_id):
                self._project.removeMapLayer(layer_id)

    @contextmanager
    def manage(self, owned_layers: Iterable[Any], label: str = "") -> Iterator[None]:
        """Release the owned layers when the block ends, also after any failure."""
        layer_ids = self.owned_ids(owned_layers)
        try:
            yield
        except Exception as error:
            _LOGGER.error(
                "rendering of sheet %s failed: %s: %s",
                label,
                type(error).__name__,
                error,
                extra={"sheet": label, "error_type": type(error).__name__},
            )
            raise
        finally:
            self.release(layer_ids)
