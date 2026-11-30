import unittest

from experiments.auction_memory.tick_execution import (
    MINUTE, NANOSECOND, Prints, _market, aggregate, price_admission, print_book, tick_entry,
)


def stamp(minute, seconds):
    return minute * MINUTE + int(seconds * NANOSECOND)


def prints(*rows):
    return Prints((stamp(minute, seconds), price, 1) for minute, seconds, price in rows)


def day():
    return {
        minute: {
            "date": "2026-11-09", "minute": minute, "open": 100, "high": 100,
            "low": 100, "close": 100, "volume": 1,
        }
        for minute in range(570, 960)
    }


class TickExecutionTests(unittest.TestCase):
    def test_market_mark_uses_first_print_in_exact_two_second_window(self):
        tape = prints((601, 8, 100), (601, 11, 101), (601, 11, 102), (602, 11.0001, 98))
        self.assertEqual(_market(tape, 601, 9, "market")["price"], 101)
        self.assertIsNone(_market(tape, 602, 9, "market")["price"])
        self.assertIsNone(_market(tape, 601, 0, "market")["price"])

    def test_queue_threshold_both_sides_and_arrival_offset(self):
        tape = prints((601, 0, 98.5), (601, 3, 98), (601, 9, 99),
                      (601, 10, 98.5), (601, 12, 98), (605, 9, 105))
        archive = day()
        for side, sequence in ((1, tape), (-1, Prints(zip(tape.times, [200 - p for p in tape.prices], tape.sizes)))):
            fill = tick_entry(sequence, archive, 600, side, 8, 0, 2, 0, "static")
            self.assertEqual((fill["reason"], fill["price"]), ("limit_open", 100 - side * 1.5))
            fill = tick_entry(sequence, archive, 600, side, 8, 0, 2, 9, "static")
            self.assertEqual((fill["reason"], fill["price"], fill["idx"]), ("limit_intrabar", 100 - side, 3))
            fill = tick_entry(sequence, archive, 600, side, 8, 0, 4, 9, "static")
            self.assertEqual((fill["reason"], fill["price"], fill["idx"]), ("limit_intrabar", 100 - side, 4))

    def test_passive_price_improvement_expires_after_arrival_window(self):
        tape = prints((601, 3, 95), (605, 0, 102))
        fill = tick_entry(tape, day(), 600, 1, 8, 0, 2, 0, "static")
        self.assertEqual((fill["reason"], fill["price"]), ("limit_intrabar", 99))

    def test_passive_prints_before_cancel_and_fallback_but_not_at_deadline(self):
        tape = prints((601, 9, 101), (602, 8, 98), (602, 9, 97), (605, 9, 105))
        archive = day()
        archive[601].update(high=104, close=104)
        fill = tick_entry(tape, archive, 600, 1, 8, 0, 2, 9, "deadline")
        self.assertEqual((fill["reason"], fill["idx"], fill["cancel_requested"]), ("limit_intrabar", 1, True))
        tape = prints((601, 9, 101), (602, 9, 97), (605, 9, 105))
        fill = tick_entry(tape, archive, 600, 1, 8, 0, 2, 9, "deadline")
        self.assertEqual((fill["reason"], fill["price"]), ("cancel", 97))
        tape = prints((601, 9, 101), (605, 8, 98), (605, 9, 96))
        for lag, expected_reason, expected_price in [(0, "timeout", None), (9, "limit_intrabar", 99)]:
            fill = tick_entry(tape, archive, 600, 1, 8, 0, 2, lag, "static")
            self.assertEqual((fill["reason"], fill["price"]), (expected_reason, expected_price))

    def test_one_minute_delay_keeps_resting_limit_through_cancel_transit(self):
        archive = day()
        archive[602].update(high=104, close=104)
        tape = prints((602, 9, 100), (603, 15, 98.5), (604, 9, 96))
        fill = tick_entry(tape, archive, 600, 1, 8, 1, 2, 9, "deadline")
        stressed = tick_entry(tape, archive, 600, 1, 8, 1, 4, 9, "deadline")
        self.assertEqual((fill["reason"], fill["idx"], fill["cancel_requested"]), ("limit_intrabar", 1, True))
        self.assertEqual((stressed["reason"], stressed["idx"], stressed["cancel_requested"]), ("cancel", 2, True))

    def test_print_drawdown_ignores_preentry_and_postexit_and_includes_trigger(self):
        tape = prints((601, 0, 200), (601, 3, 98.5), (601, 4, 104), (602, 0, 97),
                      (613, 0, 100), (613, 1, 150))
        trade = (1, {"idx": 1, "price": 99, "reason": "limit_intrabar"},
                 {"idx": 4, "price": 100, "reason": "liquidation"})
        raw = print_book(tape, [trade], 6, "raw_print")
        adverse = print_book(tape, [trade], 6, "one_adverse_tick")
        self.assertEqual(raw, {"n": 1, "net_usd": -4, "print_marked_drawdown_usd": 14})
        self.assertEqual(adverse, {"n": 1, "net_usd": -4.5, "print_marked_drawdown_usd": 14})
        single_mark = prints((601, 0, 100), (613, 0, 100))
        market_trade = (-1, {"idx": 0, "price": 100, "reason": "market"},
                        {"idx": 1, "price": 100, "reason": "liquidation"})
        self.assertEqual(print_book(single_mark, [market_trade], 3, "one_adverse_tick")["net_usd"], -4)

    def test_admission_requires_complete_day_and_prefer_zero_shift(self):
        archive = day()
        for minute in archive:
            archive[minute].update({field: 100 + 4 * (minute - 570) for field in ("open", "high", "low", "close")})
        tape = prints(*[(minute, 59, archive[minute]["close"]) for minute in archive])
        result = price_admission(tape, list(archive.values()))
        self.assertTrue(result["admitted"])
        self.assertEqual(result["close_alignment"]["0"]["median_absolute_difference_points"], 0)
        self.assertEqual(result["close_alignment"]["-1"]["median_absolute_difference_points"], 4)
        self.assertEqual(result["volume"]["minutes_with_difference"], 0)
        shifted = prints(*[(minute, 59, archive[minute]["close"] + 4) for minute in archive])
        self.assertFalse(price_admission(shifted, list(archive.values()))["admitted"])
        missing = Prints(zip(tape.times[:-1], tape.prices[:-1], tape.sizes[:-1]))
        self.assertFalse(price_admission(missing, list(archive.values()))["complete_regular_grid"])

    def test_aggregate_counts_and_excludes_unmatched_references(self):
        archive = day()
        tape = prints((601, 0, 98.5), (601, 9, 99), (601, 10, 98.5),
                      (605, 0, 100), (605, 9, 100), (613, 0, 100))
        intents = {(600, side, delay): (8, 1) for side in (-1, 1) for delay in (0, 1)}
        report = aggregate(tape, list(archive.values()), intents)
        selected = next(row for row in report["scenarios"] if
                        (row["lag_seconds"], row["delay_minutes"], row["queue_ticks"], row["policy"]) == (9, 0, 2, "static"))
        self.assertEqual((selected["intents"], selected["paired_intents"], selected["missing_liquidation"]), (2, 0, 2))
        flip = next(row for row in report["route_changes_at_nine_seconds"] if
                    (row["delay_minutes"], row["queue_ticks"], row["policy"]) == (0, 2, "static"))
        self.assertEqual(flip["changes"], [{"from": "limit_open", "to": "limit_intrabar", "count": 1}])


if __name__ == "__main__":
    unittest.main()
