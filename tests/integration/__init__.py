"""QGIS integration tests.

Run with the QGIS Python and a prepared site, e.g.::

    set KP_SITE=modra
    "%QGIS_ROOT%\\bin\\python-qgis.bat" -m unittest discover -s tests/integration -t .

Without PyQGIS or ``KP_SITE`` the tests are skipped, never reported as passed.
"""
