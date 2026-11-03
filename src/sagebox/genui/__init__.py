"""Generated views: the catalog SageBox owns, the checks, and the typed actions a view can trigger."""

from sagebox.genui.actions import ACTIONS, ActionNotFound, InvalidInputs, render_action
from sagebox.genui.catalog import CATALOG_ID, catalog_schema
from sagebox.genui.validate import InvalidView, View, build_view

__all__ = [
    "ACTIONS",
    "CATALOG_ID",
    "ActionNotFound",
    "InvalidInputs",
    "InvalidView",
    "View",
    "build_view",
    "catalog_schema",
    "render_action",
]
