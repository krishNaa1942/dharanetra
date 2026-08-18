import json
from pathlib import Path

import pandas as pd

ML_DIR = Path(__file__).resolve().parents[1]
DATASET = ML_DIR / "data" / "demand_dataset.csv"
OUTPUT = ML_DIR / "evaluation" / "baseline_comparison.json"


def main() -> None:
    df = pd.read_csv(DATASET)
    grouped = []
    for scenario, group in df.groupby("scenario"):
        water_volume = group["water_demand"].sum()
        freshwater_volume = group["freshwater_intake"].sum()
        total = group["tds"].mean()
        grouped.append(
            {
                "scenario": scenario,
                "water_demand_l": round(water_volume, 1),
                "baseline_freshwater_l": round(water_volume, 1),
                "dharanetra_freshwater_l": round(freshwater_volume, 1),
                "reclaimed_l": round(water_volume - freshwater_volume, 1),
                "freshwater_reduction_pct": round(
                    (1.0 - freshwater_volume / water_volume) * 100.0, 1
                ),
                "avg_tds_ppm": round(total, 1),
            }
        )
    grouped.sort(key=lambda row: row["scenario"])

    totals = {
        "scenario": "ALL",
        "water_demand_l": round(df["water_demand"].sum(), 1),
        "baseline_freshwater_l": round(df["water_demand"].sum(), 1),
        "dharanetra_freshwater_l": round(df["freshwater_intake"].sum(), 1),
        "reclaimed_l": round((df["water_demand"] - df["freshwater_intake"]).sum(), 1),
        "freshwater_reduction_pct": round(
            (1.0 - df["freshwater_intake"].sum() / df["water_demand"].sum()) * 100.0, 1
        ),
        "avg_tds_ppm": round(df["tds"].mean(), 1),
    }
    result = {"rows": int(len(df)), "scenarios": grouped, "totals": totals}
    OUTPUT.write_text(json.dumps(result, indent=2))
    print(f"{'scenario':<18}{'reduction %':>12}{'avg tds':>10}")
    for row in grouped:
        print(f"{row['scenario']:<18}{row['freshwater_reduction_pct']:>11.1f}%{row['avg_tds_ppm']:>10.1f}")
    print(
        f"ALL   (50k+ step window): reduction {totals['freshwater_reduction_pct']}% "
        f"avg TDS {totals['avg_tds_ppm']} ppm"
    )
    print(f"Wrote {OUTPUT}")


if __name__ == "__main__":
    main()