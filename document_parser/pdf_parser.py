import fitz
import pdfplumber
from document_parser.models import ParsedDocument, ParsedPage, TextBlock, TableBlock, BlockType
from document_parser.table_extractor import extract_tables_with_pdfplumber, extract_tables_from_page
from document_parser.reading_order import sort_by_reading_order, interleave_blocks_and_tables
from document_parser.cleaner import clean_text, is_header_or_footer, is_noise


def parse_pdf(pdf_path: str, extract_tables: bool = True) -> ParsedDocument:
    doc = fitz.open(pdf_path)
    pages: list[ParsedPage] = []
    try:
        # Reuse both handles. The old implementation reopened the complete PDF
        # twice per page and made large manuals time out at the extracting stage.
        plumber_context = pdfplumber.open(pdf_path) if extract_tables else None
        try:
            plumber_doc = plumber_context
            for page_num in range(len(doc)):
                page = doc[page_num]
                page_rect = page.rect
                text_blocks = _extract_text_blocks_from_page(page, page_num, page_rect.height)
                tables = extract_tables_from_page(plumber_doc.pages[page_num], page_num, page_rect.width, page_rect.height) if plumber_doc else []
                text_blocks = sort_by_reading_order(_remove_table_overlap_text(text_blocks, tables), page_rect.width)
                pages.append(ParsedPage(
                    page_number=page_num + 1,
                    width=page_rect.width,
                    height=page_rect.height,
                    text_blocks=text_blocks,
                    tables=tables,
                    raw_text="\n".join(block.text for block in text_blocks),
                ))
        finally:
            if plumber_context:
                plumber_context.close()
    finally:
        doc.close()
    return ParsedDocument(
        file_path=pdf_path,
        total_pages=len(pages),
        pages=pages,
        metadata={"source": pdf_path},
    )


def _parse_single_page(
    pdf_path: str, page_num: int, page_width: float, page_height: float
) -> ParsedPage:
    text_blocks = _extract_text_blocks_with_pymupdf(pdf_path, page_num, page_width, page_height)
    tables = extract_tables_with_pdfplumber(pdf_path, page_num, page_width, page_height)
    text_blocks = _remove_table_overlap_text(text_blocks, tables)
    text_blocks = sort_by_reading_order(text_blocks, page_width)
    raw_text = "\n".join(b.text for b in text_blocks)
    return ParsedPage(
        page_number=page_num + 1,
        width=page_width,
        height=page_height,
        text_blocks=text_blocks,
        tables=tables,
        raw_text=raw_text,
    )


def _extract_text_blocks_with_pymupdf(
    pdf_path: str, page_num: int, page_width: float, page_height: float
) -> list[TextBlock]:
    doc = fitz.open(pdf_path)
    page = doc[page_num]
    try:
        return _extract_text_blocks_from_page(page, page_num, page_height)
    finally:
        doc.close()


def _extract_text_blocks_from_page(page, page_num: int, page_height: float) -> list[TextBlock]:
    blocks: list[TextBlock] = []
    dict_data = page.get_text("dict")
    for block in dict_data.get("blocks", []):
        if block.get("type") == 0:
            for line in block.get("lines", []):
                text = ""
                font_size = 0.0
                is_bold = False
                for span in line.get("spans", []):
                    text += span.get("text", "")
                    font_size = max(font_size, span.get("size", 0.0))
                    font_name = span.get("font", "")
                    if "Bold" in font_name or "bold" in font_name:
                        is_bold = True
                text = clean_text(text)
                if is_noise(text):
                    continue
                if is_header_or_footer(text, line["bbox"][1], page_height):
                    if len(text) < 20:
                        continue
                bbox = tuple(line["bbox"])
                block_type = _classify_block(text, font_size, is_bold)
                blocks.append(
                    TextBlock(
                        page_index=page_num,
                        bbox=bbox,
                        text=text,
                        block_type=block_type,
                        font_size=font_size,
                        is_bold=is_bold,
                    )
                )
        elif block.get("type") == 1:
            pass
    return blocks


def _classify_block(text: str, font_size: float, is_bold: bool) -> BlockType:
    if is_bold and font_size > 12:
        return BlockType.HEADING
    if text.strip().startswith(("•", "-", "·", "1.", "2.", "3.", "（", "(")):
        if len(text) < 200:
            return BlockType.LIST_ITEM
    return BlockType.TEXT


def _remove_table_overlap_text(
    text_blocks: list[TextBlock], tables: list[TableBlock]
) -> list[TextBlock]:
    if not tables:
        return text_blocks
    result: list[TextBlock] = []
    for block in text_blocks:
        overlapped = False
        for table in tables:
            if _bbox_overlap(block.bbox, table.bbox):
                overlapped = True
                break
        if not overlapped:
            result.append(block)
    return result


def _bbox_overlap(
    bbox1: tuple[float, float, float, float],
    bbox2: tuple[float, float, float, float],
    margin: float = 5.0,
) -> bool:
    x1_min, y1_min, x1_max, y1_max = bbox1
    x2_min, y2_min, x2_max, y2_max = bbox2
    x1_min -= margin
    y1_min -= margin
    x1_max += margin
    y1_max += margin
    if x1_max <= x2_min or x2_max <= x1_min:
        return False
    if y1_max <= y2_min or y2_max <= y1_min:
        return False
    return True
