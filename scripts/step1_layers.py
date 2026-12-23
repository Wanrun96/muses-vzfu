# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Chránené územia a zlúčenie plôch VM 1 podľa kategórií využitia.
from common import *
from prep_base import import_protected

import_protected()
vm1d = processing.run("native:dissolve", {"INPUT": gpkg_layer("vm1_raw"), "FIELD": ["kod"], "OUTPUT": "memory:"})["OUTPUT"]
save(vm1d, "vm1")
