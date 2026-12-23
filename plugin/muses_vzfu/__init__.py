# SPDX-License-Identifier: GPL-3.0-only
def classFactory(iface):
    from .panel import Plugin
    return Plugin(iface)
