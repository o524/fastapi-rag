"""
PDF 导出器 — 基于 reportlab

避坑指南：
1. reportlab 不支持自动换行，需手动计算行宽
2. 中文字体必须注册，否则全是黑块
3. 页眉页脚需通过 onPage 回调实现
"""
import io
import logging
from xml.sax.saxutils import escape
from datetime import datetime
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib.colors import HexColor
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, HRFlowable, PageBreak
from reportlab.platypus.tableofcontents import TableOfContents
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

logger = logging.getLogger(__name__)

# 注册中文字体（需提前下载或使用系统字体）
try:
    pdfmetrics.registerFont(TTFont('SimSun', 'C:/Windows/Fonts/simsun.ttc'))
    CN_FONT = 'SimSun'
except Exception:
    CN_FONT = 'Helvetica'
    logger.warning("中文字体未找到，PDF 中文可能显示异常")

def export_conversation_to_pdf(history: list[dict], session_id: str) -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=2 * cm,
        leftMargin=2 * cm,
        topMargin=2 * cm,
        bottomMargin=2 * cm,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        'CustomTitle', parent=styles['Title'],
        fontName=CN_FONT, fontSize=18, spaceAfter=20,
    )
    heading_style = ParagraphStyle(
        'CustomHeading', parent=styles['Heading2'],
        fontName=CN_FONT, fontSize=14, spaceBefore=12, spaceAfter=6,
    )
    body_style = ParagraphStyle(
        'CustomBody', parent=styles['Normal'],
        fontName=CN_FONT, fontSize=10, leading=16,
    )

    story = []
    story.append(Paragraph('RAG 智能问答记录', title_style))
    story.append(Paragraph(f'会话 ID: {session_id}', body_style))
    story.append(Paragraph(
        f'导出时间: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}', body_style
    ))
    story.append(Spacer(1, 12))
    story.append(HRFlowable(width="100%", color=HexColor('#cccccc')))

    for i, turn in enumerate(history):
        role_label = '用户' if turn['role'] == 'user' else '助手'
        story.append(Paragraph(f'{role_label}', heading_style))
        # 简单处理换行
        content = escape(turn['content']).replace('\n', '<br/>')
        story.append(Paragraph(content, body_style))
        story.append(Spacer(1, 8))

    doc.build(story)
    buffer.seek(0)
    return buffer.getvalue()
