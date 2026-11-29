"""Goods benchmarks. Thresholds are policy data, not hardcoded in rule logic."""
from contracts.models import GoodsBenchmark

GOODS: tuple[GoodsBenchmark, ...] = (
    GoodsBenchmark(goods_code="COPPER-CAT", category="copper cathodes", unit="MT",
                   benchmark_price=8900.0, tolerance_pct=12.0),
    GoodsBenchmark(goods_code="STEEL-HRC", category="hot-rolled steel coil", unit="MT",
                   benchmark_price=610.0, tolerance_pct=15.0),
    GoodsBenchmark(goods_code="ALUMINUM", category="aluminium ingots", unit="MT",
                   benchmark_price=2250.0, tolerance_pct=12.0),
    GoodsBenchmark(goods_code="WHEAT", category="milling wheat", unit="MT",
                   benchmark_price=290.0, tolerance_pct=18.0),
    GoodsBenchmark(goods_code="PHARMA", category="pharma intermediates", unit="KG",
                   benchmark_price=48.0, tolerance_pct=20.0),
    GoodsBenchmark(goods_code="ELECTRONIC", category="electronic components", unit="UNITS",
                   benchmark_price=12.5, tolerance_pct=25.0),
    GoodsBenchmark(goods_code="TIMBER", category="softwood timber", unit="CBM",
                   benchmark_price=175.0, tolerance_pct=15.0),
)

BY_CODE = {good.goods_code: good for good in GOODS}
CATEGORIES = tuple(good.category for good in GOODS)
