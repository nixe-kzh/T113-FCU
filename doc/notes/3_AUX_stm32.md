# T113 STM32G0 AUX 

## 0. px4

| 目录 | 作用 |
|---|---|
| `src/modules/` | 飞控功能模块和算法，如姿态控制、角速度控制、位置控制、EKF2、Commander |
| `src/drivers/` | 传感器和执行器驱动，如 IMU、气压计、磁力计、PWM、DShot、GPS |
| `src/lib/` | 公共算法库，如控制器、矩阵运算、混控、参数、性能统计 |
| `msg/` | uORB 消息定义，即 PX4 模块之间交换的数据结构 |
| `platforms/` | 操作系统适配层，包括 Linux/POSIX、NuttX、QuRT |
| `boards/` | 具体飞控板的硬件配置，包括总线、引脚、驱动和编译选项 |
| `ROMFS/` | PX4 系统启动脚本、参数默认值和机型配置 |
| `posix-configs/` | Linux/POSIX 平台的启动配置，本项目 T113 的启动脚本在这里 |
| `cmake/` | PX4 编译系统 |
| `Tools/` | 编译、仿真、测试、日志处理等辅助工具 |

本项目增加 STM32G0 AUX 协处理器的根本原因不是 T113 算力不足，而是 T113 上的 PX4 运行在 Linux 用户态，无法可靠保证 DShot 所需的逐 bit 微秒和亚微秒级时序。

将电机控制值通过 UART 发送给 STM32G0，可以把系统拆分为：

```text
T113：控制算法、状态估计、控制分配
STM32G0：确定性的 DShot 波形生成和输出侧安全保护
```

这种架构接受约 1.04 ms 的串口整帧传输时间，换取 DShot 帧内波形不受 Linux 抢占、系统调用、中断和驱动抖动影响。对飞行关键的电机输出而言，可验证的硬件定时通常比依赖用户态线程“尽量准时”更可靠。


## 1. Why PX4 AUX Stm32G0 

官方 PX4 常见的硬件平台以 STM32 飞控 MCU 为主。PX4、实时操作系统、定时器和 DMA 都运行在同一个 MCU 上，因此可以直接由底层定时器驱动产生 PWM 或 DShot 波形。

增加 STM32G0 的原因: 

- T113 上的 PX4 处于 Linux **用户态**，而不是直接运行在能够完全控制定时器和中断的 MCU 裸机或 RTOS 环境中，不能沿用官方 STM32/NuttX 的定时器和 DMA DShot 后端。
- T113 负责 IMU 数据处理、状态估计、姿态/角速度控制和控制分配，另外增加一个 STM32G0 作为 AUX I/O 协处理器，接收 T113 通过串口发送的电机控制量，再由 STM32G0 产生 DShot 波形并输出到 ESC。

整体数据链路为：

```text
传感器
  ↓
T113 上的 PX4（Linux 用户态）
  ↓
姿态/角速度控制器
  ↓
control_allocator / mixer
  ↓ 4 路电机控制量
auxio 驱动
  ↓ UART，/dev/ttyS3，115200 baud
STM32G0 AUX 协处理器
  ↓ 硬件定时器/DMA 生成 DShot
ESC
  ↓
电机
```

这个 STM32G0 不是用来代替 PX4 控制算法的。飞行控制计算仍然在 T113 上完成；STM32G0 的职责是把数值形式的电机控制量转换成时序严格的物理波形。

## 2. 为什么不直接用 T113 生成 DShot

### 2.1 DShot ≠ PWM

普通电调 PWM 常用 50～400 Hz，脉宽一般在 1～2 ms 量级。即使软件更新时刻存在几十微秒抖动，硬件 PWM 外设仍可在写入寄存器后独立输出完整脉冲。

DShot 则是一种高速数字协议。每帧包含 16 bit：11 bit 油门值、1 bit 遥测请求和 4 bit 校验。不同速率对应的单 bit 时间如下：

| 模式 | 码率 | 单 bit 时间 | 16 bit 数据时间 |
| --- | ---: | ---: | ---: |
| DShot150 | 150 kbit/s | 6.67 μs | 106.7 μs |
| DShot300 | 300 kbit/s | 3.33 μs | 53.3 μs |
| DShot600 | 600 kbit/s | 1.67 μs | 26.7 μs |
| DShot1200 | 1.2 Mbit/s | 0.83 μs | 13.3 μs |

DShot 的 `0` 和 `1` 不是简单的高低电平，而是在相同 bit 周期内使用不同的高电平占空时间。
以 DShot600 为例，整个 bit 只有约 1.67 μs，区分 `0` 和 `1` 的高电平时间也处在亚微秒到约 1 微秒的量级。因此DShot 需要连续 16 个 bit 的每一次翻转都必须由稳定硬件时钟精确控制。

### 2.2 T113 的 CPU 性能高 ≠ Linux 用户态能精确控制引脚

T113 的 Cortex-A7 算力足够运行飞控算法，但 CPU 算得快和 GPIO 翻转是否准时是两件不同的事。
PX4 在 T113 上是 Linux 用户态进程，执行一次 GPIO 或外设操作需要经过用户态代码、系统调用或内存映射寄存器、内核调度以及具体的外设驱动路径。

用户态线程在任意时刻都可能因为以下原因暂停：

- 被更高优先级线程或中断处理线程抢占；
- 发生系统调用、页错误或调度器切换；
- UART、SPI、网络、存储等设备中断占用 CPU；
- 内核临界区、锁竞争和驱动执行造成不可预测的等待；
- 多核共享缓存、内存总线和外设总线竞争造成访问时间变化；
- CPU 动态调频、缓存未命中和 TLB 未命中引入额外抖动。

`SCHED_FIFO`、CPU 绑核和 PREEMPT_RT 可以显著降低调度延迟，但不能把普通用户态指令变成亚微秒级、逐边沿有硬截止期的波形发生器。PREEMPT_RT 改善的是任务多久能够得到 CPU，并不保证进程的每条寄存器写操作都在指定的几十纳秒或几百纳秒窗口内完成。

### 2.3  T113 板级输出 PWM

当前项目的 T113 板级 PWM 后端配置为 400 Hz，周期为 2.5 ms：

```cpp
pwm_write_sysfs(path, 2500000); // 400 Hz
```

相关实现位于：

- [`board_pwm_out.cpp`](../../T113-PX4-Autopilot/boards/px4/t113/src/board_pwm_out.cpp)
- [`board_pwm_out.h`](../../T113-PX4-Autopilot/boards/px4/t113/src/board_pwm_out.h)

该后端用于更新普通 PWM 周期和占空比，没有实现官方 STM32/NuttX 平台所具有的 `arch_dshot` 定时器、DMA buffer 和触发接口。
官方 STM32 后端并不是让 PX4 线程逐 bit 翻转 GPIO，而是先把 16 bit 数据编码成定时器比较值，再启动 DMA，由定时器和 DMA 在 CPU 不参与的情况下输出完整波形。

对应实现可见：
- [`dshot.c`](../../T113-PX4-Autopilot/platforms/nuttx/src/px4/stm/stm32_common/dshot/dshot.c)

因此，并不是 T113 SoC 从硬件原理上绝对不能产生 DShot。如果为 T113 编写专用内核驱动，确认其定时器/DMA能够按 DShot 要求连续更新比较寄存器，并完成引脚复用、缓存一致性和多通道同步，理论上也可以由 T113 硬件产生 DShot。当前项目没有这套经过验证的 Linux 内核级 DShot 后端，直接在 PX4 用户态实现 bit-banging 又不具备可靠的时序保证，所以采用独立 STM32G0 是更直接、风险更低的方案。

## 3. STM32G0 如何隔离 Linux 抖动

串口只传输“电机控制值”，不传输 DShot 的每一个高低电平边沿。STM32G0 收到一组控制值后，在本地完成 DShot 帧编码，并通过自己的硬件定时器和 DMA 输出。

这样会形成两个不同的时间尺度：

1. **控制量更新时间**：由 PX4 控制周期、Linux 调度和串口传输决定，允许存在有限的微秒或毫秒级延迟。
2. **DShot 帧内时序**：由 STM32G0 的硬件时钟、定时器和 DMA 决定，保持微秒/亚微秒级稳定，不受 T113 Linux 线程在帧发送期间是否被抢占影响。

也就是说，采用协处理器不能消除 T113 到 ESC 的全部端到端延迟，但可以把最敏感的“帧内脉宽精度”从 Linux 调度域中隔离出来。
Linux 抖动最多影响一组新油门值什么时候送达 STM32G0，不会在一帧 DShot 的第几个 bit 中间突然拉长脉冲。

STM32G0 还适合实现输出侧安全逻辑，例如串口超时后停止输出或进入预设安全状态。
这样即使 T113 用户态进程异常退出、Linux 卡顿或串口断开，协处理器也能够独立关闭电机。
具体超时阈值和失效输出必须在 STM32G0 固件中实现和验证，不能仅依赖 Linux 端检测。

## 4. 实现

T113 板级配置启用了自定义 `auxio` 驱动：

```text
CONFIG_DRIVERS_AUXIO=y
```

配置位置：[`default.px4board`](../../T113-PX4-Autopilot/boards/px4/t113/default.px4board)。

启动脚本在 `control_allocator` 之后启动该驱动：

```text
control_allocator start
auxio start
```

启动位置：[`px4_mc.config`](../../T113-PX4-Autopilot/posix-configs/t113/px4_mc.config)。

### 4.1 T113 到 STM32G0

`auxio` 是一个 PX4 `OutputModuleInterface`，通过 `MixingOutput` 取得控制分配后的电机输出。驱动打开：

```text
/dev/ttyS3
115200 baud
8N1 raw mode
```

每次更新发送一个 12 字节数据帧：

| 字节 | 内容 |
| --- | --- |
| 0～1 | 帧头 `0xAB 0xCD` |
| 2～9 | 4 路输出，每路为 16 bit 小端值 |
| 10～11 | 前面 8 个数据字节的 16 bit 累加校验和 |



混控器发布`actuator_motors`的uorb话题，位于 [`auxio.cpp`](../../T113-PX4-Autopilot/src/drivers/auxio/auxio.cpp) 的 `G0AUX::updateOutputs()`实现把 PX4 输出从约 `1000～2000` 转换为从 0 开始的数值。

115200 baud、8N1 模式下，每个字节在线路上占 10 bit，因此一个 12 字节帧的纯串行发送时间约为：

```text
12 × 10 / 115200 ≈ 1.04 ms
```

这部分时间属于控制命令的传输延迟，但它不决定 DShot 每个 bit 的脉宽。STM32G0 只有在收到并校验完整帧后才更新下一组输出，随后由本地定时器/DMA产生准确波形。

### 4.2 STM32G0 到 T113

`auxio` 同时从串口读取 STM32G0 返回的 30 字节状态帧，解析以下信息：

- 4 路 ADC 原始值；
- 4 路实际输出值；
- 输出更新、主循环和 UART 回调计数；
- 协处理器连接状态；
- 由 ADC 换算得到的电池电压和电流。

Linux 端超过 1 秒未收到 AUX 状态数据时，会把连接状态置为断开并更新电池状态。

