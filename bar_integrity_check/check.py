from bisect import bisect_left
from decimal import Decimal, localcontext
from typing import Dict, List, NamedTuple, Optional, Tuple
from .bars import Bar

INTERVALS = {'1m': 60000, '5m': 300000, '15m': 900000, '1h': 3600000, '6h': 21600000, '1d': 86400000}  # type: Dict[str, int]
RULES = ('ohlc-order', 'off-grid', 'duplicate-ts', 'out-of-order', 'gap', 'negative-volume', 'zero-volume-range', 'resample-mismatch', 'resample-orphan', 'resample-incomplete', 'resample-missing')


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
    def add(bar: Bar, rule: str, detail: str, info: bool = False, is_coarse: bool = False) -> None:
        findings.append(Finding(is_coarse, bar.row, bar.symbol, rule, detail, info))

    def check_bars(sequence: List[Bar], step: int, is_coarse: bool) -> None:
        previous = {}  # type: Dict[str, int]
        seen = {}  # type: Dict[str, set]
        pending_gaps = []  # type: List[Tuple[Bar, int, int]]

        def add_base(bar: Bar, rule: str, detail: str, info: bool = False) -> None:
            add(bar, rule, detail, info, is_coarse)

        for b in sequence:
            for field in ('open', 'high', 'low', 'close'):
                if getattr(b, field) <= 0:
                    add_base(b, 'ohlc-order', '{} {} is not above 0'.format(field, b.cells[field]))
            if b.low > min(b.open, b.close):
                add_base(b, 'ohlc-order', 'low {} is above min(open, close) {}'.format(b.cells['low'], format(min(b.open, b.close), 'f')))
            if b.high < max(b.open, b.close):
                add_base(b, 'ohlc-order', 'high {} is below max(open, close) {}'.format(b.cells['high'], format(max(b.open, b.close), 'f')))
            if b.low > b.high:
                add_base(b, 'ohlc-order', 'low {} is above high {}'.format(b.cells['low'], b.cells['high']))
            if b.ts % step:
                add_base(b, 'off-grid', 'ts {} is not a multiple of {}'.format(b.ts, step))
            prev = previous.get(b.symbol)
            seen_times = seen.setdefault(b.symbol, set())
            if b.ts in seen_times:
                add_base(b, 'duplicate-ts', 'ts {} repeats an earlier bar'.format(b.ts))
            elif prev is None or b.ts > prev:
                if prev is not None and not prev % step and not b.ts % step and b.ts - prev > step:
                    pending_gaps.append((b, prev + step, b.ts))
                previous[b.symbol] = b.ts
            else:
                add_base(b, 'out-of-order', 'ts {} is before the earlier ts {}'.format(b.ts, prev))
            seen_times.add(b.ts)
            if b.volume < 0:
                add_base(b, 'negative-volume', 'volume {} is below 0'.format(b.cells['volume']))
            if b.volume == 0 and b.high != b.low:
                add_base(b, 'zero-volume-range', 'volume is 0 but high {} is not low {}'.format(b.cells['high'], b.cells['low']))
        # A later out-of-order row can fill a gap observed earlier. Report only
        # grid points absent from the complete input, retaining high-water bounds.
        ordered = {symbol: sorted(times) for symbol, times in seen.items()}
        for bar, start, end in pending_gaps:
            times = ordered[bar.symbol]
            index = bisect_left(times, start)
            while index < len(times) and times[index] < end:
                timestamp = times[index]
                if timestamp % step == 0:
                    count = (timestamp - start) // step
                    if count > 0:
                        add_base(bar, 'gap', '{} missing bars from {}'.format(count, start), not dense)
                    start = timestamp + step
                index += 1
            count = (end - start) // step
            if count > 0:
                add_base(bar, 'gap', '{} missing bars from {}'.format(count, start), not dense)
    check_bars(fine, interval_ms, False)
    if coarse is not None and coarse_ms is not None:
        check_bars(coarse, coarse_ms, True)
    if coarse is not None and coarse_ms is not None:
        groups = {}  # type: Dict[Tuple[str, int], List[Bar]]
        seen = set()  # type: set
        for b in sorted(fine, key=lambda bar: (bar.symbol, bar.ts, bar.row)):
            key = (b.symbol, b.ts)
            if key not in seen:
                seen.add(key)
                groups.setdefault((b.symbol, b.ts // coarse_ms * coarse_ms), []).append(b)
        coarse_keys = {(b.symbol, b.ts) for b in coarse if b.ts % coarse_ms == 0}
        for key, group in groups.items():
            if key not in coarse_keys:
                # An off-grid fine row alone does not establish a grid bucket.
                aligned = next((b for b in group if b.ts % interval_ms == 0), None)
                if aligned is not None:
                    add(aligned, 'resample-missing', 'no coarse bar for bucket starting {}'.format(key[1]))
        for b in coarse:
            if b.ts % coarse_ms:
                continue
            group = groups.get((b.symbol, b.ts), [])
            if not group:
                add(b, 'resample-orphan', 'no fine bars for this coarse bar', is_coarse=True)
                continue
            # Unique aligned timestamps are required; duplicates and off-grid
            # rows cannot stand in for missing interval slots.
            expected = coarse_ms // interval_ms
            present = sum(1 for item in group if item.ts % interval_ms == 0)
            if present < expected:
                add(b, 'resample-incomplete', '{} of {} fine intervals are present'.format(present, expected), is_coarse=True)
            # Inputs have at most 36 digits; preserve exact sums regardless of group size.
            with localcontext() as ctx:
                ctx.prec = 40 + len(str(len(group)))
                values = (group[0].open, max(x.high for x in group), min(x.low for x in group), group[-1].close, sum((x.volume for x in group), Decimal(0)))
                for field, value in zip(('open', 'high', 'low', 'close', 'volume'), values):
                    if getattr(b, field) != value:
                        add(b, 'resample-mismatch', '{} is {} but the fine bars give {}'.format(field, b.cells[field], format(value.normalize(), 'f')), is_coarse=True)
    findings.sort(key=lambda f: (f.coarse, f.row, RULES.index(f.rule), f.detail))
    return Result(findings)
