"""Run with python -B -m unittest from dashboard/."""
import unittest
from unittest.mock import MagicMock, patch
from profiles import CARDS, PENDING, build
from instrument import measure, transaction
from app import catalog, execute


class TestWorkbench(unittest.TestCase):
    def test_survey(self):
        self.assertEqual(sorted(catalog()['order']), list(range(1, 21)))
        for n in PENDING:
            with self.assertRaises(ValueError):
                execute(dict(n=n, mode='rtl'))

    def test_default_rtl_transactions_and_limits(self):
        cases = [(n, None) for n in CARDS] + [
            (18, ['000', '00']), (18, ['7FF', 'FF']), (14, [14, 14]),
            (5, ['FF', 'FF']), (8, [31, 63]), (9, [0, 0]),
            (3, ['FFFF', '0000']), (4, [0, -400]), (12, [-32, 10]),
            (10, ['FF', '00']), (13, ['#ffffff', '#000000'])]
        for n, args in cases:
            with self.subTest(number=n, args=args):
                test = build(n, args)
                self.assertLessEqual(test.prog.size, 32)
                r = measure(test)
                self.assertEqual(r['issues'], [])
                self.assertEqual(r['actual'], r['expected'])
                self.assertEqual(len(r['spi']), 4)
                self.assertTrue(r['lanes'])
                self.assertGreater(len(r['spi']['SCK']), 10)

    def test_bad_arguments(self):
        for n, args in [(10, ['GF', '00']), (18, ['800','ff']), (12,[0,10]),
                        (4, [1,-401]), (13, ['#11','#222222'])]:
            with self.assertRaises(ValueError):
                build(n, args)

    def test_stale_or_missing_return(self):
        with patch('instrument.hardware',return_value=([],0,None,[])):
            self.assertEqual(measure(build(9,[0,0]),'COM1')['result'], 'Fail')
        with patch('instrument.hardware',return_value=([4],0,None,[])):
            self.assertEqual(measure(build(12,[1,200]),'COM1')['result'], 'Fail')

    def test_analyzer_and_gpio(self):
        fake = MagicMock()
        fake.read.return_value = [0xCB34, 0x5DA2]
        fake.status.return_value = 0
        la = MagicMock()
        la.read.side_effect = [b'\x55',b'\xaa',b'\x0d', b'\x00\x01'*1024+b'\x00\x00'*7168]
        with patch('instrument.hw_load') as load:
            trial = build(10)
            words, _, capture, warnings = transaction(fake, trial, la)
            load.assert_called_once_with(fake, trial.prog)
        self.assertEqual(words,trial.expected)
        self.assertEqual(fake.pulses.call_args.args[:2],(26,0))
        la.write.assert_called_once_with(bytes([0xa5,8,255]))
        self.assertEqual(len(capture['samples']),8192)
        self.assertEqual(capture['lanes']['DATA · P15'][0],[1,5242.88])
        self.assertTrue(warnings)  # NEC exceeds analyzer window


    def test_rmt_started_before_program_load(self):
        # The ESP32 RMT drives GPIO 26 low for ~1.1 ms when it starts. That must happen before the
        # program is loaded, never inside a frame (it broke RC5, DALI and CAN on the board).
        for n in (8, 5, 18, 10):
            order = MagicMock()
            order.bridge.read.return_value = []
            order.bridge.status.return_value = 0
            with patch('instrument.hw_load', order.hw_load):
                transaction(order.bridge, build(n))
            calls = [c[0] for c in order.mock_calls]
            first_pulse = calls.index('bridge.pulses')
            self.assertEqual(order.mock_calls[first_pulse].args, (26, 0, [1]))
            self.assertLess(first_pulse, calls.index('hw_load'))
            self.assertNotIn('bridge.gpio', calls)

if __name__ == '__main__':
    unittest.main()
