import io
import unittest
from unittest.mock import patch
from typing import List, Tuple
from bar_integrity_check.bars import Bar
from bar_integrity_check.load import InputError, decode_text, read_text
from bar_integrity_check.bars import parse_bars
from bar_integrity_check.check import INTERVALS, Finding, Result, analyze
from bar_integrity_check.report import render
from bar_integrity_check.cli import main

HEADER = 'ts,open,high,low,close,volume'


def bars(rows: str, header: str = HEADER) -> List[Bar]:
    return parse_bars(header + '\n' + rows, '')


def rules(rows: str, interval: int = 60000, dense: bool = False) -> List[Finding]:
    return analyze(bars(rows), interval, dense, None, None).findings


def run_cli(args: List[str], data: bytes = b'') -> Tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = main(args, out, err, io.BytesIO(data))
    return code, out.getvalue(), err.getvalue()


class Tests(unittest.TestCase):
    def test_read_bom_removed(self) -> None:
        self.assertEqual(decode_text(b'\xef\xbb\xbfx'), 'x')
    def test_read_not_utf8_raises(self) -> None:
        with self.assertRaisesRegex(InputError, 'not valid UTF-8'): decode_text(b'\xff')
    def test_read_exactly_8388608_bytes_ok(self) -> None:
        self.assertEqual(len(read_text('x', lambda p, n: b'a' * (n - 1))), 8388608)
    def test_read_8388609_bytes_raises(self) -> None:
        with self.assertRaisesRegex(InputError, 'too large'): read_text('x', lambda p, n: b'a' * n)
    def test_read_oserror_raises(self) -> None:
        def fail(path: str, limit: int) -> bytes: raise OSError()
        with self.assertRaisesRegex(InputError, 'cannot read'): read_text('x', fail)
    def test_parse_ok(self) -> None:
        self.assertEqual(bars('0,1,2,1,2,3')[0].row, 1)
    def test_parse_default_symbol_dash(self) -> None:
        self.assertEqual(bars('0,1,2,1,2,3')[0].symbol, '-')
    def test_parse_empty_raises(self) -> None:
        with self.assertRaisesRegex(InputError, 'input is empty'): parse_bars('', '')
    def test_parse_header_only_raises(self) -> None:
        for ending in ('', '\n', '\r\n'):
            with self.subTest(ending=ending):
                with self.assertRaisesRegex(InputError, 'input has no bar rows'):
                    parse_bars(HEADER + ending, '')

    def test_parse_missing_column_raises(self) -> None:
        with self.assertRaisesRegex(InputError, 'missing column ts'): parse_bars('open', '')
    def test_parse_duplicate_column_raises(self) -> None:
        with self.assertRaisesRegex(InputError, 'duplicate column'): parse_bars('ts,ts', '')
    def test_parse_bad_csv_raises(self) -> None:
        with self.assertRaisesRegex(InputError, 'not valid CSV'): parse_bars('"bad', '')
    def test_parse_wrong_field_count_raises(self) -> None:
        with self.assertRaisesRegex(InputError, 'wrong number'): bars('0,1')
    def test_parse_blank_middle_line_raises(self) -> None:
        with self.assertRaisesRegex(InputError, 'wrong number'): bars('0,1,2,1,2,3\n\n0,1,2,1,2,3')
    def test_parse_non_integer_ts_raises(self) -> None:
        for value in ('1.0', '-1', ''):
            with self.subTest(value=value), self.assertRaisesRegex(InputError, 'bad ts'): bars(value + ',1,2,1,2,3')
    def test_parse_bad_price_raises(self) -> None:
        with self.assertRaisesRegex(InputError, 'bad open'): bars('0,NaN,2,1,2,3')
    def test_parse_bad_volume_raises(self) -> None:
        with self.assertRaisesRegex(InputError, 'bad volume'): bars('0,1,2,1,2,inf')
    def test_parse_bad_symbol_raises(self) -> None:
        with self.assertRaisesRegex(InputError, 'bad symbol'): bars('0,1,2,1,2,3,bad symbol', HEADER + ',symbol')
    def test_parse_coarse_label_in_error(self) -> None:
        with self.assertRaisesRegex(InputError, 'coarse row 1: bad ts'): parse_bars(HEADER + '\nx,1,2,1,2,3', 'coarse ')
    def test_parse_crlf_ok(self) -> None:
        self.assertEqual(len(parse_bars(HEADER + '\r\n0,1,2,1,2,3\r\n', '')), 1)
    def test_parse_unicode_line_separator_not_a_line_break(self) -> None:
        with self.assertRaises(InputError): bars('0,1,2,1,2,3\u20280,1,2,1,2,3')
    def test_parse_multiline_extra_columns_preserves_record_numbers(self) -> None:
        text = HEADER + ',note\r\n0,1,1,1,1,1,"first\r\nsecond"\r\n60000,1,1,1,1,1,"third"\r\n'
        found = parse_bars(text, '')
        self.assertEqual([item.row for item in found], [1, 2])
        self.assertEqual(found[0].cells['note'], 'first\r\nsecond')
        self.assertEqual(analyze(found, 60000, False, None, None).findings, [])

    def test_unterminated_multiline_record_is_input_error(self) -> None:
        text = HEADER + ',note\n0,1,1,1,1,1,"first\nsecond'
        with self.assertRaisesRegex(InputError, 'not valid CSV'):
            parse_bars(text, '')

    def test_parse_extra_columns_ignored(self) -> None:
        self.assertEqual(len(bars('0,1,2,1,2,3,x', HEADER + ',extra')), 1)
    def test_ohlc_ok(self) -> None:
        self.assertEqual(rules('0,1,2,1,2,3'), [])
    def test_ohlc_zero_price(self) -> None:
        self.assertTrue(any('open 0 is not above 0' in f.detail for f in rules('0,0,2,0,2,3')))
    def test_ohlc_negative_price(self) -> None:
        self.assertTrue(any('open -1 is not above 0' in f.detail for f in rules('0,-1,2,-1,2,3')))
    def test_ohlc_low_above_open(self) -> None:
        self.assertTrue(any('above min' in f.detail for f in rules('0,1,3,2,3,1')))
    def test_ohlc_low_above_close(self) -> None:
        self.assertTrue(any('above min' in f.detail for f in rules('0,3,3,2,1,1')))
    def test_ohlc_high_below_open(self) -> None:
        self.assertTrue(any('below max' in f.detail for f in rules('0,3,2,1,1,1')))
    def test_ohlc_high_below_close(self) -> None:
        self.assertTrue(any('below max' in f.detail for f in rules('0,1,2,1,3,1')))
    def test_ohlc_low_above_high(self) -> None:
        self.assertTrue(any('above high' in f.detail for f in rules('0,2,1,3,2,1')))
    def test_ohlc_coinbase_order_swap_caught(self) -> None:
        self.assertTrue(any(f.rule == 'ohlc-order' for f in rules('0,99,105,100,104,1')))
    def test_ohlc_coinbase_swap_not_always_caught(self) -> None:
        self.assertEqual(rules('0,99,105,99,104,1'), [])
    def test_ohlc_flat_bar_ok(self) -> None:
        self.assertEqual(rules('0,1,1,1,1,0'), [])
    def test_ohlc_decimal_exact(self) -> None:
        self.assertTrue(any('above min' in f.detail for f in rules('0,1.000000000000000001,2,1.000000000000000002,2,1')))
    def test_grid_on_grid_ok(self) -> None:
        self.assertEqual(rules('60000,1,1,1,1,1'), [])
    def test_grid_off_grid_1m(self) -> None:
        self.assertEqual(rules('1,1,1,1,1,1')[0].rule, 'off-grid')
    def test_grid_off_grid_1d_needs_utc_midnight(self) -> None:
        self.assertEqual(rules('60000,1,1,1,1,1', 86400000)[0].rule, 'off-grid')
    def test_grid_all_six_intervals(self) -> None:
        for value in INTERVALS.values():
            self.assertEqual(rules(str(value) + ',1,1,1,1,1', value), [])
    def test_duplicate_ts(self) -> None:
        self.assertEqual(rules('0,1,1,1,1,1\n0,1,1,1,1,1')[0].rule, 'duplicate-ts')
    def test_out_of_order(self) -> None:
        self.assertEqual(rules('60000,1,1,1,1,1\n0,1,1,1,1,1')[0].rule, 'out-of-order')
    def test_duplicate_and_order_are_per_symbol(self) -> None:
        data = bars('60000,1,1,1,1,1,A\n0,1,1,1,1,1,B', HEADER + ',symbol')
        self.assertEqual(analyze(data, 60000, False, None, None).findings, [])
    def test_late_bar_clears_or_splits_prior_gap(self) -> None:
        all_present = rules('0,1,1,1,1,1\n120000,1,1,1,1,1\n60000,1,1,1,1,1', dense=True)
        self.assertEqual([f.rule for f in all_present], ['out-of-order'])
        partial = rules('0,1,1,1,1,1\n240000,1,1,1,1,1\n120000,1,1,1,1,1', dense=True)
        gaps = [(f.row, f.detail) for f in partial if f.rule == 'gap']
        self.assertEqual(gaps, [(2, '1 missing bars from 180000'), (2, '1 missing bars from 60000')])

    def test_nonadjacent_duplicate_is_duplicate(self) -> None:
        result = rules('0,1,1,1,1,1\n60000,1,1,1,1,1\n0,1,1,1,1,1')
        self.assertEqual([(f.row, f.rule) for f in result], [(3, 'duplicate-ts')])

    def test_gap_is_info(self) -> None:
        self.assertTrue(rules('0,1,1,1,1,1\n120000,1,1,1,1,1')[0].info)
    def test_gap_count_and_start(self) -> None:
        self.assertEqual(rules('0,1,1,1,1,1\n180000,1,1,1,1,1')[0].detail, '2 missing bars from 60000')
    def test_gap_dense_is_finding(self) -> None:
        self.assertFalse(rules('0,1,1,1,1,1\n120000,1,1,1,1,1', dense=True)[0].info)
    def test_gap_not_computed_around_off_grid(self) -> None:
        self.assertFalse(any(f.rule == 'gap' for f in rules('0,1,1,1,1,1\n1,1,1,1,1,1\n180000,1,1,1,1,1')))
    def test_no_gap_when_adjacent(self) -> None:
        self.assertEqual(rules('0,1,1,1,1,1\n60000,1,1,1,1,1'), [])
    def test_info_only_exit_0(self) -> None:
        self.assertEqual(render(Result(rules('0,1,1,1,1,1\n120000,1,1,1,1,1')), 2, 0)[1], 0)
    def test_volume_ok(self) -> None:
        self.assertEqual(rules('0,1,2,1,2,1'), [])
    def test_volume_negative(self) -> None:
        self.assertEqual(rules('0,1,1,1,1,-1')[0].rule, 'negative-volume')
    def test_zero_volume_with_range(self) -> None:
        self.assertEqual(rules('0,1,2,1,2,0')[0].rule, 'zero-volume-range')
    def test_zero_volume_flat_ok(self) -> None:
        self.assertEqual(rules('0,1,1,1,1,0'), [])
    def test_zero_volume_decimal_forms(self) -> None:
        for v in ('0', '0.0', '0.000'):
            self.assertEqual(rules('0,1,1,1,1,' + v), [])
    def resample(self, coarse_row: str, fine_rows: str = '0,1,2,1,2,0.1\n60000,2,3,2,3,0.2\n120000,3,3,3,3,0\n180000,3,3,3,3,0\n240000,3,3,3,3,0') -> List[Finding]:
        return analyze(bars(fine_rows), 60000, False, bars(coarse_row), 300000).findings
    def test_resample_ok(self) -> None:
        self.assertEqual(self.resample('0,1,3,1,3,0.3'), [])
    def test_resample_missing_intervals_always_finding(self) -> None:
        for rows in ('0,1,2,1,2,0.1\n60000,2,3,2,3,0.2',
                     '0,1,2,1,2,0.1\n60000,2,3,2,3,0.2\n60001,3,3,3,3,0',
                     '0,1,2,1,2,0.1\n60000,2,3,2,3,0.2\n60000,3,3,3,3,0'):
            with self.subTest(rows=rows):
                findings = self.resample('0,1,3,1,3,0.3', rows)
                self.assertTrue(any(f.rule == 'resample-incomplete' and not f.info and f.coarse and f.detail == '2 of 5 fine intervals are present' for f in findings))

    def test_missing_coarse_group_including_first_and_final(self) -> None:
        fine = bars('\n'.join('{},1,1,1,1,1'.format(i * 60000) for i in range(15)))
        coarse = bars('300000,1,1,1,1,5')
        result = analyze(fine, 60000, False, coarse, 300000).findings
        missing = [f for f in result if f.rule == 'resample-missing']
        self.assertEqual([(f.row, f.detail, f.info, f.coarse) for f in missing], [(1, 'no coarse bar for bucket starting 0', False, False), (11, 'no coarse bar for bucket starting 600000', False, False)])

    def test_missing_coarse_checks_symbols_and_partial_groups(self) -> None:
        fine = bars('0,1,1,1,1,1,A\n300000,1,1,1,1,1,B', HEADER + ',symbol')
        coarse = bars('0,1,1,1,1,1,B', HEADER + ',symbol')
        missing = [f for f in analyze(fine, 60000, False, coarse, 300000).findings if f.rule == 'resample-missing']
        self.assertEqual([(f.symbol, f.row) for f in missing], [('A', 1), ('B', 2)])

    def test_off_grid_fine_alone_does_not_create_bucket(self) -> None:
        fine = bars('1,1,1,1,1,1')
        coarse = bars('0,1,1,1,1,1')
        self.assertFalse(any(f.rule == 'resample-missing' for f in analyze(fine, 60000, False, coarse, 300000).findings))

    def test_off_grid_rows_do_not_change_aggregate(self) -> None:
        fine = '\n'.join('{},1,1,1,1,1'.format(i * 60000) for i in range(5))
        for extra in ('1,1,99,1,1,2', '90001,1,99,1,1,2', '299999,1,99,1,1,2'):
            with self.subTest(extra=extra):
                found = self.resample('0,1,1,1,1,5', fine + '\n' + extra)
                self.assertIn('off-grid', [f.rule for f in found])
                self.assertNotIn('resample-mismatch', [f.rule for f in found])
                self.assertNotIn('resample-incomplete', [f.rule for f in found])

    def test_only_off_grid_rows_leave_coarse_orphan(self) -> None:
        found = self.resample('0,1,1,1,1,1', '1,1,1,1,1,1')
        self.assertIn('off-grid', [f.rule for f in found])
        self.assertIn('resample-orphan', [f.rule for f in found])
        self.assertNotIn('resample-mismatch', [f.rule for f in found])

    def test_resample_open_mismatch(self) -> None:
        self.assertIn('open is 2', self.resample('0,2,3,1,3,0.3')[0].detail)
    def test_resample_high_mismatch(self) -> None:
        self.assertIn('high is 4', self.resample('0,1,4,1,3,0.3')[0].detail)
    def test_resample_low_mismatch(self) -> None:
        self.assertTrue(any(f.rule == 'resample-mismatch' and 'low is 2' in f.detail for f in self.resample('0,1,3,2,3,0.3')))
    def test_resample_close_mismatch(self) -> None:
        self.assertIn('close is 2', self.resample('0,1,3,1,2,0.3')[0].detail)
    def test_resample_volume_mismatch(self) -> None:
        self.assertIn('volume is 1', self.resample('0,1,3,1,3,1')[0].detail)
    def test_resample_exact_decimal_sum(self) -> None:
        self.assertEqual(self.resample('0,1,3,1,3,0.3'), [])
    def test_resample_orphan(self) -> None:
        self.assertIn('resample-orphan', [f.rule for f in self.resample('300000,1,3,1,3,1')])
    def test_resample_off_grid_coarse_ts(self) -> None:
        self.assertIn('off-grid', [f.rule for f in self.resample('1,1,3,1,3,1')])
    def test_resample_per_symbol(self) -> None:
        f = bars('0,1,1,1,1,1,A', HEADER + ',symbol')
        c = bars('0,1,1,1,1,1,B', HEADER + ',symbol')
        self.assertIn('resample-orphan', [x.rule for x in analyze(f, 60000, False, c, 300000).findings])
    def test_coarse_rows_receive_baseline_integrity_checks(self) -> None:
        fine = bars('0,1,1,1,1,1\n300000,1,1,1,1,1')
        coarse = bars('300000,1,1,1,1,1\n0,1,1,1,1,1')
        result = analyze(fine, 60000, False, coarse, 300000).findings
        self.assertTrue(any(f.coarse and f.rule == 'out-of-order' for f in result))
        coarse = bars('0,1,1,2,1,-1')
        result = analyze(fine, 60000, False, coarse, 300000).findings
        self.assertTrue(any(f.coarse and f.rule == 'ohlc-order' for f in result))
        self.assertTrue(any(f.coarse and f.rule == 'negative-volume' for f in result))
        coarse = bars('0,1,2,1,2,0')
        result = analyze(fine, 60000, False, coarse, 300000).findings
        self.assertTrue(any(f.coarse and f.rule == 'zero-volume-range' for f in result))

    def test_coarse_gap_is_info_or_dense_finding(self) -> None:
        fine = bars('0,1,1,1,1,1\n600000,1,1,1,1,1')
        coarse = bars('0,1,1,1,1,1\n600000,1,1,1,1,1')
        for dense in (False, True):
            with self.subTest(dense=dense):
                found = [f for f in analyze(fine, 60000, dense, coarse, 300000).findings if f.coarse and f.rule == 'gap']
                self.assertEqual([(f.detail, f.info) for f in found], [('1 missing bars from 300000', not dense)])
        coarse = bars('0,1,1,1,1,1\n600000,1,1,1,1,1\n300000,1,1,1,1,1')
        self.assertFalse(any(f.coarse and f.rule == 'gap' for f in analyze(fine, 60000, True, coarse, 300000).findings))

    def test_resample_duplicate_fine_bar_ignored(self) -> None:
        result = self.resample('0,1,3,1,3,0.3', '0,1,2,1,2,0.1\n0,9,9,9,9,5\n60000,2,3,2,3,0.2\n120000,3,3,3,3,0\n180000,3,3,3,3,0\n240000,3,3,3,3,0')
        self.assertEqual([f.rule for f in result], ['duplicate-ts'])
    def test_coarse_duplicate_timestamps_are_per_symbol_and_nonadjacent(self) -> None:
        fine = bars('0,1,1,1,1,1,A\n0,1,1,1,1,1,B', HEADER + ',symbol')
        coarse = bars('0,1,1,1,1,1,A\n0,1,1,1,1,1,B\n0,1,1,1,1,1,A', HEADER + ',symbol')
        found = analyze(fine, 60000, False, coarse, 300000).findings
        self.assertEqual([(f.rule, f.symbol, f.row, f.coarse, f.info) for f in found if f.rule == 'duplicate-ts'],
                         [('duplicate-ts', 'A', 3, True, False)])

    def test_coarse_duplicate_off_grid_is_reported(self) -> None:
        fine = bars('0,1,1,1,1,1')
        coarse = bars('1,1,1,1,1,1\n1,1,1,1,1,1')
        found = analyze(fine, 60000, False, coarse, 300000).findings
        self.assertEqual([f.rule for f in found], ['resample-missing', 'off-grid', 'off-grid', 'duplicate-ts'])
    def test_resample_partial_interval_shows_mismatch(self) -> None:
        self.assertEqual(self.resample('0,1,3,1,3,0.3', '0,1,2,1,2,0.1')[0].rule, 'resample-mismatch')
    def test_resample_multiple_fields_sorted_by_detail(self) -> None:
        f = self.resample('0,1,4,1,2,0.3')
        self.assertTrue(f[0].detail.startswith('close'))
        self.assertTrue(f[1].detail.startswith('high'))
    def test_render_no_findings(self) -> None:
        self.assertEqual(render(Result([]), 1, 0), ('summary: 0 findings, 0 info in 1 rows, 0 coarse rows\n', 0))
    def test_render_findings_and_summary(self) -> None:
        self.assertEqual(render(Result([Finding(False, 1, '-', 'x', 'y', False)]), 1, 0), ('row 1: -: x: y\nsummary: 1 findings, 0 info in 1 rows, 0 coarse rows\n', 1))
    def test_render_info_prefix(self) -> None:
        self.assertTrue(render(Result([Finding(False, 1, '-', 'gap', 'x', True)]), 1, 0)[0].startswith('info: row'))
    def test_render_coarse_prefix(self) -> None:
        self.assertTrue(render(Result([Finding(True, 1, '-', 'off-grid', 'x', False)]), 1, 1)[0].startswith('coarse row'))
    def test_sort_row_rule_detail_fine_before_coarse(self) -> None:
        f = self.resample('0,1,4,1,2,0.3', '0,0,2,0,2,0.1\n60000,2,3,2,3,0.2')
        self.assertFalse(f[0].coarse)
        for rule in ('ohlc-order', 'resample-mismatch', 'resample-incomplete'):
            details = [x.detail for x in f if x.rule == rule]
            self.assertEqual(details, sorted(details))
    def test_summary_counts_info_separately(self) -> None:
        f = [Finding(False, 1, '-', 'gap', 'x', True), Finding(False, 2, '-', 'gap', 'x', False)]
        self.assertIn('1 findings, 1 info', render(Result(f), 2, 0)[0])
    def test_cli_ok_exit_0(self) -> None:
        self.assertEqual(run_cli(['--interval', '1m', 'samples/ok.csv']), (0, 'summary: 0 findings, 0 info in 4 rows, 0 coarse rows\n', ''))
    def test_cli_gap_exit_0(self) -> None:
        self.assertEqual(run_cli(['--interval', '1m', 'samples/gap.csv']), (0, 'info: row 3: TEST-A: gap: 2 missing bars from 1700000160000\nsummary: 0 findings, 1 info in 4 rows, 0 coarse rows\n', ''))
    def test_cli_gap_dense_exit_1(self) -> None:
        self.assertEqual(run_cli(['--interval', '1m', '--dense', 'samples/gap.csv']), (1, 'row 3: TEST-A: gap: 2 missing bars from 1700000160000\nsummary: 1 findings, 0 info in 4 rows, 0 coarse rows\n', ''))
    def test_cli_bad_exit_1(self) -> None:
        expected = ('row 2: TEST-A: ohlc-order: low 100 is above min(open, close) 99\nrow 3: TEST-A: ohlc-order: low 0 is not above 0\nrow 3: TEST-A: ohlc-order: open 0 is not above 0\nrow 4: TEST-A: off-grid: ts 1700000221000 is not a multiple of 60000\nrow 6: TEST-A: duplicate-ts: ts 1700000280000 repeats an earlier bar\nrow 7: TEST-A: out-of-order: ts 1700000220000 is before the earlier ts 1700000280000\nrow 8: TEST-A: negative-volume: volume -1 is below 0\nrow 9: TEST-A: zero-volume-range: volume is 0 but high 12 is not low 9\nsummary: 8 findings, 0 info in 10 rows, 0 coarse rows\n')
        self.assertEqual(run_cli(['--interval', '1m', 'samples/bad.csv']), (1, expected, ''))
    def test_cli_resample_ok_exact(self) -> None:
        self.assertEqual(run_cli(['--interval', '1m', '--coarse', 'samples/coarse-ok.csv', '--coarse-interval', '5m', 'samples/fine.csv']), (0, 'summary: 0 findings, 0 info in 5 rows, 1 coarse rows\n', ''))
    def test_cli_resample_bad_exact(self) -> None:
        expected = 'coarse row 1: TEST-A: resample-mismatch: close is 104 but the fine bars give 105\ncoarse row 1: TEST-A: resample-mismatch: high is 107 but the fine bars give 106\ncoarse row 2: TEST-A: resample-orphan: no fine bars for this coarse bar\ncoarse row 3: TEST-A: off-grid: ts 1700000101000 is not a multiple of 300000\ncoarse row 3: TEST-A: out-of-order: ts 1700000101000 is before the earlier ts 1700000400000\nsummary: 5 findings, 0 info in 5 rows, 3 coarse rows\n'
        self.assertEqual(run_cli(['--interval', '1m', '--coarse', 'samples/coarse-bad.csv', '--coarse-interval', '5m', 'samples/fine.csv']), (1, expected, ''))
    def test_cli_stdin_dash(self) -> None:
        self.assertEqual(run_cli(['-', '--interval', '1m'], (HEADER + '\n0,1,1,1,1,1\n').encode())[0], 0)
    def test_cli_coarse_from_stdin(self) -> None:
        with open('samples/coarse-ok.csv', 'rb') as handle:
            data = handle.read()
        result = run_cli(['--interval', '1m', '--coarse', '-', '--coarse-interval', '5m', 'samples/fine.csv'], data)
        self.assertEqual(result, (0, 'summary: 0 findings, 0 info in 5 rows, 1 coarse rows\n', ''))

    def test_cli_both_inputs_cannot_use_stdin(self) -> None:
        result = run_cli(['--interval', '1m', '--coarse', '-', '--coarse-interval', '5m', '-'])
        self.assertEqual(result, (2, '', 'error: fine and coarse inputs cannot both use stdin\n'))

    def test_cli_coarse_stdin_read_error_is_input_error(self) -> None:
        class Broken:
            def read(self, size: int) -> bytes:
                raise OSError()
        out, err = io.StringIO(), io.StringIO()
        result = main(['--interval', '1m', '--coarse', '-', '--coarse-interval', '5m', 'samples/fine.csv'], out, err, Broken())
        self.assertEqual((result, out.getvalue(), err.getvalue()), (2, '', 'error: cannot read input\n'))

    def test_cli_rejects_header_only_fine_and_coarse(self) -> None:
        self.assertEqual(run_cli(['--interval', '1m', '-'], (HEADER + '\n').encode()), (2, '', 'error: input has no bar rows\n'))
        with patch('bar_integrity_check.cli.read_text', return_value=HEADER + '\n'):
            result = run_cli(['--interval', '1m', '--coarse', 'coarse.csv', '--coarse-interval', '5m', '-'], (HEADER + '\n0,1,1,1,1,1\n').encode())
        self.assertEqual(result, (2, '', 'error: coarse input has no bar rows\n'))

    def test_cli_interval_required(self) -> None:
        self.assertEqual(run_cli(['x']), (2, '', 'error: --interval is required\n'))
    def test_cli_interval_bad(self) -> None:
        self.assertEqual(run_cli(['--interval', 'x', 'x'])[2], 'error: --interval must be 1m, 5m, 15m, 1h, 6h or 1d\n')
    def test_cli_coarse_interval_bad(self) -> None:
        self.assertEqual(run_cli(['--interval', '1m', '--coarse-interval', 'x', 'x'])[2], 'error: --coarse-interval must be 1m, 5m, 15m, 1h, 6h or 1d\n')
    def test_cli_coarse_interval_not_multiple(self) -> None:
        self.assertEqual(run_cli(['--interval', '5m', '--coarse-interval', '1m', 'x'])[2], 'error: coarse interval is not a multiple of the interval\n')
    def test_cli_coarse_without_interval(self) -> None:
        self.assertEqual(run_cli(['--interval', '1m', '--coarse', 'x', 'x'])[2], 'error: --coarse and --coarse-interval go together\n')
    def test_cli_option_without_value(self) -> None:
        for opt in ('--interval', '--coarse', '--coarse-interval'):
            args = [opt] if opt == '--interval' else ['--interval', '1m', opt]
            self.assertEqual(run_cli(args)[2], 'error: ' + opt + ' needs a value\n')
    def test_cli_no_file(self) -> None:
        self.assertEqual(run_cli(['--interval', '1m'])[2], 'error: expected one FILE argument\n')
    def test_cli_two_files(self) -> None:
        self.assertEqual(run_cli(['--interval', '1m', 'x', 'y'])[2], 'error: expected one FILE argument\n')
    def test_cli_unknown_option(self) -> None:
        self.assertEqual(run_cli(['--interval', '1m', 'x', '--bad'])[2], 'error: unknown option\n')
    def test_cli_missing_file(self) -> None:
        self.assertEqual(run_cli(['--interval', '1m', 'missing.csv'])[2], 'error: cannot read input\n')
    def test_cli_missing_column_exit_2(self) -> None:
        with patch('bar_integrity_check.cli.read_text', return_value='open'):
            self.assertEqual(run_cli(['--interval', '1m', 'x']), (2, '', 'error: missing column ts\n'))
    def test_cli_bad_ts_exit_2(self) -> None:
        with patch('bar_integrity_check.cli.read_text', return_value=HEADER + '\nx,1,1,1,1,1'):
            self.assertEqual(run_cli(['--interval', '1m', 'x']), (2, '', 'error: row 1: bad ts\n'))
    def test_cli_empty_stdout_on_error(self) -> None:
        self.assertEqual(run_cli(['--interval', '1m', 'missing.csv'])[1], '')
