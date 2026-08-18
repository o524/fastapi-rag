from document_parser.models import TextBlock, TableBlock, BlockType


def sort_by_reading_order(blocks: list[TextBlock], page_width: float) -> list[TextBlock]:
    if not blocks:
        return blocks
    if not _has_multi_column(blocks, page_width):
        return sorted(blocks, key=lambda b: (b.bbox[1], b.bbox[0]))
    columns = _detect_columns(blocks, page_width)
    if len(columns) <= 1:
        return sorted(blocks, key=lambda b: (b.bbox[1], b.bbox[0]))
    column_groups = _assign_blocks_to_columns(blocks, columns)
    ordered: list[TextBlock] = []
    vertical_groups = _group_by_vertical_position(blocks, columns)
    for group in vertical_groups:
        for col_idx in range(len(columns)):
            col_blocks = [b for b in column_groups.get(col_idx, []) if b in group]
            col_blocks.sort(key=lambda b: b.bbox[1])
            ordered.extend(col_blocks)
    assigned_ids = {id(b) for b in ordered}
    for b in sorted(blocks, key=lambda b: (b.bbox[1], b.bbox[0])):
        if id(b) not in assigned_ids:
            ordered.append(b)
    return ordered


def _has_multi_column(blocks: list[TextBlock], page_width: float) -> bool:
    if len(blocks) < 3:
        return False
    x_centers = [b.bbox[0] + (b.bbox[2] - b.bbox[0]) / 2 for b in blocks]
    if not x_centers:
        return False
    spread = max(x_centers) - min(x_centers)
    return spread > page_width * 0.25


def _detect_columns(blocks: list[TextBlock], page_width: float) -> list[tuple[float, float]]:
    x_centers = sorted([b.bbox[0] + (b.bbox[2] - b.bbox[0]) / 2 for b in blocks])
    if not x_centers:
        return [(0, page_width)]
    clusters = _cluster_values(x_centers, threshold=page_width * 0.1)
    if len(clusters) <= 1:
        return [(0, page_width)]
    columns: list[tuple[float, float]] = []
    for cluster in clusters:
        col_min = cluster[0] - page_width * 0.05
        col_max = cluster[-1] + page_width * 0.05
        columns.append((max(0, col_min), min(page_width, col_max)))
    columns.sort(key=lambda c: c[0])
    merged = _merge_overlapping_columns(columns)
    return merged


def _cluster_values(values: list[float], threshold: float) -> list[list[float]]:
    if not values:
        return []
    clusters: list[list[float]] = [[values[0]]]
    for v in values[1:]:
        if v - clusters[-1][-1] <= threshold:
            clusters[-1].append(v)
        else:
            clusters.append([v])
    return clusters


def _merge_overlapping_columns(columns: list[tuple[float, float]]) -> list[tuple[float, float]]:
    if not columns:
        return []
    merged = [columns[0]]
    for col in columns[1:]:
        last = merged[-1]
        if col[0] < last[1]:
            merged[-1] = (last[0], max(last[1], col[1]))
        else:
            merged.append(col)
    return merged


def _assign_blocks_to_columns(
    blocks: list[TextBlock], columns: list[tuple[float, float]]
) -> dict[int, list[TextBlock]]:
    groups: dict[int, list[TextBlock]] = {i: [] for i in range(len(columns))}
    for block in blocks:
        center_x = block.bbox[0] + (block.bbox[2] - block.bbox[0]) / 2
        best_col = 0
        best_dist = float("inf")
        for i, (col_min, col_max) in enumerate(columns):
            if col_min <= center_x <= col_max:
                best_col = i
                break
            dist = min(abs(center_x - col_min), abs(center_x - col_max))
            if dist < best_dist:
                best_dist = dist
                best_col = i
        groups[best_col].append(block)
    return groups


def _group_by_vertical_position(
    blocks: list[TextBlock], columns: list[tuple[float, float]]
) -> list[list[TextBlock]]:
    if not blocks:
        return []
    sorted_blocks = sorted(blocks, key=lambda b: b.bbox[1])
    groups: list[list[TextBlock]] = []
    current_group = [sorted_blocks[0]]
    line_spacing = _estimate_line_spacing(sorted_blocks)
    for i in range(1, len(sorted_blocks)):
        prev = sorted_blocks[i - 1]
        curr = sorted_blocks[i]
        if curr.bbox[1] - prev.bbox[3] <= line_spacing * 2:
            current_group.append(curr)
        else:
            groups.append(current_group)
            current_group = [curr]
    if current_group:
        groups.append(current_group)
    return groups


def _estimate_line_spacing(blocks: list[TextBlock]) -> float:
    if len(blocks) < 2:
        return 12.0
    spacings: list[float] = []
    sorted_blocks = sorted(blocks, key=lambda b: b.bbox[1])
    for i in range(1, len(sorted_blocks)):
        gap = sorted_blocks[i].bbox[1] - sorted_blocks[i - 1].bbox[3]
        if 0 < gap < 50:
            spacings.append(gap)
    if not spacings:
        return 12.0
    return sum(spacings) / len(spacings)


def interleave_blocks_and_tables(
    text_blocks: list[TextBlock],
    tables: list[TableBlock],
) -> list[TextBlock | TableBlock]:
    combined: list[TextBlock | TableBlock] = []
    combined.extend(text_blocks)
    combined.extend(tables)
    combined.sort(key=lambda b: (b.bbox[1], b.bbox[0]))
    return combined