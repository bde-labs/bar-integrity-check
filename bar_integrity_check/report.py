from typing import Tuple
from .check import Result


def render(result: Result, fine_count: int, coarse_count: int) -> Tuple[str, int]:
    lines = []
    for f in result.findings:
        lines.append('{}{}row {}: {}: {}: {}\n'.format('info: ' if f.info else '', 'coarse ' if f.coarse else '', f.row, f.symbol, f.rule, f.detail))
    info = sum(1 for f in result.findings if f.info)
    count = len(result.findings) - info
    lines.append('summary: {} findings, {} info in {} rows, {} coarse rows\n'.format(count, info, fine_count, coarse_count))
    return ''.join(lines), int(count > 0)
