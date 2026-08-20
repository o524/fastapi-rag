from pathlib import Path
from document_parser.models import ParsedDocument, ParsedPage, TableBlock, TextBlock, BlockType
from document_parser.pdf_parser import parse_pdf


class DocumentParserPipeline:
    def __init__(self, chunk_size: int = 500, chunk_overlap: int = 50, extract_tables: bool = True):
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.extract_tables = extract_tables

    def process(self, pdf_path: str) -> ParsedDocument:
        return parse_pdf(pdf_path, extract_tables=self.extract_tables)

    def to_chunks(self, doc: ParsedDocument) -> list[dict]:
        chunks: list[dict] = []
        for page in doc.pages:
            combined: list[TextBlock | TableBlock] = []
            combined.extend(page.text_blocks)
            combined.extend(page.tables)
            combined.sort(key=lambda b: (b.bbox[1], b.bbox[0]))
            current_chunk_text = ""
            current_chunk_tables: list[TableBlock] = []
            current_page_start = page.page_number
            for block in combined:
                block_text = self._block_to_text(block)
                if isinstance(block, TableBlock):
                    if current_chunk_text.strip():
                        chunks.append(
                            self._build_chunk(
                                current_chunk_text,
                                current_chunk_tables,
                                doc.file_path,
                                current_page_start,
                                page.page_number,
                            )
                        )
                        current_chunk_text = ""
                        current_chunk_tables = []
                    current_chunk_tables.append(block)
                    current_chunk_text += block_text + "\n"
                    if len(current_chunk_text) >= self.chunk_size:
                        chunks.append(
                            self._build_chunk(
                                current_chunk_text,
                                current_chunk_tables,
                                doc.file_path,
                                current_page_start,
                                page.page_number,
                            )
                        )
                        current_chunk_text = ""
                        current_chunk_tables = []
                        current_page_start = page.page_number
                else:
                    if len(current_chunk_text) + len(block_text) > self.chunk_size and current_chunk_text.strip():
                        chunks.append(
                            self._build_chunk(
                                current_chunk_text,
                                current_chunk_tables,
                                doc.file_path,
                                current_page_start,
                                page.page_number,
                            )
                        )
                        overlap_text = current_chunk_text[-self.chunk_overlap:] if self.chunk_overlap > 0 else ""
                        current_chunk_text = overlap_text + block_text + "\n"
                        current_chunk_tables = []
                        current_page_start = page.page_number
                    else:
                        current_chunk_text += block_text + "\n"
            if current_chunk_text.strip():
                chunks.append(
                    self._build_chunk(
                        current_chunk_text,
                        current_chunk_tables,
                        doc.file_path,
                        current_page_start,
                        page.page_number,
                    )
                )
        return chunks

    def to_markdown(self, doc: ParsedDocument) -> str:
        return doc.to_markdown()

    @staticmethod
    def _block_to_text(block: TextBlock | TableBlock) -> str:
        if isinstance(block, TableBlock):
            if block.markdown:
                return block.markdown
            if block.caption:
                return block.caption
            return " ".join(" | ".join(row) for row in block.rows)
        if block.block_type == BlockType.HEADING:
            return f"## {block.text}"
        return block.text

    @staticmethod
    def _build_chunk(
        text: str,
        tables: list[TableBlock],
        source: str,
        start_page: int,
        end_page: int,
    ) -> dict:
        return {
            "content": text.strip(),
            "tables": [t.markdown for t in tables if t.markdown],
            "source": source,
            "page_range": (start_page, end_page),
            "has_table": len(tables) > 0,
        }
