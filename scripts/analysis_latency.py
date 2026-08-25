#!/usr/bin/env python3
"""Analyze raw mc_rate_control timing timestamps stored in a PX4 ULog."""

import argparse
import math
import sys
from pathlib import Path

try:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from pyulog import ULog
except ImportError as exc:
    print(
        f"缺少 Python 依赖: {exc.name}\n"
        "请执行: python3 -m pip install numpy matplotlib pyulog",
        file=sys.stderr,
    )
    raise SystemExit(2) from exc


PERCENTILES = (50.0, 95.0, 99.0, 99.9)
REQUIRED_FIELDS = (
    "timestamp",
    "schedule_timestamp",
    "input_timestamp",
    "sample_timestamp",
    "sequence",
)


def nearest_rank(values: np.ndarray, percentile: float) -> int:
    """Return an observed percentile value using the nearest-rank definition."""
    rank = max(1, math.ceil(percentile * len(values) / 100.0))
    return int(np.partition(values, rank - 1)[rank - 1])


def print_metric(name: str, values: np.ndarray, excluded: int = 0) -> None:
    if values.size == 0:
        print(f"{name:<20} 无有效样本 (排除 {excluded})")
        return

    percentiles = [nearest_rank(values, percentile) for percentile in PERCENTILES]
    negative = int(np.count_nonzero(values < 0))
    print(
        f"{name:<20} n={values.size:<9d} "
        f"P50={percentiles[0]:>8d} us  "
        f"P95={percentiles[1]:>8d} us  "
        f"P99={percentiles[2]:>8d} us  "
        f"P99.9={percentiles[3]:>8d} us  "
        f"max={int(np.max(values)):>8d} us"
    )

    if excluded or negative:
        print(f"{'':20} 排除={excluded}, 负值={negative}")


def signed_timestamps(data: dict, field: str) -> np.ndarray:
    # PX4 boot-relative timestamps fit in int64; conversion before subtraction
    # prevents uint64 underflow from hiding genuine negative observations.
    return np.asarray(data[field], dtype=np.uint64).astype(np.int64)


def analyze_dataset(dataset) -> tuple[np.ndarray, np.ndarray]:
    data = dataset.data
    missing_fields = [field for field in REQUIRED_FIELDS if field not in data]

    if missing_fields:
        raise ValueError(f"topic 缺少字段: {', '.join(missing_fields)}")

    run = signed_timestamps(data, "timestamp")
    schedule = signed_timestamps(data, "schedule_timestamp")
    input_timestamp = signed_timestamps(data, "input_timestamp")
    sample = signed_timestamps(data, "sample_timestamp")
    sequence = np.asarray(data["sequence"], dtype=np.uint32)
    count = len(run)

    print(f"\nTopic: rate_ctrl_timing, instance={dataset.multi_id}")
    print(f"消息数: {count}")

    if count == 0:
        return np.array([], dtype=np.float64), np.array([], dtype=np.int64)

    if count > 1:
        duration_us = int(run[-1] - run[0])
        rate_hz = (count - 1) * 1_000_000.0 / duration_us if duration_us > 0 else float("nan")
        print(f"时间范围: {run[0]} .. {run[-1]} us")
        print(f"持续时间: {duration_us / 1_000_000.0:.3f} s, 平均消息率: {rate_hz:.3f} Hz")

        sequence_delta = (
            sequence[1:].astype(np.uint64) - sequence[:-1].astype(np.uint64)
        ) & np.uint64(0xFFFFFFFF)
        duplicate_count = int(np.count_nonzero(sequence_delta == 0))
        gap_mask = (sequence_delta > 1) & (sequence_delta < np.uint64(0x80000000))
        missing_messages = int(np.sum(sequence_delta[gap_mask] - 1, dtype=np.uint64))
        abnormal_order = int(np.count_nonzero(sequence_delta >= np.uint64(0x80000000)))
        print(
            "Sequence: "
            f"first={int(sequence[0])}, last={int(sequence[-1])}, "
            f"估计缺失={missing_messages}, 重复={duplicate_count}, 倒序异常={abnormal_order}"
        )
    else:
        print(f"Sequence: only={int(sequence[0])}")

    schedule_valid = schedule != 0
    input_valid = input_timestamp != 0
    sample_valid = sample != 0
    run_valid = run != 0

    print("\n延迟统计（nearest-rank，保留真实负值）:")
    print_metric(
        "wq_latency",
        run[schedule_valid & run_valid] - schedule[schedule_valid & run_valid],
        count - int(np.count_nonzero(schedule_valid & run_valid)),
    )
    print_metric(
        "uorb_to_run",
        run[input_valid & run_valid] - input_timestamp[input_valid & run_valid],
        count - int(np.count_nonzero(input_valid & run_valid)),
    )
    print_metric(
        "sample_to_run",
        run[sample_valid & run_valid] - sample[sample_valid & run_valid],
        count - int(np.count_nonzero(sample_valid & run_valid)),
    )

    if count > 1:
        print_metric("run_interval", np.diff(run))

    print("\n零时间戳:")
    print(
        f"timestamp={int(np.count_nonzero(run == 0))}, "
        f"schedule_timestamp={int(np.count_nonzero(schedule == 0))}, "
        f"input_timestamp={int(np.count_nonzero(input_timestamp == 0))}, "
        f"sample_timestamp={int(np.count_nonzero(sample == 0))}"
    )

    wq_valid = schedule_valid & run_valid
    wq_run = run[wq_valid]
    if wq_run.size == 0:
        return np.array([], dtype=np.float64), np.array([], dtype=np.int64)

    elapsed_s = (wq_run - wq_run[0]).astype(np.float64) / 1_000_000.0
    wq_latency_us = wq_run - schedule[wq_valid]
    return elapsed_s, wq_latency_us


def plot_wq_latency(series: list[tuple[int, np.ndarray, np.ndarray]], output: Path) -> None:
    """Plot WQ scheduling latency against elapsed log time."""
    fig, ax = plt.subplots(figsize=(12, 5.5), constrained_layout=True)

    for instance, elapsed_s, latency_us in series:
        label = f"instance {instance}" if len(series) > 1 else "wq latency"
        ax.plot(elapsed_s, latency_us, linewidth=0.7, label=label)

    ax.set_title("WQ Scheduling Latency over Time")
    ax.set_xlabel("Elapsed time (s)")
    ax.set_ylabel("WQ scheduling latency (us)")
    ax.grid(True, alpha=0.3)
    if len(series) > 1:
        ax.legend()

    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=160)
    plt.close(fig)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="分析 PX4 ULog 中的 rate_ctrl_timing 原始时间戳"
    )
    parser.add_argument("ulog", type=Path, help="输入的 .ulg 文件")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="曲线图输出路径（默认: <ULog文件名>_wq_latency.png）",
    )
    args = parser.parse_args()

    if not args.ulog.is_file():
        parser.error(f"文件不存在: {args.ulog}")

    try:
        ulog = ULog(str(args.ulog), ["rate_ctrl_timing"])
    except Exception as exc:  # pyulog exposes several parser exception types
        print(f"读取 ULog 失败: {exc}", file=sys.stderr)
        return 1

    datasets = [item for item in ulog.data_list if item.name == "rate_ctrl_timing"]

    if not datasets:
        print("ULog 中没有 rate_ctrl_timing topic", file=sys.stderr)
        return 1

    print(f"文件: {args.ulog}")

    dropouts = getattr(ulog, "dropouts", [])
    dropout_duration_ms = sum(getattr(item, "duration", 0) for item in dropouts)
    print(f"ULog dropout: count={len(dropouts)}, total_duration={dropout_duration_ms} ms")

    try:
        plot_series = []
        for dataset in sorted(datasets, key=lambda item: item.multi_id):
            elapsed_s, latency_us = analyze_dataset(dataset)
            if latency_us.size:
                plot_series.append((dataset.multi_id, elapsed_s, latency_us))
    except ValueError as exc:
        print(f"分析失败: {exc}", file=sys.stderr)
        return 1

    if not plot_series:
        print("没有有效的 WQ 调度延迟样本，未生成曲线图", file=sys.stderr)
        return 1

    output = args.output or args.ulog.with_name(f"{args.ulog.stem}_wq_latency.png")
    try:
        plot_wq_latency(plot_series, output)
    except OSError as exc:
        print(f"保存曲线图失败: {exc}", file=sys.stderr)
        return 1
    print(f"\nWQ 调度延迟曲线: {output}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
