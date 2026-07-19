#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""根据股票代码从“上市公司.csv”查询一家公司完整信息。

默认案例为股票代码 000001。默认只在终端显示；需要另存 CSV 时传入
--output。脚本只读取本地数据，不访问 AkShare 网络接口。

示例：
    python 03_根据股票代码查询公司信息.py
    python 03_根据股票代码查询公司信息.py --code 000001
    python 03_根据股票代码查询公司信息.py --code 000001 --output 000001_公司信息.csv
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Any

import pandas as pd


SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_INPUT = SCRIPT_DIR / "上市公司.csv"
CHINESE_ILLEGAL_MARKERS = ("失败", "错误", "异常", "超时")
ENGLISH_ILLEGAL_PATTERN = re.compile(
    r"\b(?:error|failed|failure|timeout)\b", re.IGNORECASE
)


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(description="按照六位股票代码查询公司完整信息。")
    parser.add_argument(
        "--code", default="000001", help="六位股票代码，默认案例：000001"
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="数据源 CSV")
    parser.add_argument(
        "--output", type=Path, default=None, help="可选：把查询结果另存为 CSV"
    )
    parser.add_argument(
        "--overwrite", action="store_true", help="允许覆盖已经存在的输出文件"
    )
    args = parser.parse_args()

    args.code = normalize_code(args.code)
    if not re.fullmatch(r"\d{6}", args.code):
        parser.error("--code 必须是六位数字，例如 000001")
    args.input = args.input.expanduser().resolve()
    if args.output is not None:
        args.output = args.output.expanduser().resolve()
        if args.output == args.input:
            parser.error("输出文件不能与输入文件相同")
    return args


def normalize_code(value: Any) -> str:
    """将数字或字符串代码规范为六位字符串。"""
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


def query_by_code(path: Path, code: str) -> pd.DataFrame:
    """读取 CSV 并返回指定代码的唯一完整记录。"""
    if not path.exists():
        raise FileNotFoundError(f"数据文件不存在：{path}")
    frame = pd.read_csv(
        path, dtype={"股票代码": "string"}, encoding="utf-8-sig", keep_default_na=False
    )
    if "股票代码" not in frame.columns:
        raise RuntimeError("CSV 缺少“股票代码”列")
    frame["股票代码"] = frame["股票代码"].map(normalize_code)
    result = frame[frame["股票代码"] == code].copy()
    if result.empty:
        raise LookupError(f"没有找到股票代码 {code}")
    if len(result) > 1:
        raise RuntimeError(f"股票代码 {code} 存在 {len(result)} 条重复记录")

    illegal_columns = [
        column
        for column, value in result.iloc[0].items()
        if contains_illegal_marker(value)
    ]
    if illegal_columns:
        raise RuntimeError(
            f"股票代码 {code} 的数据仍含非法失败标记：{', '.join(illegal_columns)}；"
            "请先运行 02_查询并补充缺失数据.py"
        )
    return result


def print_vertical(result: pd.DataFrame) -> None:
    """以适合单家公司阅读的纵向形式打印全部字段。"""
    row = result.iloc[0]
    width = max(len(str(column)) for column in result.columns)
    print(f"查询成功：股票代码 {row['股票代码']}")
    print("=" * 60)
    for column, value in row.items():
        print(f"{str(column):<{width}} : {value}")


def main() -> int:
    """程序入口。"""
    args = parse_args()
    try:
        result = query_by_code(args.input, args.code)
        print_vertical(result)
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
