from decimal import Decimal, localcontext
from typing import Dict, List, NamedTuple, Optional, Tuple
from .bars import Bar

INTERVALS = {'1m': 60000, '5m': 300000, '15m': 900000, '1h': 3600000, '6h': 21600000, '1d': 86400000}  # type: Dict[str, int]
RULES = ('ohlc-order', 'off-grid', 'duplicate-ts', 'out-of-order', 'gap', 'negative-volume', 'zero-volume-range', 'resample-mismatch', 'resample-orphan')


class Finding(NamedTuple):
    coarse: bool
    row: int
    symbol: str
    rule: str
    detail: str
    info: bool


class Result(NamedTuple):
    findings: List[Finding]


def analyze(fine: List[Bar], interval_ms: int, dense: bool, coarse: Optional[List[Bar]], coarse_ms: Optional[int]) -> Result:
    findings = []  # type: List[Finding]
    previous = {}  # type: Dict[str, int]

    def add(bar: Bar, rule: str, detail: str, info: bool = False, is_coarse: bool = False) -> None:
        findings.append(Finding(is_coarse, bar.row, bar.symbol, rule, detail, info))

    for b in fine:
        for field in ('open', 'high', 'low', 'close'):
            if getattr(b, field) <= 0:
                add(b, 'ohlc-order', '{} {} is not above 0'.format(field, b.cells[field]))
        if b.low > min(b.open, b.close):
            add(b, 'ohlc-order', 'low {} is above min(open, close) {}'.format(b.cells['low'], format(min(b.open, b.close), 'f')))
        if b.high < max(b.open, b.close):
            add(b, 'ohlc-order', 'high {} is below max(open, close) {}'.format(b.cells['high'], format(max(b.open, b.close), 'f')))
        if b.low > b.high:
            add(b, 'ohlc-order', 'low {} is above high {}'.format(b.cells['low'], b.cells['high']))
        if b.ts % interval_ms:
            add(b, 'off-grid', 'ts {} is not a multiple of {}'.format(b.ts, interval_ms))
        prev = previous.get(b.symbol)
        if prev is None or b.ts > prev:
            if prev is not None and not prev % interval_ms and not b.ts % interval_ms:
                count = (b.ts - prev) // interval_ms - 1
                if count > 0:
                    add(b, 'gap', '{} missing bars from {}'.format(count, prev + interval_ms), not dense)
            previous[b.symbol] = b.ts
        elif b.ts == prev:
            add(b, 'duplicate-ts', 'ts {} repeats an earlier bar'.format(b.ts))
        else:
            add(b, 'out-of-order', 'ts {} is before the earlier ts {}'.format(b.ts, prev))
        if b.volume < 0:
            add(b, 'negative-volume', 'volume {} is below 0'.format(b.cells['volume']))
        if b.volume == 0 and b.high != b.low:
            add(b, 'zero-volume-range', 'volume is 0 but high {} is not low {}'.format(b.cells['high'], b.cells['low']))
    if coarse is not None and coarse_ms is not None:
        groups = {}  # type: Dict[Tuple[str, int], List[Bar]]
        seen = set()  # type: set
        for b in sorted(fine, key=lambda bar: (bar.symbol, bar.ts, bar.row)):
            key = (b.symbol, b.ts)
            if key not in seen:
                seen.add(key)
                groups.setdefault((b.symbol, b.ts // coarse_ms * coarse_ms), []).append(b)
        coarse_seen = set()  # type: set
        for b in coarse:
            key = (b.symbol, b.ts)
            if key in coarse_seen:
                add(b, 'duplicate-ts', 'ts {} repeats an earlier bar'.format(b.ts), is_coarse=True)
            else:
                coarse_seen.add(key)
            if b.ts % coarse_ms:
                add(b, 'off-grid', 'ts {} is not a multiple of {}'.format(b.ts, coarse_ms), is_coarse=True)
                continue
            group = groups.get((b.symbol, b.ts), [])
            if not group:
                add(b, 'resample-orphan', 'no fine bars for this coarse bar', is_coarse=True)
                continue
            # Inputs have at most 36 digits; preserve exact sums regardless of group size.
            with localcontext() as ctx:
                ctx.prec = 40 + len(str(len(group)))
                values = (group[0].open, max(x.high for x in group), min(x.low for x in group), group[-1].close, sum((x.volume for x in group), Decimal(0)))
                for field, value in zip(('open', 'high', 'low', 'close', 'volume'), values):
                    if getattr(b, field) != value:
                        add(b, 'resample-mismatch', '{} is {} but the fine bars give {}'.format(field, b.cells[field], format(value.normalize(), 'f')), is_coarse=True)
    findings.sort(key=lambda f: (f.coarse, f.row, RULES.index(f.rule), f.detail))
    return Result(findings)
