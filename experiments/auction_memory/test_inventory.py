import unittest

from experiments.auction_memory.inventory import Inventory


def bar(minute, close, *, volume=10, low=None, high=None, date="2026-01-06"):
    return {
        "date": date, "minute": minute, "open": close, "close": close,
        "high": close if high is None else high,
        "low": close if low is None else low, "volume": volume,
    }


def follow(bars, *, volume=True):
    inventory = Inventory(volume=volume)
    return [inventory.step(b, premarket=b["minute"] < 570) for b in bars]


def long_path():
    return [
        bar(568, 100, low=98), bar(569, 102, low=100),
        bar(570, 96), bar(574, 100), bar(575, 102),
    ]


def mirror(b):
    return {
        **b, "open": 200 - b["open"], "close": 200 - b["close"],
        "high": 200 - b["low"], "low": 200 - b["high"],
    }


class InventoryTests(unittest.TestCase):
    def test_adverse_then_break_even_releases_and_profit_first_retires(self):
        seed = bar(569, 100, low=99.5)
        adverse = follow([seed, bar(573, 99), bar(574, 100)])
        self.assertEqual((adverse[0]["active"], adverse[0]["armed"]), (1, 0))
        self.assertEqual((adverse[1]["active"], adverse[1]["armed"]), (1, 1))
        self.assertEqual((adverse[2]["offer"], adverse[2]["active"], adverse[2]["pulse"]), (10, 0, -1))

        profitable = follow([seed, bar(572, 101), bar(573, 99), bar(574, 100)])
        self.assertEqual((profitable[1]["active"], profitable[1]["armed"]), (0, 0))
        self.assertEqual((profitable[-1]["offer"], profitable[-1]["pulse"]), (0, 0))

    def test_creation_and_adverse_close_cannot_release_even_with_extreme_wicks(self):
        traces = follow([
            bar(569, 100, low=98, high=102),
            bar(574, 92, low=90, high=130),
            bar(575, 100, low=50, high=150),
        ])
        self.assertEqual((traces[0]["active"], traces[0]["armed"], traces[0]["pulse"]), (2, 0, 0))
        self.assertEqual((traces[1]["armed"], traces[1]["bid"], traces[1]["offer"], traces[1]["pulse"]),
                         (1, 0, 0, 0))
        self.assertEqual((traces[2]["offer"], traces[2]["pulse"]), (5, 0))

    def test_mirrored_prices_swap_release_direction_and_keep_gross(self):
        ordinary = follow(long_path())
        reflected = follow([mirror(b) for b in long_path()])
        self.assertEqual(ordinary[3]["pulse"], -1)
        for a, b in zip(ordinary, reflected):
            for field in ("active", "armed", "gross", "mean_mass"):
                self.assertEqual(a[field], b[field])
            self.assertEqual((a["bid"], a["offer"]), (b["offer"], b["bid"]))
            for field in ("signed", "pulse"):
                self.assertEqual(a[field], -b[field])

    def test_volume_units_change_masses_but_not_pressure_decisions(self):
        ordinary = follow(long_path())
        scaled = follow([{**b, "volume": 8 * b["volume"]} for b in long_path()])
        for a, b in zip(ordinary, scaled):
            for field in ("bid", "offer", "signed", "gross", "mean_mass"):
                self.assertEqual(b[field], 8 * a[field])
            for field in ("pulse", "active", "armed"):
                self.assertEqual(b[field], a[field])
        self.assertEqual([s["pulse"] for s in ordinary], [s["pulse"] for s in follow(long_path(), volume=False)])

    def test_only_first_qualifying_close_issues_in_each_independent_session(self):
        for session_date in ("2026-01-06", "2026-01-07"):
            traces = follow([{**b, "date": session_date} for b in long_path()])
            self.assertEqual([t["pulse"] for t in traces], [0, 0, 0, -1, 0])
            self.assertEqual((traces[3]["offer"], traces[4]["offer"]), (10, 10))
            self.assertEqual(traces[4]["signed"], -17.5)

    def test_pressure_decays_by_elapsed_minutes_and_never_issues_before_window(self):
        traces = follow([
            bar(569, 100, low=99.5), bar(570, 99), bar(571, 100), bar(574, 100),
        ])
        self.assertEqual((traces[2]["offer"], traces[2]["pulse"]), (10, 0))
        self.assertEqual(traces[3]["gross"], 10 * 0.75**3)
        self.assertEqual(traces[3]["signed"], -10 * 0.75**3)
        self.assertEqual(traces[3]["pulse"], 0)

    def test_unseen_suffix_cannot_change_prefix(self):
        prefix = long_path()[:3]
        original = follow(prefix + [bar(574, 100), bar(575, 102)])
        alternate = follow(prefix + [bar(574, 95), bar(575, 93)])
        self.assertEqual(follow(prefix), original[:3])
        self.assertEqual(original[:3], alternate[:3])
        self.assertEqual((original[3]["pulse"], alternate[3]["pulse"]), (-1, 0))


if __name__ == "__main__":
    unittest.main()
