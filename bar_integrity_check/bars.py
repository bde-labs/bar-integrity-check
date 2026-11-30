import csv
import io
import re
from decimal import Decimal
from typing import Dict, Iterator, List, NamedTuple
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


def _records(text: str) -> Iterator[List[str]]:
    try:
        yield from csv.reader(io.StringIO(text, newline=''), strict=True)
    except csv.Error:
        raise InputError('not valid CSV')


def parse_bars(text: str, label: str) -> List[Bar]:
    records = _records(text)
    header = next(records, [])
    if not header:
        raise InputError('input is empty')
    if len(header) != len(set(header)):
        raise InputError('duplicate column')
    columns = ('ts', 'open', 'high', 'low', 'close', 'volume')
    for name in columns:
        if name not in header:
            raise InputError('missing column ' + name)
    bars = []  # type: List[Bar]
    for row, fields in enumerate(records, 1):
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
