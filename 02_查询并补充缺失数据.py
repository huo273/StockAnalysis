#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""检查并修复“上市公司.csv”中的缺失、失败和非法数据。

处理规则：
1. 通过 AkShare 当前 A 股清单找出 CSV 中完全缺失的上市公司；
2. 找出包含“失败/错误/异常/超时”等非法标记或关键字段为空的行；
3. 逐家公司重新查询详情，支持重试、限速和断点续传；
4. 只有全部问题都修复且全表验收通过，才备份并原子替换正式 CSV；
5. 仍有任何未解决记录时，原 CSV 保持不变。

默认输入和输出均为脚本同目录的“上市公司.csv”。本脚本会修改数据文件，
运行前请确认输入文件正确。本次交付只生成脚本，不会实际执行。
"""

from __future__ import annotations

import argparse
import logging
import random
import re
import shutil
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import akshare as ak
import pandas as pd


SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_INPUT = SCRIPT_DIR / "上市公司.csv"
DEFAULT_CHECKPOINT = SCRIPT_DIR / "上市公司_补充断点.csv"
DEFAULT_UNRESOLVED = SCRIPT_DIR / "上市公司_未解决记录.csv"

OUTPUT_COLUMNS = [
    "股票代码",
    "股票简称",
    "交易所",
    "板块",
    "总股本",
    "流通股",
    "行业",
    "总市值",
    "流通市值",
    "上市时间",
    "最新",
    "采集时间",
]

REQUIRED_VALUE_COLUMNS = [
    "股票代码",
    "股票简称",
    "交易所",
    "板块",
    "总股本",
    "流通股",
    "行业",
    "总市值",
    "流通市值",
    "上市时间",
]

CHINESE_ILLEGAL_MARKERS = ("失败", "错误", "异常", "超时")
ENGLISH_ILLEGAL_PATTERN = re.compile(
    r"\b(?:error|failed|failure|timeout)\b", re.IGNORECASE
)
BLANK_MARKERS = {"", "-", "--", "nan", "none", "null", "nat"}


def parse_args() -> argparse.Namespace:
    """解析命令行参数并校验路径和数值。"""
    parser = argparse.ArgumentParser(
        description="修复上市公司 CSV 中的缺失、失败和非法数据。"
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="输入 CSV")
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="输出 CSV；默认原位修复输入文件并先创建备份",
    )
    parser.add_argument(
        "--checkpoint", type=Path, default=DEFAULT_CHECKPOINT, help="补充断点文件"
    )
    parser.add_argument(
        "--unresolved",
        type=Path,
        default=DEFAULT_UNRESOLVED,
        help="未解决记录文件",
    )
    parser.add_argument("--sleep", type=float, default=0.50, help="请求间隔秒数")
    parser.add_argument("--timeout", type=float, default=15.0, help="请求超时秒数")
    parser.add_argument("--retries", type=int, default=5, help="单家公司最大尝试次数")
    parser.add_argument(
        "--checkpoint-every", type=int, default=20, help="每成功多少家公司保存断点"
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="输出路径不是输入路径时，允许覆盖已经存在的输出文件",
    )
    args = parser.parse_args()

    if args.sleep < 0:
        parser.error("--sleep 不能为负数")
    if args.timeout <= 0:
        parser.error("--timeout 必须大于 0")
    if args.retries < 1:
        parser.error("--retries 必须至少为 1")
    if args.checkpoint_every < 1:
        parser.error("--checkpoint-every 必须至少为 1")

    args.input = args.input.expanduser().resolve()
    args.output = (args.output or args.input).expanduser().resolve()
    args.checkpoint = args.checkpoint.expanduser().resolve()
    args.unresolved = args.unresolved.expanduser().resolve()
    if len({args.output, args.checkpoint, args.unresolved}) != 3:
        parser.error("输出、断点和未解决记录必须使用不同路径")
    return args


def normalize_code(value: Any) -> str:
    """将证券代码统一为六位字符串。"""
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    text = str(value).strip()
    if text.endswith(".0"):
        text = text[:-2]
    return text.zfill(6) if text.isdigit() else text


def normalize_listing_date(value: Any) -> str:
    """将 YYYYMMDD 等日期表示统一为 YYYY-MM-DD。"""
    if is_blank(value):
        return ""
    text = str(value).strip()
    if text.endswith(".0"):
        text = text[:-2]
    digits = "".join(character for character in text if character.isdigit())
    if len(digits) == 8:
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:]}"
    return text


def clean_value(value: Any) -> Any:
    """把 pandas 空值和时间对象转换成适合 CSV 的值。"""
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    if isinstance(value, (pd.Timestamp, datetime)):
        return value.isoformat(sep=" ", timespec="seconds")
    return value


def is_blank(value: Any) -> bool:
    """判断关键字段是否为空或仅含常见空值占位符。"""
    if value is None:
        return True
    try:
        if pd.isna(value):
            return True
    except (TypeError, ValueError):
        pass
    return str(value).strip().lower() in BLANK_MARKERS


def contains_illegal_marker(value: Any) -> bool:
    """判断值中是否含有明确的失败或错误标记。"""
    if value is None:
        return False
    text = str(value).strip()
    return any(marker in text for marker in CHINESE_ILLEGAL_MARKERS) or bool(
        ENGLISH_ILLEGAL_PATTERN.search(text)
    )


def exchange_and_board(code: str) -> tuple[str, str]:
    """根据六位证券代码判断交易所和常见板块。"""
    if code.startswith(("688", "689")):
        return "上海证券交易所", "科创板"
    if code.startswith(("600", "601", "603", "605")):
        return "上海证券交易所", "沪市主板"
    if code.startswith(("300", "301")):
        return "深圳证券交易所", "创业板"
    if code.startswith(("000", "001", "002", "003")):
        return "深圳证券交易所", "深市主板"
    if code.startswith(("4", "8", "9")):
        return "北京证券交易所", "北交所"
    if code.startswith("6"):
        return "上海证券交易所", "其他 A 股"
    return "深圳证券交易所", "其他 A 股"


def row_problem_reasons(row: dict[str, Any]) -> list[str]:
    """返回一行数据中所有需要修复的问题。"""
    reasons: list[str] = []
    for column, value in row.items():
        if contains_illegal_marker(value):
            reasons.append(f"{column} 含非法失败标记")
    for column in REQUIRED_VALUE_COLUMNS:
        if is_blank(row.get(column)):
            reasons.append(f"{column} 为空")
    code = normalize_code(row.get("股票代码"))
    if not re.fullmatch(r"\d{6}", code):
        reasons.append("股票代码不是六位数字")
    return sorted(set(reasons))


def atomic_write_csv(frame: pd.DataFrame, target: Path) -> None:
    """先写临时文件再替换目标文件。"""
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.tmp")
    frame.to_csv(temporary, index=False, encoding="utf-8-sig")
    temporary.replace(target)


def ordered_frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    """按照固定列和股票代码生成规范化结果。"""
    frame = pd.DataFrame(rows)
    for column in OUTPUT_COLUMNS:
        if column not in frame.columns:
            frame[column] = ""
    frame = frame.loc[:, OUTPUT_COLUMNS]
    frame["股票代码"] = frame["股票代码"].map(normalize_code)
    return frame.sort_values("股票代码", kind="stable").reset_index(drop=True)


def load_existing_csv(path: Path) -> dict[str, dict[str, Any]]:
    """读取现有 CSV；重复代码保留最后一条，最终验收会保证唯一。"""
    if not path.exists():
        raise FileNotFoundError(f"输入文件不存在：{path}")
    frame = pd.read_csv(
        path, dtype={"股票代码": "string"}, encoding="utf-8-sig", keep_default_na=False
    )
    if "股票代码" not in frame.columns:
        raise RuntimeError("输入 CSV 缺少“股票代码”列")
    for column in OUTPUT_COLUMNS:
        if column not in frame.columns:
            frame[column] = ""
    frame["股票代码"] = frame["股票代码"].map(normalize_code)
    frame = frame.drop_duplicates(subset=["股票代码"], keep="last")
    return {
        row["股票代码"]: row
        for row in frame.loc[:, OUTPUT_COLUMNS].to_dict(orient="records")
    }


def load_current_company_list() -> pd.DataFrame:
    """从 AkShare 获取当前沪深京 A 股代码和简称。"""
    companies = ak.stock_info_a_code_name()
    missing = {"code", "name"}.difference(companies.columns)
    if missing:
        raise RuntimeError(f"上市公司清单缺少字段：{sorted(missing)}")
    result = companies.loc[:, ["code", "name"]].copy()
    result["code"] = result["code"].map(normalize_code)
    result["name"] = result["name"].astype(str).str.strip()
    result = result[result["code"].str.fullmatch(r"\d{6}", na=False)]
    result = result.drop_duplicates(subset=["code"], keep="last")
    result = result.sort_values("code", kind="stable").reset_index(drop=True)
    if result.empty:
        raise RuntimeError("AkShare 返回的上市公司清单为空")
    return result


def fetch_company_detail(
    code: str,
    fallback_name: str,
    *,
    timeout: float,
    retries: int,
) -> dict[str, Any]:
    """重新获取一家公司的详情；结果必须通过行级严格校验。"""
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            detail_frame = ak.stock_individual_info_em(symbol=code, timeout=timeout)
            missing = {"item", "value"}.difference(detail_frame.columns)
            if missing:
                raise RuntimeError(f"详情结果缺少字段：{sorted(missing)}")
            if detail_frame.empty:
                raise RuntimeError("详情结果为空")

            details = {
                str(item).strip(): clean_value(value)
                for item, value in detail_frame.loc[:, ["item", "value"]].itertuples(
                    index=False, name=None
                )
                if str(item).strip()
            }
            exchange, board = exchange_and_board(code)
            row = {
                "股票代码": code,
                "股票简称": details.get("股票简称") or fallback_name,
                "交易所": exchange,
                "板块": board,
                "总股本": details.get("总股本", ""),
                "流通股": details.get("流通股", ""),
                "行业": details.get("行业", ""),
                "总市值": details.get("总市值", ""),
                "流通市值": details.get("流通市值", ""),
                "上市时间": normalize_listing_date(details.get("上市时间")),
                "最新": details.get("最新", ""),
                "采集时间": datetime.now().astimezone().isoformat(
                    sep=" ", timespec="seconds"
                ),
            }
            problems = row_problem_reasons(row)
            if problems:
                raise RuntimeError("；".join(problems))
            return row
        except Exception as error:
            last_error = error
            if attempt < retries:
                wait_seconds = min(2**attempt, 12) + random.uniform(0.1, 0.8)
                logging.warning(
                    "%s %s 第 %d/%d 次修复失败：%s；%.1f 秒后重试",
                    code,
                    fallback_name,
                    attempt,
                    retries,
                    error,
                    wait_seconds,
                )
                time.sleep(wait_seconds)
    assert last_error is not None
    raise RuntimeError(str(last_error)) from last_error


def load_checkpoint(path: Path, valid_codes: set[str]) -> dict[str, dict[str, Any]]:
    """读取已经成功且仍然有效的修复断点。"""
    if not path.exists():
        return {}
    frame = pd.read_csv(
        path, dtype={"股票代码": "string"}, encoding="utf-8-sig", keep_default_na=False
    )
    if "股票代码" not in frame.columns:
        raise RuntimeError(f"断点文件缺少“股票代码”列：{path}")
    for column in OUTPUT_COLUMNS:
        if column not in frame.columns:
            frame[column] = ""
    frame["股票代码"] = frame["股票代码"].map(normalize_code)
    repairs: dict[str, dict[str, Any]] = {}
    for row in frame.loc[:, OUTPUT_COLUMNS].to_dict(orient="records"):
        code = row["股票代码"]
        if code in valid_codes and not row_problem_reasons(row):
            repairs[code] = row
    logging.info("从补充断点载入 %d 条有效记录", len(repairs))
    return repairs


def save_checkpoint(repairs: dict[str, dict[str, Any]], path: Path) -> None:
    """保存所有已经成功修复的记录。"""
    if repairs:
        atomic_write_csv(ordered_frame(list(repairs.values())), path)


def validate_final(frame: pd.DataFrame, expected_codes: set[str]) -> None:
    """严格验收最终表，任何问题都会阻止正式文件替换。"""
    missing_columns = set(OUTPUT_COLUMNS).difference(frame.columns)
    if missing_columns:
        raise RuntimeError(f"最终结果缺少字段：{sorted(missing_columns)}")
    codes = frame["股票代码"].map(normalize_code)
    if codes.duplicated().any():
        raise RuntimeError("最终结果存在重复股票代码")
    actual_codes = set(codes)
    missing_codes = expected_codes.difference(actual_codes)
    extra_codes = actual_codes.difference(expected_codes)
    if missing_codes or extra_codes:
        raise RuntimeError(
            f"最终代码范围不一致：缺少 {len(missing_codes)} 个，多出 {len(extra_codes)} 个"
        )

    problems: list[str] = []
    for row in frame.loc[:, OUTPUT_COLUMNS].to_dict(orient="records"):
        reasons = row_problem_reasons(row)
        if reasons:
            problems.append(f"{row.get('股票代码', '')}: {'；'.join(reasons)}")
    if problems:
        preview = " | ".join(problems[:10])
        raise RuntimeError(f"最终结果仍有 {len(problems)} 条非法记录：{preview}")


def create_backup(path: Path) -> Path | None:
    """为即将被替换的文件创建带时间戳的同目录备份。"""
    if not path.exists():
        return None
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = path.with_name(f"{path.stem}_备份_{stamp}{path.suffix}")
    shutil.copy2(path, backup)
    return backup


def repair_csv(args: argparse.Namespace) -> tuple[pd.DataFrame, Path | None]:
    """执行检测、修复、验收、备份和最终写入。"""
    if args.output != args.input and args.output.exists() and not args.overwrite:
        raise FileExistsError(
            f"输出文件已存在：{args.output}；请改用其他路径或显式传入 --overwrite"
        )

    existing = load_existing_csv(args.input)
    companies = load_current_company_list()
    expected_codes = set(companies["code"])
    names = dict(companies.loc[:, ["code", "name"]].itertuples(index=False, name=None))

    repairs = load_checkpoint(args.checkpoint, expected_codes)
    existing.update(repairs)
    stale_codes = set(existing).difference(expected_codes)
    if stale_codes:
        logging.info("发现 %d 个不在当前上市清单中的历史代码，最终结果将不保留", len(stale_codes))

    targets: list[tuple[str, str, str]] = []
    for code in sorted(expected_codes):
        row = existing.get(code)
        if row is None:
            targets.append((code, names[code], "CSV 中缺少该上市公司"))
            continue
        reasons = row_problem_reasons(row)
        if reasons:
            targets.append((code, names[code], "；".join(reasons)))

    logging.info(
        "当前上市公司 %d 家；已有有效记录 %d 家；本次需要补充 %d 家",
        len(expected_codes),
        len(expected_codes) - len(targets),
        len(targets),
    )

    unresolved: list[dict[str, Any]] = []
    successes_since_checkpoint = 0
    try:
        for position, (code, name, original_reason) in enumerate(targets, start=1):
            try:
                row = fetch_company_detail(
                    code, name, timeout=args.timeout, retries=args.retries
                )
                repairs[code] = row
                existing[code] = row
                successes_since_checkpoint += 1
            except Exception as error:
                unresolved.append(
                    {
                        "股票代码": code,
                        "股票简称": name,
                        "原问题": original_reason,
                        "本次错误": str(error),
                        "记录时间": datetime.now().astimezone().isoformat(
                            sep=" ", timespec="seconds"
                        ),
                    }
                )
                logging.error("%s %s 未能修复：%s", code, name, error)

            if successes_since_checkpoint >= args.checkpoint_every:
                save_checkpoint(repairs, args.checkpoint)
                logging.info("已保存补充断点：本次进度 %d/%d", position, len(targets))
                successes_since_checkpoint = 0
            if args.sleep:
                time.sleep(args.sleep)
    except KeyboardInterrupt:
        save_checkpoint(repairs, args.checkpoint)
        logging.warning("中断前的成功修复已保存到：%s", args.checkpoint)
        raise

    save_checkpoint(repairs, args.checkpoint)
    if unresolved:
        atomic_write_csv(pd.DataFrame(unresolved), args.unresolved)
        raise RuntimeError(
            f"仍有 {len(unresolved)} 条记录未解决；原 CSV 未修改。详见：{args.unresolved}"
        )

    final_rows = [existing[code] for code in sorted(expected_codes)]
    final_frame = ordered_frame(final_rows)
    validate_final(final_frame, expected_codes)

    backup = create_backup(args.output)
    atomic_write_csv(final_frame, args.output)
    if args.checkpoint.exists():
        args.checkpoint.unlink()
    if args.unresolved.exists():
        args.unresolved.unlink()
    return final_frame, backup


def main() -> int:
    """程序入口。"""
    args = parse_args()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%H:%M:%S",
    )
    try:
        result, backup = repair_csv(args)
    except (FileNotFoundError, FileExistsError, RuntimeError) as error:
        logging.error("%s", error)
        return 1
    except KeyboardInterrupt:
        logging.warning("用户中断；正式 CSV 未被替换")
        return 130

    logging.info("严格验收通过：%d 家公司，正式文件：%s", len(result), args.output)
    if backup:
        logging.info("原文件备份：%s", backup)
    logging.info("最终 CSV 不含失败标记、关键字段空值、重复代码或缺失公司")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
