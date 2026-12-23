# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Morphological Spatial Pattern Analysis (MSPA) of a binary raster, numpy/scipy only.

Ported from miallib ``core/c/mspa.c`` (Pierre Soille and Peter Vogt, European Union / JRC, GPL-3.0-or-later),
https://github.com/ec-jrc/jeolib-miallib. Method: Soille P., Vogt P. (2009), Morphological segmentation of binary
patterns, Pattern Recognition Letters 30, 456–459, https://doi.org/10.1016/j.patrec.2008.10.015.

What follows mspa.c step by step:
  * the edge width: ``size = (S + 0.98) / sqrt(2)``, distances compared with ``size * sqrt(2)`` (``getcore``),
  * the frame that repeats the border values outward (``fm_preproc2``),
  * missing data next to foreground counted as foreground (``fm_preproc``),
  * core, islet (``getpatch``), and edge / perforation with nested holes (``setedges``),
  * output codes of GuidosToolbox (table ``CLASS_NAMES``).

What is simplified: mspa.c finds connectors with an order-independent anchored skeleton (``binOIthin_FIFO``) and
a watershed of the core labels (``wsfah``). Here every connected component of the remaining pixels is classified
as a whole: it is a bridge when it reaches two or more cores, a loop when it reaches one core at two separate
places, otherwise a branch. A spur hanging off a bridge therefore stays "bridge" (GuidosToolbox would call it
"branch"), and transition pixels are the edge pixels within ``ceil(size*sqrt(2)) + 1`` steps of the connector.
Core, islet, edge and perforation are not affected. The ``internal`` option of mspa.c (codes +100) is not ported.
"""

import math

import numpy as np
from scipy import ndimage as ndi

BACKGROUND, BRANCH, EDGE, PERFORATION, ISLET, CORE, BRIDGE, LOOP, MISSING = 0, 1, 3, 5, 9, 17, 33, 65, 129
CLASS_NAMES = {
    0: "background", 1: "branch", 3: "edge", 5: "perforation", 9: "islet", 17: "core",
    33: "bridge", 35: "bridge in edge", 37: "bridge in perforation",
    65: "loop", 67: "loop in edge", 69: "loop in perforation", 129: "missing",
}
EDGE_BIT, PERFORATION_BIT = 2, 4
EDU = math.sqrt(2.0)


def _structure(connectivity):
    if connectivity not in (4, 8):
        raise ValueError("connectivity must be 4 or 8")
    return ndi.generate_binary_structure(2, 2 if connectivity == 8 else 1)


def _external_boundary(mask, distance):
    """Pixels outside ``mask`` not farther than ``distance`` from it (``getexternalboundary``)."""
    if not mask.any():
        return np.zeros_like(mask)
    return ~mask & (ndi.distance_transform_edt(~mask) <= distance)


def _fill_holes(mask, background_connectivity):
    """``uc_fillhole``: holes are background regions not connected to the frame."""
    return ndi.binary_fill_holes(mask, structure=_structure(background_connectivity))


def _core(foreground, distance):
    """``getcore``: foreground pixels farther than ``distance`` from the background."""
    if foreground.all():
        return foreground.copy()
    return ndi.distance_transform_edt(foreground) > distance


def _edges_and_perforation(core, distance, fg_connectivity, bg_connectivity):
    """``setedges``: outer boundary of the core split into edge (outside) and perforation (core holes).

    The core is peeled level by level so that a core island inside a hole of another core has an edge,
    not a perforation.
    """
    remaining = core.copy()
    edges = np.zeros_like(core)
    filled = _fill_holes(remaining, bg_connectivity)
    holes = filled & ~remaining
    while filled.any():
        edges |= _external_boundary(filled, distance)
        filled &= ~_fill_holes(holes, fg_connectivity)
        remaining &= ~filled
        filled = _fill_holes(remaining, bg_connectivity)
        holes = filled & ~remaining
    outer = _external_boundary(core, distance)
    edges &= ~core
    perforation = outer & ~edges
    return edges, perforation


def _classify_connectors(residues, core, ring, distance, structure):
    """Branch / bridge / loop codes and the transition pixels of every residue component."""
    out = np.zeros(residues.shape, np.uint8)
    transition = np.zeros(residues.shape, np.uint8)
    core_labels, _ = ndi.label(core, structure)
    residue_labels, count = ndi.label(residues, structure)
    steps = int(math.ceil(distance)) + 1
    shape = residues.shape
    for index, box in enumerate(ndi.find_objects(residue_labels), 1):
        if box is None:
            continue
        box = tuple(slice(max(s.start - steps - 1, 0), min(s.stop + steps + 1, n)) for s, n in zip(box, shape))
        component = residue_labels[box] == index
        grown = ndi.binary_dilation(component, structure, iterations=steps, mask=component | ring[box])
        touched = ndi.binary_dilation(grown, structure) & core[box]
        cores = np.unique(core_labels[box][touched])
        if len(cores) >= 2:
            code = BRIDGE
        elif len(cores) == 1 and ndi.label(touched, structure)[1] >= 2:
            code = LOOP
        else:
            out[box][component] = BRANCH
            continue
        out[box][component] = code
        transition[box][grown & ring[box]] = code
    return out, transition


def mspa(foreground, edge_width=1, connectivity=8, valid=None):
    """MSPA class codes (``uint8``, GuidosToolbox values, see ``CLASS_NAMES``).

    ``foreground``: 2-D boolean array; ``edge_width``: S in pixels (>= 1); ``connectivity``: 8 or 4 for the
    foreground (the background uses the other one); ``valid``: optional boolean array, False = missing data.
    """
    foreground = np.asarray(foreground, bool)
    if foreground.ndim != 2:
        raise ValueError("foreground must be a 2-D array")
    if edge_width < 1:
        raise ValueError("edge_width must be at least 1 pixel")
    valid = np.ones_like(foreground) if valid is None else np.asarray(valid, bool)
    foreground = foreground & valid
    structure = _structure(connectivity)
    bg_connectivity = 4 if connectivity == 8 else 8

    size = (edge_width + 0.98) / EDU
    distance = size * EDU
    # missing pixels close to both the foreground and the valid area count as foreground (fm_preproc)
    image = foreground | (~valid & _external_boundary(foreground, distance) & _external_boundary(valid, distance))

    # frame repeating the border values outward, removed at the end (fm_preproc2)
    frame = int(size * 1.5 + 0.5) + 1
    image = np.pad(image, frame, mode="edge")

    core = _core(image, distance)
    reached = ndi.binary_propagation(core, structure=structure, mask=image)
    islet = image & ~reached
    opening = (core | _external_boundary(core, distance)) & image
    edges, perforation = _edges_and_perforation(core, distance, connectivity, bg_connectivity)
    edges &= image
    perforation &= image
    residues = image & ~core & ~islet & ~edges & ~perforation
    ring = opening & ~core
    connectors, transition = _classify_connectors(residues, core, ring, distance, structure)

    out = np.zeros(image.shape, np.uint8)
    out[image] = 1
    out[islet] = ISLET
    out[edges] = EDGE
    out[perforation] = PERFORATION
    out[core] = CORE
    out[residues] = connectors[residues]
    moved = transition > 0
    out[moved] = transition[moved] | (out[moved] & (EDGE_BIT | PERFORATION_BIT))

    out = out[frame:-frame, frame:-frame]
    out[~foreground] = BACKGROUND
    out[~valid] = MISSING
    return out


def class_areas(classes, pixel_area=1.0):
    """{class name: area} of an MSPA result; transition codes are counted with their connector."""
    areas = {}
    for code, count in zip(*np.unique(classes, return_counts=True)):
        name = CLASS_NAMES.get(int(code), str(int(code))).split(" in ")[0]
        areas[name] = areas.get(name, 0.0) + count * pixel_area
    return areas
