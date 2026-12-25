#!/usr/bin/env python3
"""秒连云（Miaolianyun）套餐单价与周期折算核验脚本。

基于公开面板 9 档套餐（常规月/季/半年/年付、年付活动与不限时流量包），
计算不同计费周期的折合月均花费与每 GB 成本，并支持按月流量和预算筛选。
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Plan:
    name: str
    kind: str  # "recurring" | "annual_promo" | "onetime"
    gb: int
    speed_mbps: int
    month_cny: Optional[float] = None
    quarter_cny: Optional[float] = None
    half_year_cny: Optional[float] = None
    year_cny: Optional[float] = None
    onetime_cny: Optional[float] = None


PLANS: tuple[Plan, ...] = (
    Plan("Air 120G", "recurring", 120, 160, month_cny=8.0, quarter_cny=24.0, half_year_cny=48.0, year_cny=96.0),
    Plan("Base 220G", "recurring", 220, 160, month_cny=15.0, quarter_cny=45.0, half_year_cny=90.0, year_cny=180.0),
    Plan("Pro 320G", "recurring", 320, 160, month_cny=22.0, quarter_cny=66.0, half_year_cny=132.0, year_cny=262.0),
    Plan("Max 520G", "recurring", 520, 160, month_cny=28.0, quarter_cny=82.0, half_year_cny=162.0, year_cny=320.0),
    Plan("150G/月 年付活动", "annual_promo", 150, 160, year_cny=118.0),
    Plan("220G/月 年付活动", "annual_promo", 220, 160, year_cny=168.0),
    Plan("120G不限时", "onetime", 120, 160, onetime_cny=38.0),
    Plan("320G不限时", "onetime", 320, 160, onetime_cny=78.0),
    Plan("980G不限时", "onetime", 980, 160, onetime_cny=198.0),
)

PERIOD_MONTHS = {
    "month": 1,
    "quarter": 3,
    "half_year": 6,
    "year": 12,
}


def build_metrics(plan: Plan) -> dict:
    prices = {
        "month": plan.month_cny,
        "quarter": plan.quarter_cny,
        "half_year": plan.half_year_cny,
        "year": plan.year_cny,
        "onetime": plan.onetime_cny,
    }
    unit_cny_per_gb: dict[str, Optional[float]] = {}
    monthly_avg_cny: dict[str, Optional[float]] = {}

    for period, months in PERIOD_MONTHS.items():
        p = prices[period]
        if p is not None:
            unit_cny_per_gb[period] = round(p / (plan.gb * months), 4)
            monthly_avg_cny[period] = round(p / months, 2)
        else:
            unit_cny_per_gb[period] = None
            monthly_avg_cny[period] = None

    if plan.onetime_cny is not None:
        unit_cny_per_gb["onetime"] = round(plan.onetime_cny / plan.gb, 4)
        monthly_avg_cny["onetime"] = None
    else:
        unit_cny_per_gb["onetime"] = None
        monthly_avg_cny["onetime"] = None

    available_units = {k: v for k, v in unit_cny_per_gb.items() if v is not None}
    best_period = min(available_units, key=lambda k: available_units[k])
    best_unit = available_units[best_period]

    return {
        "name": plan.name,
        "kind": plan.kind,
        "gb": plan.gb,
        "speed_mbps": plan.speed_mbps,
        "prices_cny": prices,
        "unit_cny_per_gb": unit_cny_per_gb,
        "monthly_avg_cny": monthly_avg_cny,
        "best_period": best_period,
        "best_unit_cny_per_gb": best_unit,
    }


def fmt_price(val: Optional[float]) -> str:
    if val is None:
        return "-"
    return f"{val:.0f}" if val.is_integer() else f"{val:.2f}"


def fmt_unit(val: Optional[float]) -> str:
    return "-" if val is None else f"{val:.3f}"


def render_markdown(rows: list[dict]) -> str:
    labels = {
        "month": "月付",
        "quarter": "季付",
        "half_year": "半年付",
        "year": "年付",
        "onetime": "不限时",
    }
    lines = [
        "| 套餐 | 类型 | 流量(GB) | 限速 | 月付(¥) | 季付(¥) | 半年(¥) | 年付(¥) | 不限时(¥) | 最优单价(¥/GB) |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |",
    ]
    for r in rows:
        p = r["prices_cny"]
        best_label = labels[r['best_period']]
        best_val = fmt_unit(r['best_unit_cny_per_gb'])
        best = f"{best_label} {best_val}"
        m_s = fmt_price(p['month'])
        q_s = fmt_price(p['quarter'])
        h_s = fmt_price(p['half_year'])
        y_s = fmt_price(p['year'])
        o_s = fmt_price(p['onetime'])
        name = r['name']
        kind = r['kind']
        gb = r['gb']
        spd = r['speed_mbps']
        lines.append(f"| {name} | {kind} | {gb} | {spd}Mbps | {m_s} | {q_s} | {h_s} | {y_s} | {o_s} | {best} |")
    lines.append("")
    lines.append(f"共核验 {len(rows)} 档套餐；全部档位统一 160 Mbps 限速、1 倍流量计费。")
    return chr(10).join(lines)


def compare_onetime_breakeven(monthly_gb_need: float) -> list[str]:
    """按预估月耗流量，计算不限时包与 Air 120G 月付（8 元/月）的回本月数。"""
    if monthly_gb_need <= 0:
        return []
    out = []
    air_month = 8.0
    for plan in PLANS:
        if plan.kind != "onetime" or plan.onetime_cny is None:
            continue
        usable_months = plan.gb / monthly_gb_need
        breakeven_months = plan.onetime_cny / air_month
        verdict = "不限时更省" if usable_months > breakeven_months else "月付更省"
        out.append(
            f"- {plan.name}（¥{plan.onetime_cny:.0f}）：按月耗 {monthly_gb_need:.0f}GB 可用约 "
            f"{usable_months:.1f} 个月；与 Air 月付(¥8) 盈亏平衡点为 {breakeven_months:.2f} 个月 → {verdict}"
        )
    return out


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="秒连云套餐单价与周期折算核验工具")
    parser.add_argument(
        "--kind",
        choices=("all", "recurring", "annual_promo", "onetime"),
        default="all",
        help="按套餐类型筛选（默认 all）",
    )
    parser.add_argument("--min-gb", type=int, default=0, help="最低流量配额（GB）")
    parser.add_argument(
        "--max-monthly",
        type=float,
        default=None,
        help="最高可接受月均预算（仅过滤包含周期价的档位）",
    )
    parser.add_argument(
        "--sort",
        choices=("default", "unit_price", "gb"),
        default="default",
        help="排序方式：default / unit_price / gb",
    )
    parser.add_argument(
        "--usage-gb",
        type=float,
        default=None,
        help="输入预估月耗流量(GB)，额外输出不限时包与月付的回本对比",
    )
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown", help="输出格式")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    rows = [build_metrics(p) for p in PLANS]

    if args.kind != "all":
        rows = [r for r in rows if r["kind"] == args.kind]
    if args.min_gb > 0:
        rows = [r for r in rows if r["gb"] >= args.min_gb]
    if args.max_monthly is not None:
        filtered = []
        for r in rows:
            avgs = [v for k, v in r["monthly_avg_cny"].items() if k != "onetime" and v is not None]
            if avgs and min(avgs) <= args.max_monthly:
                filtered.append(r)
        rows = filtered

    if args.sort == "unit_price":
        rows.sort(key=lambda r: r["best_unit_cny_per_gb"])
    elif args.sort == "gb":
        rows.sort(key=lambda r: r["gb"])

    if args.format == "json":
        payload = {"plans": rows}
        if args.usage_gb is not None:
            payload["onetime_breakeven"] = compare_onetime_breakeven(args.usage_gb)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(render_markdown(rows))
        if args.usage_gb is not None:
            print()
            print("不限时流量包回本测算：")
            for line in compare_onetime_breakeven(args.usage_gb):
                print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
