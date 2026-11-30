import csv
import re
from decimal import Decimal
from typing import Dict, List, NamedTuple
from .load import InputError


class Bar(NamedTuple):
    row: int
    symbol: str
    ts: int
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    cells: Dict[str, str]


def _line(line: str) -> List[str]:
    try:
        return next(csv.reader([line], strict=True), [])
    except csv.Error:
        raise InputError('not valid CSV')


def parse_bars(text: str, label: str) -> List[Bar]:
    lines = text.split('\n')
    if lines[-1] == '':
        lines.pop()
    lines = [line[:-1] if line.endswith('\r') else line for line in lines]
    if not lines or not lines[0]:
        raise InputError('input is empty')
    header = _line(lines[0])
    if len(header) != len(set(header)):
        raise InputError('duplicate column')
    columns = ('ts', 'open', 'high', 'low', 'close', 'volume')
    for name in columns:
        if name not in header:
            raise InputError('missing column ' + name)
    bars = []  # type: List[Bar]
    for row, line in enumerate(lines[1:], 1):
        fields = _line(line)
        if len(fields) != len(header):
            raise InputError('row has the wrong number of fields')
        cells = dict(zip(header, fields))
        for name in columns + (('symbol',) if 'symbol' in cells else ()):
            pattern = (r'\A[0-9]{1,16}\Z' if name == 'ts' else
                       r'\A[A-Za-z0-9._-]{1,32}\Z' if name == 'symbol' else
                       r'\A-?[0-9]{1,18}(?:\.[0-9]{1,18})?\Z')
            if not re.match(pattern, cells[name]):
                raise InputError('{}row {}: bad {}'.format(label, row, name))
        bars.append(Bar(row, cells.get('symbol', '-'), int(cells['ts']),
                        *(Decimal(cells[name]) for name in columns[1:]), cells))
    if not bars:
        raise InputError(label + 'input has no bar rows')
    return bars
