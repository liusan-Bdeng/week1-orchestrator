#!/usr/bin/env python3
"""check_seed.py — 种子数据静态校验（第 2 周 A2-2 版）。

不依赖 Neo4j，只读 graph/seed/ 下的 csv，做 10 项可核对检查：
文件存在、UTF-8 无 BOM、表头与空行、行数、主键、枚举、外键、
规则覆盖率、数值合法性、订单表（10 笔 + 含时区 pay_time）。

第 2 周变化（仍保持 10 项检查）：orders.csv 由 3 笔补到 10 笔，新增 pay_time 列；
rules.csv 新增 outside_window_decision 列（窗口外结论，第 2 周 D2-2 对齐时定稿）
（ISO 8601 含 +08:00，供 C 的 order_info 五字段直接使用）；第 10 项同时校验
signed_date 与 pay_time 的先后关系，并在末尾打印窗口覆盖摘要（信息项，不计入 PASS/FAIL）。

用法：
    python check_seed.py                 # 校验脚本同目录下的 csv
    python check_seed.py --data-dir .    # 指定 csv 目录
    python check_seed.py --verbose       # 额外打印每张表的形状与前两行

退出码：0 = 全部通过（PASS）；1 = 存在失败项（FAIL）。
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import unicodedata
from pathlib import Path

# 与 B-2 破损枚举、D-3 gold_answer 逐字一致的冻结口径
DAMAGE_TYPES = ["裂痕", "污渍", "缺件", "包装破损", "无明显破损"]
DECISIONS = ["可退换", "不可退换", "需人工"]

REQUIRED_FILES = ["categories.csv", "products.csv", "rules.csv", "windows.csv", "standards.csv"]
OPTIONAL_FILES = ["orders.csv"]

EXPECTED_HEADER = {
    "categories.csv": ["category_id", "name", "level", "parent_category_id"],
    "products.csv": ["product_id", "name", "category_id", "brand", "price"],
    "rules.csv": ["rule_id", "rule_name", "category_id", "decision", "priority", "outside_window_decision"],
    "windows.csv": ["rule_id", "days", "start_from"],
    "standards.csv": ["rule_id", "damage_type", "is_non_human", "threshold"],
    "orders.csv": ["order_id", "product_id", "signed_date", "pay_time", "buyer_id", "status"],
}

MIN_ROWS = {"categories.csv": 5, "products.csv": 10, "rules.csv": 3, "windows.csv": 3, "standards.csv": 6}
EXACT_ROWS = {"categories.csv": 5, "products.csv": 10, "rules.csv": 3}

DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PAY_TIME_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+08:00$")

# 演示口径：签收天数按该参考日计算，与 C 的 smoke 用例（2026-11-28）一致
REFERENCE_DATE = "2026-11-28"


def display_width(text: str) -> int:
    """按终端显示宽度计算字符数：中文与全角符号占 2 列。"""
    return sum(2 if unicodedata.east_asian_width(ch) in {"W", "F"} else 1 for ch in text)


def pad_to(text: str, width: int) -> str:
    return text + " " * max(2, width - display_width(text))


class Report:
    """收集逐项检查结果，最后统一输出。"""

    def __init__(self) -> None:
        self.items: list[tuple[str, bool, str]] = []

    def add(self, name: str, ok: bool, detail: str = "") -> bool:
        self.items.append((name, ok, detail))
        return ok

    def render(self) -> bool:
        total = len(self.items)
        for idx, (name, ok, detail) in enumerate(self.items, start=1):
            flag = "PASS" if ok else "FAIL"
            print(f"[{idx:>2}/{total}] {pad_to(name, 46)} {flag}")
            if detail:
                for row in detail.splitlines():
                    print(f"      {row}")
        failed = [name for name, ok, _ in self.items if not ok]
        print("-" * 72)
        if failed:
            print(f"汇总：{total - len(failed)} 项通过，{len(failed)} 项失败 → FAIL")
            print("失败项：" + "、".join(failed))
            return False
        print(f"汇总：{total} 项通过，0 项失败 → PASS")
        return True


def read_table(path: Path, errors: list[str], verbose: bool) -> tuple[list[str], list[dict]]:
    """按 UTF-8（无 BOM）读取 csv，返回表头与数据行；空行计入错误。"""
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        errors.append(f"{path.name}: 文件带 BOM，请另存为 UTF-8 无 BOM")
        text = raw.decode("utf-8-sig")
    else:
        text = raw.decode("utf-8")

    lines = text.splitlines()
    if any(not line.strip() for line in lines):
        errors.append(f"{path.name}: 存在空行")
    data_lines = [line for line in lines if line.strip()]

    reader = list(csv.DictReader(data_lines))
    header = list(reader[0].keys()) if reader else (data_lines[0].split(",") if data_lines else [])
    rows = [{k: (v.strip() if isinstance(v, str) else v) for k, v in row.items()} for row in reader]
    if verbose and rows:
        print(f"      {path.name}: {len(rows)} 行 × {len(header)} 列，示例 {rows[0]}")
    return header, rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="校验 Neo4j 种子 csv 的行数、枚举、外键与规则覆盖率，输出 PASS/FAIL。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--data-dir", default=str(Path(__file__).resolve().parent), help="csv 所在目录，默认脚本所在目录")
    parser.add_argument("--verbose", action="store_true", help="打印每张表的行数与前一条示例")
    args = parser.parse_args(argv)

    data_dir = Path(args.data_dir)
    report = Report()

    # 1. 文件存在
    missing = [name for name in REQUIRED_FILES if not (data_dir / name).is_file()]
    present_optional = [name for name in OPTIONAL_FILES if (data_dir / name).is_file()]
    report.add("文件存在性（5 张必需表）", not missing, "缺少：" + "、".join(missing) if missing else f"目录 {data_dir}")
    if missing:
        return 0 if report.render() else 1

    # 2. 读取与编码
    tables: dict[str, list[dict]] = {}
    headers: dict[str, list[str]] = {}
    read_errors: list[str] = []
    for name in REQUIRED_FILES + present_optional:
        headers[name], tables[name] = read_table(data_dir / name, read_errors, args.verbose)
    report.add("编码 UTF-8 无 BOM / 无空行", not read_errors, "\n".join(read_errors))

    # 3. 表头一致
    header_errors = []
    for name, expected in EXPECTED_HEADER.items():
        if name not in headers:
            continue
        if headers[name] != expected:
            header_errors.append(f"{name}: 期望 {expected}，实际 {headers[name]}")
    report.add("表头字段与清单逐字一致", not header_errors, "\n".join(header_errors))

    # 4. 行数
    row_errors = []
    for name, minimum in MIN_ROWS.items():
        actual = len(tables.get(name, []))
        if actual < minimum:
            row_errors.append(f"{name}: {actual} 行，少于要求 {minimum} 行")
        elif name in EXACT_ROWS and actual != EXACT_ROWS[name]:
            row_errors.append(f"{name}: {actual} 行，要求恰好 {EXACT_ROWS[name]} 行")
    report.add("行数 5 / 10 / 3 / ≥3 / ≥6", not row_errors, "\n".join(row_errors))

    # 5. 主键唯一且非空
    key_errors = []
    pk = {"categories.csv": "category_id", "products.csv": "product_id", "rules.csv": "rule_id", "orders.csv": "order_id"}
    for name, column in pk.items():
        if name not in tables:
            continue
        values = [row.get(column, "") for row in tables[name]]
        if any(not value for value in values):
            key_errors.append(f"{name}.{column}: 存在空值")
        duplicated = {value for value in values if values.count(value) > 1}
        if duplicated:
            key_errors.append(f"{name}.{column}: 重复 {sorted(duplicated)}")
    report.add("主键非空且唯一", not key_errors, "\n".join(key_errors))

    # 6. 枚举
    enum_errors = []
    for row in tables["rules.csv"]:
        if row["decision"] not in DECISIONS:
            enum_errors.append(f"rules.decision='{row['decision']}' 不在 {DECISIONS}")
        outside = row.get("outside_window_decision", "")
        if outside not in DECISIONS:
            enum_errors.append(f"rules.outside_window_decision='{outside}' 不在 {DECISIONS}")
    for row in tables["standards.csv"]:
        if row["damage_type"] not in DAMAGE_TYPES:
            enum_errors.append(f"standards.damage_type='{row['damage_type']}' 不在 {DAMAGE_TYPES}")
        if row["is_non_human"].lower() not in {"true", "false"}:
            enum_errors.append(f"standards.is_non_human='{row['is_non_human']}' 只能是 true/false")
    report.add("枚举：decision / outside_window_decision 3 值，damage_type 5 值", not enum_errors, "\n".join(enum_errors))

    # 7. 外键
    category_ids = {row["category_id"] for row in tables["categories.csv"]}
    product_ids = {row["product_id"] for row in tables["products.csv"]}
    rule_ids = {row["rule_id"] for row in tables["rules.csv"]}
    fk_errors = []
    for row in tables["products.csv"]:
        if row["category_id"] not in category_ids:
            fk_errors.append(f"products {row['product_id']}→category_id {row['category_id']} 悬空")
    for row in tables["rules.csv"]:
        if row["category_id"] not in category_ids:
            fk_errors.append(f"rules {row['rule_id']}→category_id {row['category_id']} 悬空")
    for name in ("windows.csv", "standards.csv"):
        for row in tables[name]:
            if row["rule_id"] not in rule_ids:
                fk_errors.append(f"{name} {row['rule_id']} 悬空")
    for row in tables.get("orders.csv", []):
        if row["product_id"] not in product_ids:
            fk_errors.append(f"orders {row['order_id']}→product_id {row['product_id']} 悬空")
    report.add("外键无悬空（含订单→商品）", not fk_errors, "\n".join(fk_errors))

    # 8. 规则覆盖率
    covered_windows = {row["rule_id"] for row in tables["windows.csv"]}
    covered_standards = {row["rule_id"] for row in tables["standards.csv"]}
    cover_errors = []
    for rule_id in sorted(rule_ids):
        if rule_id not in covered_windows:
            cover_errors.append(f"{rule_id}: windows.csv 无记录")
        if rule_id not in covered_standards:
            cover_errors.append(f"{rule_id}: standards.csv 无记录")
    report.add("3 条规则均覆盖窗口与破损标准", not cover_errors, "\n".join(cover_errors))

    # 9. 数值合法性
    num_errors = []
    for row in tables["products.csv"]:
        try:
            if float(row["price"]) <= 0:
                raise ValueError
        except ValueError:
            num_errors.append(f"products {row['product_id']}.price='{row['price']}' 非正数")
    for row in tables["windows.csv"]:
        try:
            if int(row["days"]) <= 0:
                raise ValueError
        except ValueError:
            num_errors.append(f"windows {row['rule_id']}.days='{row['days']}' 非正整数")
    for row in tables["categories.csv"]:
        try:
            int(row["level"])
        except ValueError:
            num_errors.append(f"categories {row['category_id']}.level='{row['level']}' 非整数")
    for row in tables["rules.csv"]:
        try:
            int(row["priority"])
        except ValueError:
            num_errors.append(f"rules {row['rule_id']}.priority='{row['priority']}' 非整数")
    report.add("数值字段合法（price/days/level/priority）", not num_errors, "\n".join(num_errors))

    # 10. 订单表（A2-2 交付物：10 笔，含时区 pay_time）
    if "orders.csv" in tables:
        order_errors = []
        for row in tables["orders.csv"]:
            if not DATE_PATTERN.match(row["signed_date"]):
                order_errors.append(
                    f"orders {row['order_id']}.signed_date='{row['signed_date']}' 不是 YYYY-MM-DD")
            if not PAY_TIME_PATTERN.match(row["pay_time"]):
                order_errors.append(
                    f"orders {row['order_id']}.pay_time='{row['pay_time']}' 不是含 +08:00 的 ISO 8601")
            elif row["signed_date"] and row["pay_time"][:10] > row["signed_date"]:
                order_errors.append(
                    f"orders {row['order_id']} 支付日期 {row['pay_time'][:10]} 晚于签收日期 {row['signed_date']}")
        report.add(f"订单表校验（{len(tables['orders.csv'])} 行，含时区 pay_time）", not order_errors, "\n".join(order_errors))
    else:
        report.add("订单表可选校验（未提供 orders.csv）", True, "Order 节点将无种子数据，6 类节点可视化会缺一类")

    passed = report.render()

    # 信息项：窗口覆盖摘要（不计入 PASS/FAIL，供 A2-2 验收对照）
    if "orders.csv" in tables and "windows.csv" in tables:
        from datetime import date
        ref = date.fromisoformat(REFERENCE_DATE)
        days_by_rule = {row["rule_id"]: int(row["days"]) for row in tables["windows.csv"]}
        product_rule = {}
        for product in tables["products.csv"]:
            product_rule[product["product_id"]] = {
                rule["rule_id"] for rule in tables["rules.csv"]
                if rule["category_id"] == product["category_id"]
            }
        print("\n窗口覆盖摘要（参考日 %s；签收天数 = 参考日 - signed_date）：" % REFERENCE_DATE)
        for row in tables["orders.csv"]:
            rules = sorted(product_rule.get(row["product_id"], set()))
            signed = (ref - date.fromisoformat(row["signed_date"])).days
            if not rules:
                print(f"  {row['order_id']} {row['product_id']} 签收 {signed:>3} 天 → 无规则（E02 场景）")
            else:
                marks = "、".join(
                    f"{rid} {'窗口内' if signed <= days_by_rule[rid] else '窗口外'}" for rid in rules)
                print(f"  {row['order_id']} {row['product_id']} 签收 {signed:>3} 天 → {marks}")

    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
