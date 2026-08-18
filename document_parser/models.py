from dataclasses import dataclass, field
from enum import Enum


class BlockType(str, Enum):
    TEXT = "text"
    TABLE = "table"
    IMAGE = "image"
    HEADING = "heading"
    LIST_ITEM = "list_item"
    FOOTER = "footer"
    HEADER = "header"


@dataclass
class TableBlock:
    page_index: int
    bbox: tuple[float, float, float, float]
    rows: list[list[str]]
    caption: str = ""
    markdown: str = ""
    is_continued: bool = False


@dataclass
class TextBlock:
    page_index: int
    bbox: tuple[float, float, float, float]
    text: str
    block_type: BlockType = BlockType.TEXT
    font_size: float = 0.0
    is_bold: bool = False


@dataclass
class ParsedPage:
    page_number: int
    width: float
    height: float
    text_blocks: list[TextBlock] = field(default_factory=list)
    tables: list[TableBlock] = field(default_factory=list)
    raw_text: str = ""


@dataclass
class ParsedDocument:
    file_path: str
    total_pages: int
    pages: list[ParsedPage] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)

    def get_ordered_blocks(self) -> list[TextBlock | TableBlock]:
        blocks: list[TextBlock | TableBlock] = []
        for page in self.pages:
            combined: list[TextBlock | TableBlock] = []
            combined.extend(page.text_blocks)
            combined.extend(page.tables)
            combined.sort(key=lambda b: (b.bbox[1], b.bbox[0]))
            blocks.extend(combined)
        return blocks

    def to_markdown(self) -> str:
        lines: list[str] = []
        for page in self.pages:
            lines.append(f"\n## 第 {page.page_number} 页\n")
            combined: list[TextBlock | TableBlock] = []
            combined.extend(page.text_blocks)
            combined.extend(page.tables)
            combined.sort(key=lambda b: (b.bbox[1], b.bbox[0]))
            for block in combined:
                if isinstance(block, TableBlock):
                    if block.markdown:
                        lines.append(block.markdown)
                    else:
                        lines.append(_rows_to_markdown(block.rows))
                    if block.caption:
                        lines.append(f"*{block.caption}*")
                else:
                    if block.block_type == BlockType.HEADING:
                        lines.append(f"## {block.text}")
                    else:
                        lines.append(block.text)
                lines.append("")
        return "\n".join(lines)


def _rows_to_markdown(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    max_cols = max(len(r) for r in rows)
    normalized = [r + [""] * (max_cols - len(r)) for r in rows]
    lines: list[str] = []
    header = "| " + " | ".join(normalized[0]) + " |"
    separator = "|" + "|".join([" --- " for _ in range(max_cols)]) + "|"
    lines.append(header)
    lines.append(separator)
    for row in normalized[1:]:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)