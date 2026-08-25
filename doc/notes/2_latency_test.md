# PX4 Linux 调度延迟测试

比较下面三组配置：

| 章节 | 内核 | 调度策略 | CPU 亲和性 |
|---|---|---|---|
| 1 | PREEMPT_RT | SCHED_OTHER| 不绑核 |
| 2 | PREEMPT_RT | SCHED_FIFO | 不绑核 |
| 3 | PREEMPT_RT | SCHED_FIFO | 关键线程绑定 CPU1，压力绑定 CPU0 |

设置优先级
```cpp
// path
T113-PX4-Autopilot/platforms/common/include/px4_platform_common/px4_work_queue/WorkQueueManager.hpp
// 优先级设置为最高的 0
static constexpr wq_config_t rate_ctrl{"wq:rate_ctrl", 3150, 0}; 
// 调度策略设置为FIFO
int ret_setschedpolicy = pthread_attr_setschedpolicy(&attr, SCHED_FIFO);
```

## 0. 准备

确认 PREEMPT_RT 内核：

```bash
cat /sys/kernel/realtime
```

输出应为 `1`。

固定 CPU 频率策略，避免调频干扰结果：

```bash
for f in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do
    [ -e "$f" ] && echo performance > "$f"
done
```

找到 PX4 和关键 Work Queue 的线程 ID：

```bash
# 查找PX4 PID
PX4_PID=$(pidof px4)
echo "$PX4_PID"

# 获取所有线程
for tid in /proc/$PX4_PID/task/*; do
    tid=${tid##*/}
    printf "%-8s " "$tid"
    cat /proc/$PX4_PID/task/$tid/comm
done
```

获取 RATE 线程的 PID：
```bash
RATE_CTRL_TID=""

for tid_path in /proc/$PX4_PID/task/*; do
    tid=${tid_path##*/}
    comm=$(cat "$tid_path/comm")

    if [ "$comm" = "wq:rate_ctrl" ]; then
        RATE_CTRL_TID=$tid
        break
    fi
done

echo "$RATE_CTRL_TID"
```

查看 CPU affinity：
```bash
taskset -cp "$RATE_CTRL_TID"
```

查看实时调度策略：
```bash
chrt -p "$RATE_CTRL_TID"
```

如果还想看这个线程当前/最近在哪个 CPU 上运行，可以直接读 /proc：
```bash
cat /proc/$PX4_PID/task/$RATE_CTRL_TID/stat
```


## 1. 组合一：默认调度，不绑核

配置：

```text
PREEMPT_RT + SCHED_OTHER + CPU0/CPU1
```

设置关键 WQ 为默认调度，并允许它在两个 CPU 上运行：

```bash
chrt -o -p 0 "$RATE_CTRL_TID"
taskset -pc 0,1 "$RATE_CTRL_TID"
```

启动全机压力：

```bash
taskset -c 0,1 stress-ng \
    --cpu 2 --vm 1 --vm-bytes 24M --cache 1 --timer 2 \
    --timeout 10m --metrics-brief &
STRESS_PID=$!
```

然后运行你的调度延迟测试程序。独立测试程序也保持默认策略、不绑核：

```bash
/path/to/sched_latency_test
wait "$STRESS_PID"
```

验证时应看到 `SCHED_OTHER`，CPU affinity 为 `0,1`。

## 2. 组合二：FIFO，不绑核

配置：

```text
PREEMPT_RT + SCHED_FIFO + CPU0/CPU1
```

把关键 WQ 改成 FIFO 优先级 90，但仍允许它在两个 CPU 上运行：

```bash
chrt -f -p 90 "$RATE_CTRL_TID"
taskset -pc 0,1 "$RATE_CTRL_TID"
```

启动与组合一完全相同的全机压力：

```bash
taskset -c 0,1 stress-ng \
    --cpu 2 --vm 1 --vm-bytes 24M --cache 1 --timer 2 \
    --timeout 10m --metrics-brief &
STRESS_PID=$!
```

独立测试程序可直接用 `chrt` 以 FIFO 方式启动：

```bash
chrt -f 90 /path/to/sched_latency_test
wait "$STRESS_PID"
```

验证时应看到 `SCHED_FIFO`、优先级 `90`，CPU affinity 为 `0,1`。

## 3. 组合三：FIFO + CPU 亲和性

T113 是双核，先采用下面的分工：

```text
CPU0：stress-ng 和非关键任务
CPU1：关键 WQ / 调度延迟测试线程
```

把关键 WQ 设置为 FIFO 90，并绑定 CPU1：

```bash
chrt -f -p 90 "$RATE_CTRL_TID"
taskset -pc 1 "$RATE_CTRL_TID"
```

只在 CPU0 制造压力：

```bash
taskset -c 0 stress-ng \
    --cpu 2 --vm 1 --vm-bytes 24M --cache 1 --timer 2 \
    --timeout 10m --metrics-brief &
STRESS_PID=$!
```

独立测试程序使用 FIFO 90，并绑定 CPU1：

```bash
taskset -c 1 chrt -f 90 /path/to/sched_latency_test
wait "$STRESS_PID"
```

验证时应看到 `SCHED_FIFO`、优先级 `90`，CPU affinity 只包含 CPU1。

如果还要测试 IMU/SPI 中断亲和性，先从 `/proc/interrupts` 找到真实 IRQ，再把它绑定到 CPU1：

```bash
cat /proc/interrupts
echo 2 > /proc/irq/<IMU_IRQ>/smp_affinity
```

其中掩码 `1` 表示 CPU0，`2` 表示 CPU1。IRQ 亲和性属于额外变量，前三组比较完成后再单独测试。

# 4. 调度延迟测试

### 4.1 Linux 基础调度延迟

独立测试线程使用绝对时间周期唤醒：

```text
expected = 下一周期的绝对唤醒时间

clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, expected)

actual = clock_gettime(CLOCK_MONOTONIC)

latency = actual - expected

expected += period
```

测试时应注意：

* 使用 `CLOCK_MONOTONIC + TIMER_ABSTIME`，避免周期误差累积。
* 启动时调用 `mlockall(MCL_CURRENT | MCL_FUTURE)`，并提前分配数据缓冲区。
* 实时循环中不要 `printf`、写文件或动态分配内存。
* 可通过 `pthread_setschedparam()`、`pthread_setaffinity_np()`，或外部 `chrt`、`taskset` 设置优先级和 CPU 亲和性。
* 测试结束后统一分析 P99、P99.9、Max 以及超过周期 deadline 的次数。

### 4.2 PX4 `wq:rate_ctrl` 调度延迟

PX4 内部记录原始时间戳，并通过自定义 uORB topic 写入 ULog

记录：
```text
uint64 timestamp            mc_rate_control::Run() 入口时间
uint64 schedule_timestamp   实际调用 ScheduleNow() 前的时间
uint64 input_timestamp      vehicle_angular_velocity.timestamp
uint64 sample_timestamp     vehicle_angular_velocity.timestamp_sample
uint32 sequence             数据序号
```

所有系统时间统一使用：

```cpp
hrt_absolute_time()
```


后续通过离线脚本计算：
```text
WQ 调度延迟       = timestamp - schedule_timestamp
uORB→Run 延迟     = timestamp - input_timestamp
Sample→Run 延迟   = timestamp - sample_timestamp
控制周期抖动      = timestamp[n] - timestamp[n-1]
```


---
在QGC修改LOG参数：
修改`SDLOG_MODE=2`

启动logger：
```bash
logger start -f -t -b 200
logger status
logger stop
```

得到`.ulg`文件之后使用脚本分析：
```
./analysis_latency.py ***.ulg
```