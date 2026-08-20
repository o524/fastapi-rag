import pdfplumber
from document_parser.models import TableBlock


def extract_tables_with_pdfplumber(
    pdf_path: str, page_number: int, page_width: float, page_height: float
) -> list[TableBlock]:
    tables: list[TableBlock] = []
    with pdfplumber.open(pdf_path) as pdf:
        if page_number >= len(pdf.pages):
            return tables
        page = pdf.pages[page_number]
        return extract_tables_from_page(page, page_number, page_width, page_height)


def extract_tables_from_page(page, page_number: int, page_width: float, page_height: float) -> list[TableBlock]:
    """Extract from an already-open pdfplumber page (critical for large PDFs)."""
    tables: list[TableBlock] = []
    for raw_table in page.find_tables():
        rows = [[_clean_cell(cell) for cell in row] for row in raw_table.extract()]
        if not rows or _is_empty_table(rows):
            continue
        tables.append(TableBlock(
            page_index=page_number,
            bbox=_table_bbox(raw_table.bbox, page_width, page_height),
            rows=rows,
            markdown=_enhanced_markdown(rows),
        ))
    return tables


def _clean_cell(cell) -> str:
    if cell is None:
        return ""
    text = str(cell).strip()
    text = " ".join(text.split())
    return text


def _table_bbox(bbox, page_width, page_height) -> tuple[float, float, float, float]:
    if bbox is None:
        return (0.0, 0.0, page_width, page_height)
    return (bbox[0], bbox[1], bbox[2], bbox[3])


def _is_empty_table(rows: list[list[str]]) -> bool:
    for row in rows:
        if any(cell.strip() for cell in row):
            return False
    return True


def _enhanced_markdown(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    if _has_merged_cells(rows):
        rows = _normalize_merged_cells(rows)
    max_cols = max(len(r) for r in rows) if rows else 0
    if max_cols == 0:
        return ""
    normalized = [r + [""] * (max_cols - len(r)) for r in rows]
    lines: list[str] = []
    header = "| " + " | ".join(normalized[0]) + " |"
    separator = "|" + "|".join([" --- " for _ in range(max_cols)]) + "|"
    lines.append(header)
    lines.append(separator)
    for row in normalized[1:]:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def _has_merged_cells(rows: list[list[str]]) -> bool:
    if not rows:
        return False
    first_len = max(len(r) for r in rows)
    for row in rows:
        if len(row) != first_len:
            return True
    return False


def _normalize_merged_cells(rows: list[list[str]]) -> list[list[str]]:
    max_cols = max(len(r) for r in rows) if rows else 0
    result: list[list[str]] = []
    for row in rows:
        if len(row) < max_cols:
            padded = list(row) + [""] * (max_cols - len(row))
            result.append(padded)
        else:
            result.append(list(row))
    return result
