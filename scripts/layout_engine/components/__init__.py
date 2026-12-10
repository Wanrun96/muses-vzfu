# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Cartographic sheet components.

Each component builds its QGIS items from explicit inputs and a placement
computed by the planning layer; none of them chooses unrelated coordinates.
Build order matters: it defines the items' stacking order on the page.
"""
