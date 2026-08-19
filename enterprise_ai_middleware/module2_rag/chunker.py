import re
from typing import Iterator
from document_parser.models import ParsedDocument, BlockType, TextBlock, TableBlock
from enterprise_ai_middleware import global_config


class MetadataAwareChunker:
    """
    Metadata 感知分块器。
    策略：表格独立成块 → 标题作为元数据 → 递归语义分块。
    避坑：表格不应被截断；标题需向下传递到后续文本块。
    """

    def __init__(self, chunk_size: int | None = None, chunk_overlap: int | None = None):
        self.chunk_size = chunk_size or global_config.rag.chunk_size
        self.chunk_overlap = chunk_overlap or global_config.rag.chunk_overlap

    def chunk(self, doc: ParsedDocument) -> list[dict]:
        chunks: list[dict] = []
        for page in doc.pages:
            combined: list[TextBlock | TableBlock] = []
            combined.extend(page.text_blocks)
            combined.extend(page.tables)
            combined.sort(key=lambda b: (b.bbox[1], b.bbox[0]))
            current_heading = ""
            current_chunks = self._semantic_split(combined, page.page_number, current_heading)
            for chunk in current_chunks:
                chunk["source"] = doc.file_path
                chunk["doc_md5"] = doc.meta_tags.get("md5", "")
            chunks.extend(current_chunks)
        return chunks

    def _semantic_split(
        self, blocks: list[TextBlock | TableBlock], page_number: int, heading: str
    ) -> list[dict]:
        chunks: list[dict] = []
        current_text = ""
        current_heading = heading
        current_tables: list[str] = []

        for block in blocks:
            if isinstance(block, TableBlock):
                if current_text.strip():
                    chunks.append({
                        "content": current_text.strip(),
                        "page_number": page_number,
                        "heading": current_heading,
                        "has_table": bool(current_tables),
                        "tables": current_tables,
                    })
                    current_text = ""
                    current_tables = []
                table_text = block.markdown or " ".join(" | ".join(row) for row in block.rows)
                chunks.append({
                    "content": table_text,
                    "page_number": page_number,
                    "heading": current_heading,
                    "has_table": True,
                    "tables": [table_text],
                })
                continue

            if block.block_type == BlockType.HEADING:
                if current_text.strip():
                    chunks.append({
                        "content": current_text.strip(),
                        "page_number": page_number,
                        "heading": current_heading,
                        "has_table": bool(current_tables),
                        "tables": current_tables,
                    })
                current_text = ""
                current_tables = []
                current_heading = block.text
                chunks.append({
                    "content": block.text,
                    "page_number": page_number,
                    "heading": current_heading,
                    "has_table": False,
                    "tables": [],
                })
                continue

            if len(current_text) + len(block.text) > self.chunk_size and current_text.strip():
                chunks.append({
                    "content": current_text.strip(),
                    "page_number": page_number,
                    "heading": current_heading,
                    "has_table": bool(current_tables),
                    "tables": current_tables,
                })
                overlap = current_text[-self.chunk_overlap:] if self.chunk_overlap > 0 else ""
                current_text = overlap + block.text + "\n"
                current_tables = []
            else:
                current_text += block.text + "\n"

        if current_text.strip():
            chunks.append({
                "content": current_text.strip(),
                "page_number": page_number,
                "heading": current_heading,
                "has_table": bool(current_tables),
                "tables": current_tables,
            })
        return chunks