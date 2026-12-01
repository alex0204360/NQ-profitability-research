"""Attribute exposed archived gross trades at $9, including zero-trade dates."""
from pathlib import Path
import pandas as pd

root = Path(__file__).resolve().parent
rows = []
for panel in ("development", "transfer", "z3", "z4"):
    folder = root.parent / "auction_memory/results" / f"downside-{panel}"
    trades = pd.read_csv(folder / "trades.csv.gz").query("rule == 'shorts'").copy()
    trades["net"] = trades.gross - 9
    trades["deadline"] = trades.exit_minute - trades.entry_minute == 24
    for delay, group in trades.groupby("delay"):
        dates = group.groupby("date").net.sum().nlargest(3)
        rows.append(dict(panel=panel, delay=delay, trades=len(group), net=group.net.sum(),
                         deadline_net=group.loc[group.deadline, "net"].sum(),
                         early_net=group.loc[~group.deadline, "net"].sum(),
                         top_dates=" ".join(dates.index), top_three=dates.sum(),
                         remainder=group.net.sum()-dates.sum()))
pd.DataFrame(rows).to_csv(root / "exposed.csv", index=False)
