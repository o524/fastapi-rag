import hashlib
from pathlib import Path
from typing import Iterator
import fitz
import pdfplumber
from document_parser.models import ParsedDocument, ParsedPage, TextBlock, TableBlock, BlockType
from document_parser.cleaner import clean_text, is_header_or_footer, is_noise
from document_parser.reading_order import sort_by_reading_order


class DocumentLoader:
    """
    多格式文档加载器。
    当前支持 PDF（含表格解析），可扩展 DOCX/HTML/Markdown。
    避坑：PDF 中表格与正文可能重叠，需用 bbox 去重。
    """

    SUPPORTED_FORMATS = {".pdf", ".txt", ".md"}

    @staticmethod
    def load(file_path: str) -> ParsedDocument:
        ext = Path(file_path).suffix.lower()
        if ext not in DocumentLoader.SUPPORTED_FORMATS:
            raise ValueError(f"不支持的格式: {ext}，仅支持 {DocumentLoader.SUPPORTED_FORMATS}")
        if ext == ".pdf":
            return DocumentLoader._load_pdf(file_path)
        elif ext in (".txt", ".md"):
            return DocumentLoader._load_text(file_path)

    @staticmethod
    def _load_pdf(file_path: str) -> ParsedDocument:
        doc = fitz.open(file_path)
        pages: list[ParsedPage] = []
        for page_num in range(len(doc)):
            page = doc[page_num]
            page_rect = page.rect
            text_blocks = DocumentLoader._extract_text_blocks(file_path, page_num, page_rect)
            tables = DocumentLoader._extract_tables(file_path, page_num, page_rect)
            text_blocks = DocumentLoader._remove_table_overlap(text_blocks, tables)
            text_blocks = sort_by_reading_order(text_blocks, page_rect.width)
            raw_text = "\n".join(b.text for b in text_blocks)
            pages.append(ParsedPage(
                page_number=page_num + 1,
                width=page_rect.width,
                height=page_rect.height,
                text_blocks=text_blocks,
                tables=tables,
                raw_text=raw_text,
            ))
        doc.close()
        return ParsedDocument(
            file_path=file_path,
            total_pages=len(pages),
            pages=pages,
            metadata={"source": file_path, "md5": hashlib.md5(Path(file_path).read_bytes()).hexdigest()},
        )

    @staticmethod
    def _extract_text_blocks(file_path: str, page_num: int, page_rect) -> list[TextBlock]:
        doc = fitz.open(file_path)
        page = doc[page_num]
        blocks: list[TextBlock] = []
        dict_data = page.get_text("dict")
        doc.close()
        for block in dict_data.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                text = ""
                font_size = 0.0
                is_bold = False
                for span in line.get("spans", []):
                    text += span.get("text", "")
                    font_size = max(font_size, span.get("size", 0.0))
                    if "Bold" in span.get("font", "") or "bold" in span.get("font", ""):
                        is_bold = True
                text = clean_text(text)
                if is_noise(text):
                    continue
                if is_header_or_footer(text, line["bbox"][1], page_rect.height) and len(text) < 20:
                    continue
                block_type = BlockType.HEADING if (is_bold and font_size > 12) else BlockType.TEXT
                blocks.append(TextBlock(
                    page_index=page_num,
                    bbox=tuple(line["bbox"]),
                    text=text,
                    block_type=block_type,
                    font_size=font_size,
                    is_bold=is_bold,
                ))
        return blocks

    @staticmethod
    def _extract_tables(file_path: str, page_num: int, page_rect) -> list[TableBlock]:
        from document_parser.table_extractor import extract_tables_with_pdfplumber
        return extract_tables_with_pdfplumber(file_path, page_num, page_rect.width, page_rect.height)

    @staticmethod
    def _remove_table_overlap(text_blocks: list[TextBlock], tables: list[TableBlock]) -> list[TextBlock]:
        if not tables:
            return text_blocks
        result = []
        for block in text_blocks:
            overlapped = False
            for table in tables:
                if DocumentLoader._bbox_overlap(block.bbox, table.bbox):
                    overlapped = True
                    break
            if not overlapped:
                result.append(block)
        return result

    @staticmethod
    def _bbox_overlap(b1, b2, margin=5.0) -> bool:
        return not (b1[2] <= b2[0] + margin or b2[2] <= b1[0] - margin or
                    b1[3] <= b2[1] + margin or b2[3] <= b1[1] - margin)

    @staticmethod
    def _load_text(file_path: str) -> ParsedDocument:
        content = Path(file_path).read_text(encoding="utf-8")
        lines = content.split("\n")
        blocks = []
        for i, line in enumerate(lines):
            line = clean_text(line)
            if not line.strip():
                continue
            blocks.append(TextBlock(
                page_index=0,
                bbox=(0, i * 20, 600, (i + 1) * 20),
                text=line,
                block_type=BlockType.TEXT,
            ))
        page = ParsedPage(page_number=1, width=600, height=len(lines) * 20, text_blocks=blocks, raw_text=content)
        return ParsedDocument(file_path=file_path, total_pages=1, pages=[page], metadata={"source": file_path})