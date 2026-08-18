import re


def clean_text(text: str) -> str:
    if not text:
        return ""
    text = _normalize_whitespace(text)
    text = _remove_page_numbers(text)
    text = _fix_broken_sentences(text)
    text = _strip_control_chars(text)
    return text.strip()


def _normalize_whitespace(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r" +\n", "\n", text)
    text = re.sub(r"\n +", "\n", text)
    return text


def _remove_page_numbers(text: str) -> str:
    text = re.sub(r"^\s*\d{1,4}\s*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*[-—–]+\s*\d{1,4}\s*[-—–]+\s*$", "", text, flags=re.MULTILINE)
    return text


def _fix_broken_sentences(text: str) -> str:
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    text = re.sub(r"(\w)\n(\w)", r"\1\2", text)
    return text


def _strip_control_chars(text: str) -> str:
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", "", text)


def is_header_or_footer(
    text: str, y_position: float, page_height: float, threshold_ratio: float = 0.1
) -> bool:
    if y_position < page_height * threshold_ratio:
        return True
    if y_position > page_height * (1 - threshold_ratio):
        return True
    return False


def is_noise(text: str) -> bool:
    if not text or not text.strip():
        return True
    if len(text.strip()) <= 2 and not text.strip().isalpha():
        return True
    noise_ratio = sum(1 for c in text if not c.isalnum() and c not in " .,;:!?()（）、。，；：！？") / max(len(text), 1)
    if noise_ratio > 0.8:
        return True
    return False


def normalize_table_cell(cell: str) -> str:
    if not cell:
        return ""
    cell = cell.replace("\n", " ").replace("\r", " ")
    cell = " ".join(cell.split())
    return cell.strip()