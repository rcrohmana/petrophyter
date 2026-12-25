"""One look for every table of the application.

``style_table(table)`` is called where a table is made. The colours, grid and header come
from the theme (``QTableView`` in themes/template.py); what the theme cannot set is set here:

* one row height (``METRICS["table_row_height"]``);
* no column of row numbers, except for a preview of data rows (``row_numbers=True``), where
  the number says which sample a row is;
* no alternating row colours.

Whether a table can be edited and how it selects are its own business.
"""

from PyQt6.QtWidgets import QTableView

from themes.tokens import METRICS


def style_table(table: QTableView, row_numbers: bool = False) -> QTableView:
    rows = table.verticalHeader()
    rows.setVisible(bool(row_numbers))
    rows.setDefaultSectionSize(METRICS["table_row_height"])
    rows.setMinimumSectionSize(METRICS["table_row_height"])
    table.setAlternatingRowColors(False)
    return table
