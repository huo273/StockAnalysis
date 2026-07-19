#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""根据关键字从“上市公司.csv”查询匹配公司的完整信息。

默认案例为关键字“银行”，默认在“股票简称”和“行业”两列中进行不区分
大小写的字面匹配，并展示匹配行的全部详细字段。脚本只读取本地 CSV，
不访问 AkShare 网络接口。

示例：
    python 04_根据关键字查询公司信息.py
    python 04_根据关键字查询公司信息.py --keyword 银行
    python 04_根据关键字查询公司信息.py --keyword 银行 --all-columns
    python 04_根据关键字查询公司信息.py --output 银行_公司信息.csv
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Any

import pandas as pd


SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_INPUT = SCRIPT_DIR / "上市公司.csv"
DEFAULT_SEARCH_COLUMNS = ["股票简称", "行业"]
CHINESE_ILLEGAL_MARKERS = ("失败", "错误", "异常", "超时")
ENGLISH_ILLEGAL_PATTERN = re.compile(
    r"\b(?:error|failed|failure|timeout)\b", re.IGNORECASE
)


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(description="按照关键字查询公司的完整信息。")
    parser.add_argument("--keyword", default="银行", help="查询关键字，默认案例：银行")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="数据源 CSV")
    parser.add_argument(
        "--columns",
        default=",".join(DEFAULT_SEARCH_COLUMNS),
        help="逗号分隔的搜索列，默认：股票简称,行业",
    )
    parser.add_argument(
        "--all-columns", action="store_true", help="在 CSV 的所有字段中搜索"
    )
    parser.add_argument(
        "--output", type=Path, default=None, help="可选：把查询结果另存为 CSV"
    )
    parser.add_argument(
        "--overwrite", action="store_true", help="允许覆盖已经存在的输出文件"
    )
    args = parser.parse_args()

    args.keyword = args.keyword.strip()
    if not args.keyword:
        parser.error("--keyword 不能为空")
    args.columns = [column.strip() for column in args.columns.split(",") if column.strip()]
    if not args.all_columns and not args.columns:
        parser.error("--columns 至少需要一个字段")
    args.input = args.input.expanduser().resolve()
    if args.output is not None:
        args.output = args.output.expanduser().resolve()
        if args.output == args.input:
            parser.error("输出文件不能与输入文件相同")
    return args


def normalize_code(value: Any) -> str:
    """将证券代码规范为六位字符串。"""
    text = str(value).strip()
    if text.endswith(".0"):
        text = text[:-2]
    return text.zfill(6) if text.isdigit() else text


def contains_illegal_marker(value: Any) -> bool:
    """识别查询结果中的失败或错误标记。"""
    text = str(value).strip()
    return any(marker in text for marker in CHINESE_ILLEGAL_MARKERS) or bool(
        ENGLISH_ILLEGAL_PATTERN.search(text)
    )


def atomic_write_csv(frame: pd.DataFrame, target: Path) -> None:
    """原子写入可选查询结果。"""
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.tmp")
    frame.to_csv(temporary, index=False, encoding="utf-8-sig")
    temporary.replace(target)


def query_by_keyword(
    path: Path,
    keyword: str,
    requested_columns: list[str],
    *,
    all_columns: bool,
) -> tuple[pd.DataFrame, list[str]]:
    """执行字面关键字匹配，并返回匹配公司的全部字段。"""
    if not path.exists():
        raise FileNotFoundError(f"数据文件不存在：{path}")
    frame = pd.read_csv(
        path, dtype={"股票代码": "string"}, encoding="utf-8-sig", keep_default_na=False
    )
    if "股票代码" not in frame.columns:
        raise RuntimeError("CSV 缺少“股票代码”列")
    frame["股票代码"] = frame["股票代码"].map(normalize_code)

    search_columns = list(frame.columns) if all_columns else requested_columns
    missing_columns = set(search_columns).difference(frame.columns)
    if missing_columns:
        raise RuntimeError(f"CSV 缺少搜索字段：{sorted(missing_columns)}")

    mask = pd.Series(False, index=frame.index)
    literal_keyword = re.escape(keyword)
    for column in search_columns:
        mask |= frame[column].astype(str).str.contains(
            literal_keyword, case=False, regex=True, na=False
        )
    result = frame[mask].copy()
    if result.empty:
        raise LookupError(
            f"在 {', '.join(search_columns)} 中没有找到关键字“{keyword}”"
        )

    illegal_rows: list[str] = []
    for _, row in result.iterrows():
        illegal_columns = [
            column for column, value in row.items() if contains_illegal_marker(value)
        ]
        if illegal_columns:
            illegal_rows.append(
                f"{row.get('股票代码', '')}({','.join(illegal_columns)})"
            )
    if illegal_rows:
        raise RuntimeError(
            "匹配结果仍含非法失败标记："
            + "、".join(illegal_rows[:10])
            + "；请先运行 02_查询并补充缺失数据.py"
        )

    result = result.sort_values("股票代码", kind="stable").reset_index(drop=True)
    return result, search_columns


def main() -> int:
    """程序入口。"""
    args = parse_args()
    try:
        result, search_columns = query_by_keyword(
            args.input,
            args.keyword,
            args.columns,
            all_columns=args.all_columns,
        )
        print(
            f"查询成功：关键字“{args.keyword}”，搜索字段："
            f"{', '.join(search_columns)}，共 {len(result)} 家公司"
        )
        print("=" * 100)
        with pd.option_context(
            "display.max_columns", None,
            "display.max_rows", None,
            "display.width", 240,
            "display.max_colwidth", 50,
        ):
            print(result.to_string(index=False))

        if args.output is not None:
            if args.output.exists() and not args.overwrite:
                raise FileExistsError(
                    f"输出文件已存在：{args.output}；请更换路径或传入 --overwrite"
                )
            atomic_write_csv(result, args.output)
            print(f"查询结果已保存：{args.output}")
    except (FileNotFoundError, FileExistsError, LookupError, RuntimeError) as error:
        print(f"查询失败：{error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
