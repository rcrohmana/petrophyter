"""One look for every table of the application.

``style_table(table)`` is called where a table is made. The colours, grid and header come
from the theme (``QTableView`` in themes/template.py); what the theme cannot set is set here:

* one row height (``METRICS["table_row_height"]``);
* no column of row numbers, except for a preview of data rows (``row_numbers=True``), where
  the number says which sample a row is, and except for row names (``row_names=True``), which
  stay in view while a wide table scrolls sideways;
* no alternating row colours.

Whether a table can be edited and how it selects are its own business.
"""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QTableView

from themes.tokens import METRICS


NAME_MAX_WIDTH = 150        # a longer row name is shortened


def style_table(table: QTableView, row_numbers: bool = False,
                row_names: bool = False) -> QTableView:
    rows = table.verticalHeader()
    rows.setVisible(bool(row_numbers or row_names))
    if row_names:
        rows.setMaximumWidth(NAME_MAX_WIDTH)
        rows.setTextElideMode(Qt.TextElideMode.ElideRight)
        rows.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    rows.setDefaultSectionSize(METRICS["table_row_height"])
    rows.setMinimumSectionSize(METRICS["table_row_height"])
    table.setAlternatingRowColors(False)
    return table
