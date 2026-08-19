"""
Word 文档导出器 — 基于 python-docx

避坑指南：
1. 中文字体必须显式设置，否则 Word 打开后乱码
2. 表格需要设置样式（边框、对齐），否则导出效果差
3. 大文档导出应使用异步任务 + 进度回调
"""
import io
import logging
from datetime import datetime
from docx import Document
from docx.shared import Pt, Inches, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT

logger = logging.getLogger(__name__)

def export_conversation_to_docx(history: list[dict], session_id: str) -> bytes:
    doc = Document()

    # 设置默认字体
    style = doc.styles['Normal']
    font = style.font
    font.name = '微软雅黑'
    font.size = Pt(11)

    # 标题
    title = doc.add_heading('RAG 智能问答记录', level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # 元信息
    doc.add_paragraph(f'会话 ID: {session_id}')
    doc.add_paragraph(f'导出时间: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}')
    doc.add_paragraph(f'对话轮次: {len(history) // 2}')
    doc.add_paragraph('─' * 50)

    for i, turn in enumerate(history):
        role_label = '👤 用户' if turn['role'] == 'user' else '🤖 助手'
        heading = doc.add_heading(role_label, level=2)
        for run in heading.runs:
            run.font.size = Pt(13)

        p = doc.add_paragraph(turn['content'])
        p.paragraph_format.space_after = Pt(12)

        if turn['role'] == 'assistant' and i < len(history) - 1:
            doc.add_paragraph('─' * 50)

    # 输出到 BytesIO
    buffer = io.BytesIO()
    doc.save(buffer)
    buffer.seek(0)
    return buffer.getvalue()