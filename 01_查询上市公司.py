#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""使用 AkShare 获取沪深京 A 股上市公司详细信息并导出 CSV。

数据范围：
1. stock_info_a_code_name() 返回的上海、深圳、北京证券交易所 A 股；
2. 不包含 B 股、H 股、基金、债券和已退市证券；
3. 每家公司通过 stock_individual_info_em() 获取详细资料。

默认输出到脚本同目录的“上市公司.csv”。为避免误覆盖已有成果，目标文件
存在时程序会退出；确需覆盖时必须显式传入 --overwrite。

注意：全量公司需要逐只请求，运行时间较长。程序提供限速、重试和断点文件，
中断后直接再次运行即可从“上市公司_断点.csv”继续。
"""

from __future__ import annotations

import argparse
import logging
import random
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import akshare as ak
import pandas as pd


SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT = SCRIPT_DIR / "上市公司.csv"
DEFAULT_CHECKPOINT = SCRIPT_DIR / "上市公司_断点.csv"
DEFAULT_FAILURES = SCRIPT_DIR / "上市公司_失败列表.csv"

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


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(
        description="获取沪深京 A 股上市公司详细信息并导出为 UTF-8 BOM CSV。"
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"最终 CSV 路径，默认：{DEFAULT_OUTPUT.name}",
    )
    parser.add_argument(
        "--checkpoint",
        type=Path,
        default=DEFAULT_CHECKPOINT,
        help=f"断点 CSV 路径，默认：{DEFAULT_CHECKPOINT.name}",
    )
    parser.add_argument(
        "--failures",
        type=Path,
        default=DEFAULT_FAILURES,
        help=f"失败列表路径，默认：{DEFAULT_FAILURES.name}",
    )
    parser.add_argument(
        "--sleep",
        type=float,
        default=0.30,
        help="每家公司请求后的间隔秒数，默认 0.30；不建议设置为 0。",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=12.0,
        help="单次 HTTP 请求超时秒数，默认 12。",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=3,
        help="单家公司失败后的最大尝试次数，默认 3。",
    )
    parser.add_argument(
        "--checkpoint-every",
        type=int,
        default=50,
        help="每成功获取多少家公司写一次断点，默认 50。",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="允许覆盖已存在的最终 CSV；默认禁止覆盖。",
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

    args.output = args.output.expanduser().resolve()
    args.checkpoint = args.checkpoint.expanduser().resolve()
    args.failures = args.failures.expanduser().resolve()
    if len({args.output, args.checkpoint, args.failures}) != 3:
        parser.error("--output、--checkpoint 和 --failures 必须使用不同路径")
    return args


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


def normalize_code(value: Any) -> str:
    """将代码统一为六位字符串，避免丢失深圳股票前导零。"""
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
    return text.zfill(6)


def normalize_listing_date(value: Any) -> str:
    """将 AkShare 返回的 YYYYMMDD 日期标准化为 YYYY-MM-DD。"""
    if value is None or (not isinstance(value, (list, dict)) and pd.isna(value)):
        return ""
    text = str(value).strip()
    if text.endswith(".0"):
        text = text[:-2]
    digits = "".join(character for character in text if character.isdigit())
    if len(digits) == 8:
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:]}"
    return text


def clean_value(value: Any) -> Any:
    """把 pandas 空值和时间对象转换为适合 CSV 的值。"""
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


def load_company_list() -> pd.DataFrame:
    """获取沪深京 A 股代码和简称，并完成字段及重复值校验。"""
    companies = ak.stock_info_a_code_name()
    required = {"code", "name"}
    missing = required.difference(companies.columns)
    if missing:
        raise RuntimeError(f"上市公司列表缺少字段：{sorted(missing)}")

    result = companies.loc[:, ["code", "name"]].copy()
    result["code"] = result["code"].map(normalize_code)
    result["name"] = result["name"].astype(str).str.strip()
    result = result[result["code"].str.fullmatch(r"\d{6}", na=False)]
    result = result.drop_duplicates(subset=["code"], keep="last")
    result = result.sort_values("code", kind="stable").reset_index(drop=True)
    if result.empty:
        raise RuntimeError("AkShare 返回的上市公司列表为空")
    return result


def fetch_company_detail(
    code: str,
    fallback_name: str,
    *,
    timeout: float,
    retries: int,
) -> dict[str, Any]:
    """获取一家公司的详情；失败时使用递增等待进行重试。"""
    last_error: Exception | None = None

    for attempt in range(1, retries + 1):
        try:
            detail_frame = ak.stock_individual_info_em(symbol=code, timeout=timeout)
            required = {"item", "value"}
            missing = required.difference(detail_frame.columns)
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
            return {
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
        except Exception as error:
            last_error = error
            if attempt < retries:
                wait_seconds = min(2**attempt, 8) + random.uniform(0.1, 0.6)
                logging.warning(
                    "%s %s 第 %d/%d 次请求失败：%s；%.1f 秒后重试",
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


def atomic_write_csv(frame: pd.DataFrame, target: Path) -> None:
    """先写临时文件再替换目标，避免中断时留下半个 CSV。"""
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.tmp")
    frame.to_csv(temporary, index=False, encoding="utf-8-sig")
    temporary.replace(target)


def load_checkpoint(checkpoint: Path, valid_codes: set[str]) -> list[dict[str, Any]]:
    """读取断点数据，只保留本次公司列表仍然存在的证券代码。"""
    if not checkpoint.exists():
        return []

    frame = pd.read_csv(checkpoint, dtype={"股票代码": str}, encoding="utf-8-sig")
    if "股票代码" not in frame.columns:
        raise RuntimeError(f"断点文件缺少“股票代码”列：{checkpoint}")

    frame["股票代码"] = frame["股票代码"].map(normalize_code)
    frame = frame[frame["股票代码"].isin(valid_codes)]
    frame = frame.drop_duplicates(subset=["股票代码"], keep="last")
    logging.info("从断点载入 %d 家公司：%s", len(frame), checkpoint)
    return frame.to_dict(orient="records")


def ordered_frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    """按固定字段顺序创建结果表，并按股票代码排序。"""
    frame = pd.DataFrame(rows)
    for column in OUTPUT_COLUMNS:
        if column not in frame.columns:
            frame[column] = ""
    frame = frame.loc[:, OUTPUT_COLUMNS]
    frame["股票代码"] = frame["股票代码"].map(normalize_code)
    return frame.sort_values("股票代码", kind="stable").reset_index(drop=True)


def collect_all_companies(args: argparse.Namespace) -> pd.DataFrame:
    """执行全量采集；存在失败公司时保留断点并拒绝生成最终文件。"""
    if args.output.exists() and not args.overwrite:
        raise FileExistsError(
            f"目标文件已存在：{args.output}。为保护已有数据，请改用 --output，"
            "或确认后显式传入 --overwrite。"
        )

    companies = load_company_list()
    valid_codes = set(companies["code"])
    rows = load_checkpoint(args.checkpoint, valid_codes)
    completed_codes = {normalize_code(row["股票代码"]) for row in rows}
    pending = companies[~companies["code"].isin(completed_codes)].reset_index(drop=True)

    logging.info(
        "上市公司总数：%d；断点已完成：%d；本次待获取：%d",
        len(companies),
        len(completed_codes),
        len(pending),
    )

    failures: list[dict[str, Any]] = []
    successes_since_checkpoint = 0

    try:
        for position, company in enumerate(pending.itertuples(index=False), start=1):
            code = normalize_code(company.code)
            name = str(company.name)
            try:
                rows.append(
                    fetch_company_detail(
                        code,
                        name,
                        timeout=args.timeout,
                        retries=args.retries,
                    )
                )
                completed_codes.add(code)
                successes_since_checkpoint += 1
            except Exception as error:
                failures.append(
                    {
                        "股票代码": code,
                        "股票简称": name,
                        "错误": str(error),
                        "记录时间": datetime.now().astimezone().isoformat(
                            sep=" ", timespec="seconds"
                        ),
                    }
                )
                logging.error("%s %s 获取失败：%s", code, name, error)

            if successes_since_checkpoint >= args.checkpoint_every:
                checkpoint_frame = ordered_frame(rows)
                atomic_write_csv(checkpoint_frame, args.checkpoint)
                logging.info(
                    "已保存断点：%d/%d（本次进度 %d/%d）",
                    len(checkpoint_frame),
                    len(companies),
                    position,
                    len(pending),
                )
                successes_since_checkpoint = 0

            if args.sleep:
                time.sleep(args.sleep)
    except KeyboardInterrupt:
        atomic_write_csv(ordered_frame(rows), args.checkpoint)
        logging.warning("中断前的进度已保存到：%s", args.checkpoint)
        raise

    result = ordered_frame(rows)
    atomic_write_csv(result, args.checkpoint)

    if failures:
        failure_frame = pd.DataFrame(failures)
        atomic_write_csv(failure_frame, args.failures)
        raise RuntimeError(
            f"仍有 {len(failures)} 家公司失败，未生成最终文件。"
            f"失败列表：{args.failures}；再次运行可从断点继续。"
        )

    missing_codes = valid_codes.difference(result["股票代码"])
    if missing_codes:
        raise RuntimeError(
            f"结果缺少 {len(missing_codes)} 个代码，未生成最终文件；"
            f"请从断点继续：{args.checkpoint}"
        )

    return result


def main() -> int:
    """程序入口。"""
    args = parse_args()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%H:%M:%S",
    )

    try:
        result = collect_all_companies(args)
        atomic_write_csv(result, args.output)
        if args.checkpoint.exists():
            args.checkpoint.unlink()
    except (FileExistsError, RuntimeError) as error:
        logging.error("%s", error)
        return 1
    except KeyboardInterrupt:
        logging.warning("用户中断；已获取的数据会保存在断点文件中")
        return 130

    logging.info("完成：共导出 %d 家公司到 %s", len(result), args.output)
    logging.info("CSV 编码为 UTF-8 BOM；用 Excel 导入时请把股票代码列设为文本")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
