import sys
from typing import BinaryIO, Dict, List, Optional, TextIO
from .bars import parse_bars
from .check import INTERVALS, analyze
from .load import InputError, decode_text, read_text
from .report import render


def main(argv: List[str], stdout: TextIO, stderr: TextIO, stdin: Optional[BinaryIO] = None) -> int:
    options = {}  # type: Dict[str, str]
    files = []  # type: List[str]
    dense = False
    missing = None  # type: Optional[str]
    unknown = False
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ('--interval', '--coarse', '--coarse-interval'):
            if i + 1 == len(argv):
                missing = arg
            else:
                i += 1
                options[arg] = argv[i]
        elif arg == '--dense':
            dense = True
        elif arg.startswith('-') and arg != '-':
            unknown = True
        else:
            files.append(arg)
        i += 1
    interval = options.get('--interval')
    coarse_interval = options.get('--coarse-interval')
    error = None  # type: Optional[str]
    if interval is None and missing != '--interval':
        error = '--interval is required'
    elif interval is not None and interval not in INTERVALS:
        error = '--interval must be 1m, 5m, 15m, 1h, 6h or 1d'
    elif coarse_interval is not None and coarse_interval not in INTERVALS:
        error = '--coarse-interval must be 1m, 5m, 15m, 1h, 6h or 1d'
    elif interval in INTERVALS and coarse_interval in INTERVALS and INTERVALS[coarse_interval] % INTERVALS[interval]:
        error = 'coarse interval is not a multiple of the interval'
    elif missing is None and (('--coarse' in options) != ('--coarse-interval' in options)):
        error = '--coarse and --coarse-interval go together'
    elif missing:
        error = missing + ' needs a value'
    elif len(files) != 1:
        error = 'expected one FILE argument'
    elif unknown:
        error = 'unknown option'
    elif files[0] == '-' and options.get('--coarse') == '-':
        error = 'fine and coarse inputs cannot both use stdin'
    if error:
        stderr.write('error: ' + error + '\n')
        return 2
    try:
        def input_text(path: str) -> str:
            if path != '-':
                return read_text(path)
            if stdin is None:
                raise InputError('cannot read input')
            try:
                return decode_text(stdin.read(8388609))
            except OSError:
                raise InputError('cannot read input')
        fine = parse_bars(input_text(files[0]), '')
        coarse = parse_bars(input_text(options['--coarse']), 'coarse ') if '--coarse' in options else None
        output, code = render(analyze(fine, INTERVALS[interval], dense, coarse, INTERVALS[coarse_interval] if coarse_interval else None), len(fine), len(coarse) if coarse is not None else 0)
    except InputError as exc:
        stderr.write('error: {}\n'.format(exc))
        return 2
    stdout.write(output)
    return code


def main_cli() -> int:
    """Console-script entry point: run with the process argv and standard streams."""
    return main(sys.argv[1:], sys.stdout, sys.stderr, sys.stdin.buffer)
