"""Errors raised while constructing or exporting map layouts."""


class LayoutError(RuntimeError):
    """Base error for layout construction."""


class LayoutConfigurationError(LayoutError, ValueError):
    """The layout configuration contains an invalid value."""


class LayoutValidationError(LayoutError):
    """A layout failed a required validation check."""


class LayoutExportError(LayoutError):
    """A requested layout output could not be verified."""
