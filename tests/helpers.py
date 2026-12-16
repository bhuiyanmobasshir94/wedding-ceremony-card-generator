import io

from openpyxl import Workbook


def make_xlsx(sheets):
    """{"Sheet title": [[row values], ...]} -> .xlsx file bytes."""
    workbook = Workbook()
    workbook.remove(workbook.active)
    for title, rows in sheets.items():
        sheet = workbook.create_sheet(title)
        for row in rows:
            sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
