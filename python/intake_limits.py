"""Inspect common file containers before handing bytes to invoice parsers."""
import io
import zipfile
from itertools import islice
import xlrd
from openpyxl import load_workbook


def bounded_rows(iterator):
    rows = list(islice(iterator, 2501))
    if len(rows) > 2500 or any(len(row) > 128 for row in rows):
        raise ValueError("Worksheet limit is 2,500 rows and 128 columns")
    return rows


def spreadsheets(data, suffix):
    if suffix == ".xls":
        if not data.startswith(bytes.fromhex("d0cf11e0a1b11ae1")):
            raise ValueError("Expected a legacy Excel workbook")
        book = xlrd.open_workbook(file_contents=data, on_demand=True)
        try:
            if book.nsheets > 12:
                raise ValueError("Workbook exceeds 12 sheets")
            for name in book.sheet_names():
                sheet = book.sheet_by_name(name)
                if sheet.nrows > 2500 or sheet.ncols > 128:
                    raise ValueError("Worksheet exceeds the row or column limit")
                # Match pandas' date conversion for Excel date cells.
                def values(row):
                    return [xlrd.xldate_as_datetime(c.value, book.datemode) if c.ctype == xlrd.XL_CELL_DATE else c.value for c in row]
                yield name, [values(sheet.row(i)) for i in range(sheet.nrows)]
                book.unload_sheet(name)
        finally:
            book.release_resources()
        return
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) > 2048 or sum(i.file_size for i in entries) > 32*1024*1024:
            raise ValueError("Workbook exceeds expanded size limit")
    book = load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
    try:
        if len(book.worksheets) > 12:
            raise ValueError("Workbook exceeds 12 sheets")
        for sheet in book.worksheets:
            if (sheet.max_row or 0) > 2500 or (sheet.max_column or 0) > 128:
                raise ValueError("Worksheet exceeds the row or column limit")
            yield sheet.title, bounded_rows(([("" if v is None else v) for v in row]
                                             for row in sheet.values))
    finally:
        book.close()
