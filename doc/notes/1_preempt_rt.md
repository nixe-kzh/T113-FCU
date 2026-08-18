# T113 添加 RT 补丁

针对本如下：

```text
Buildroot 目录：/home/nx/T113-FCU/T113-buildroot
板级配置：     configs/gldz_t113_defconfig
内核配置：     board/gldz/t113/configs/linux_defconfig
内核来源：     https://github.com/guanglun/linux
内核标签：     v6.8-t113-v0.6
内核基线：     Linux 6.8.0
CPU：          Allwinner T113-S3，双核 Cortex-A7
```

最终要完成的工作是：

1. 下载与 Linux 6.8.0 匹配的 PREEMPT_RT 补丁；
2. 将补丁加入 Buildroot 的内核补丁目录；
3. 在内核 defconfig 中启用 `CONFIG_PREEMPT_RT`；
4. 可选地加入 `rt-tests` 和 `stress-ng`；
5. 重新构建并烧写 `zImage` 和 `rootfs.ubi`；
6. 使用 `cyclictest` 验证实时延迟。

## 1. PREEMPT_RT 是什么

普通 Linux 内核已经支持进程抢占，但内核内部仍有一些不可抢占区间，中断处理也可能长时间阻塞高优先级任务。

PREEMPT_RT 主要通过以下方式降低最坏调度延迟：

- 让更多内核代码可以被抢占；
- 将大部分硬件中断转换为可调度的 IRQ 线程；
- 将普通 `spinlock_t` 转换为支持优先级继承的实时互斥机制；
- 缩短关闭中断或禁止抢占的时间；
- 减少高优先级实时任务被低优先级内核路径阻塞的时间。

PREEMPT_RT 的目标不是提高平均运行速度，而是降低最坏情况下的调度抖动。
启用后可能略微降低吞吐量，也不能自动让普通应用程序变成实时程序。



## 2. 必须匹配的补丁

PREEMPT_RT 补丁必须和 Linux 内核版本匹配。
不能只看主版本号，也要注意补丁版本号。

当前工程使用：

```text
Linux 6.8.0
```

对应的 RT 补丁应选择：

```text
patch-6.8-rt8.patch.xz
```

不要直接使用：

```text
patch-6.8.2-rt11.patch.xz
```

因为 `6.8.2-rt11` 是针对 Linux 6.8.2 制作的。如果以后把 T113 内核升级到 6.8.2，才应改用 `6.8.2-rt11`。

Linux 6.8 RT 补丁的官方目录：

```text
https://cdn.kernel.org/pub/linux/kernel/projects/rt/6.8/
```

旧版本目录：

```text
https://cdn.kernel.org/pub/linux/kernel/projects/rt/6.8/older/
```

`patch-6.8-rt8` 位于 `older` 目录，完整下载地址为：

```text
https://cdn.kernel.org/pub/linux/kernel/projects/rt/6.8/older/patch-6.8-rt8.patch.xz
```

**可以通过这样测试补丁可用性:**
```bash
# 1. 下载补丁
curl -fL \
  https://cdn.kernel.org/pub/linux/kernel/projects/rt/6.8/older/patch-6.8-rt8.patch.xz \
  -o /tmp/patch-6.8-rt8.patch.xz

# 2. 解压补丁
xz -dc /tmp/patch-6.8-rt8.patch.xz \
  > /tmp/patch-6.8-rt8.patch

# 3. 进入内核源码根目录
cd /home/nx/T113-FCU/T113-buildroot/output/build/linux-custom

# 4. 模拟打补丁
patch --dry-run -p1 < /tmp/patch-6.8-rt8.patch
```

正常则会输出 0, 存在冲突则会显示 FAILED.

---



## 3. 下载并校验 RT 补丁

进入 Buildroot：

```bash
cd /home/nx/T113-FCU/T113-buildroot
```

创建板级内核补丁目录：

```bash
mkdir -p board/gldz/t113/patches/linux
```

下载官方补丁到临时目录：

```bash
curl -fL \
  https://cdn.kernel.org/pub/linux/kernel/projects/rt/6.8/older/patch-6.8-rt8.patch.xz \
  -o /tmp/patch-6.8-rt8.patch.xz
```

校验 SHA-256：

```bash
echo "69e6ebb07a03e044fd635d26c6b7fdce279fdaf70a0ae4734423df9e6bf3b082  /tmp/patch-6.8-rt8.patch.xz" \
  | sha256sum -c -
```

正常结果应该是：

```text
/tmp/patch-6.8-rt8.patch.xz: OK
```

该校验值来自同目录下的官方文件：

```text
https://cdn.kernel.org/pub/linux/kernel/projects/rt/6.8/older/sha256sums.asc
```

将压缩补丁解压到项目目录：

```bash
xz -dc /tmp/patch-6.8-rt8.patch.xz \
  > board/gldz/t113/patches/linux/0001-preempt-rt-6.8-rt8.patch
```

检查文件：

```bash
ls -lh board/gldz/t113/patches/linux/
head -n 20 board/gldz/t113/patches/linux/0001-preempt-rt-6.8-rt8.patch
```

最终目录应为：

```text
T113-buildroot/
└── board/gldz/t113/patches/linux/
    └── 0001-preempt-rt-6.8-rt8.patch
```

文件必须以 `.patch` 结尾，因为当前 Buildroot 在补丁目录中匹配的是 `*.patch`。

## 4. Buildroot 设置

当前板级配置 `configs/gldz_t113_defconfig` 已经包含：

```text
BR2_LINUX_KERNEL_PATCH="board/allwinner/T113/patches/linux board/gldz/t113/patches/linux"
```

因此不需要再修改补丁路径。Buildroot 将按下面的顺序应用补丁：

```text
原始 v6.8-t113-v0.6 内核源码
    ↓
board/allwinner/T113/patches/linux 中的通用 T113 补丁
    ↓
board/gldz/t113/patches/linux/0001-preempt-rt-6.8-rt8.patch
    ↓
配置并编译内核
```

`board/allwinner/T113/patches/linux` 中以 `.disable` 结尾的文件不会被自动应用，只有 `.patch` 文件会被应用。

虽然也可以把补丁 URL 直接追加到 `BR2_LINUX_KERNEL_PATCH`，但不建议这样做。

## 5. 验证补丁

如果以前构建过内核，必须先删除 Buildroot 的内核工作目录，否则新增补丁可能不会重新应用：

```bash
make gldz_t113_defconfig
make linux-dirclean
```

只执行下载、解压和打补丁阶段：

```bash
make linux-patch V=1
```

成功后检查补丁记录：

```bash
cat output/build/linux-custom/.applied_patches_list
```

应该能看到类似内容：

```text
/home/nx/T113-FCU/T113-buildroot/board/allwinner/T113/patches/linux/0003-second_core_support_in_platsmp.patch
/home/nx/T113-FCU/T113-buildroot/board/gldz/t113/patches/linux/0001-preempt-rt-6.8-rt8.patch
```

同时检查 RT 补丁是否让 ARM 架构支持 RT：

```bash
grep -n "select ARCH_SUPPORTS_RT" output/build/linux-custom/arch/arm/Kconfig
```

如果 `make linux-patch` 报错并出现 `.rej` 文件，说明补丁与当前内核源码发生冲突。

## 6. 使用文本配置启用 PREEMPT_RT

不必使用 `make linux-menuconfig`。直接编辑：

```text
board/gldz/t113/configs/linux_defconfig
```

加入以下配置：

```text
CONFIG_EXPERT=y
CONFIG_PREEMPT_RT=y
CONFIG_HIGH_RES_TIMERS=y
CONFIG_HZ_1000=y
CONFIG_RCU_BOOST=y
CONFIG_RCU_BOOST_DELAY=500
CONFIG_IKCONFIG=y
CONFIG_IKCONFIG_PROC=y
```

各选项含义：

| 配置 | 作用 |
|---|---|
| `CONFIG_EXPERT` | 让 `PREEMPT_RT` 选项可见并允许启用 |
| `CONFIG_PREEMPT_RT` | 启用完整实时抢占模型 |
| `CONFIG_HIGH_RES_TIMERS` | 启用高精度定时器；当前配置已经启用 |
| `CONFIG_HZ_1000` | 将内核时钟频率设为 1000 Hz |
| `CONFIG_RCU_BOOST` | 允许提高阻塞 RCU 宽限期任务的优先级 |
| `CONFIG_RCU_BOOST_DELAY` | 设置 RCU 优先级提升延迟 |
| `CONFIG_IKCONFIG` | 将最终内核配置嵌入内核镜像 |
| `CONFIG_IKCONFIG_PROC` | 允许通过 `/proc/config.gz` 查看运行内核配置 |

`CONFIG_RCU_BOOST` 在 PREEMPT_RT 下通常会自动启用，但明确写入 defconfig 便于审查。

抢占模型是互斥选择。经过 Kconfig 规范化后，结果应类似：

```text
# CONFIG_PREEMPT_NONE is not set
# CONFIG_PREEMPT_VOLUNTARY is not set
# CONFIG_PREEMPT is not set
CONFIG_PREEMPT_RT=y
```

## 7. 规范化内核配置

修改 `linux_defconfig` 后，用 Kconfig 自动补齐依赖关系：

```bash
make gldz_t113_defconfig
make linux-dirclean
make linux-patch V=1
make linux-configure
```

检查实际生效的配置：

```bash
grep -E 'CONFIG_(EXPERT|PREEMPT_RT|HIGH_RES_TIMERS|HZ_1000|RCU_BOOST|IKCONFIG)' \
  output/build/linux-custom/.config
```

预期至少包含：

```text
CONFIG_EXPERT=y
CONFIG_PREEMPT_RT=y
CONFIG_HIGH_RES_TIMERS=y
CONFIG_HZ_1000=y
CONFIG_RCU_BOOST=y
CONFIG_IKCONFIG=y
CONFIG_IKCONFIG_PROC=y
```

如果需要让 Kconfig 将精简后的配置写回板级 defconfig，执行：

```bash
make linux-update-defconfig
```

执行后再次检查 Git 差异，防止 Kconfig 意外删除板级驱动配置：

```bash
git diff -- board/gldz/t113/configs/linux_defconfig
```

## 8. 加入测试与监控工具

### 8.1 加入 rt-tests 和 stress-ng

为了在板上使用 `cyclictest`，编辑：

```text
configs/gldz_t113_defconfig
```

加入：

```text
BR2_PACKAGE_RT_TESTS=y
BR2_PACKAGE_STRESS_NG=y
```

其中：

- `rt-tests` 提供 `cyclictest`、`signaltest`、`pi_stress` 等工具；
- `stress-ng` 用于制造 CPU、内存和 I/O 压力。

### 8.2 加入 btop

当前 Buildroot源码树没有自带 `BR2_PACKAGE_BTOP`，不能只在 defconfig 中加入一行配置，需要先增加一个 Buildroot 包。

当前交叉工具链是 GCC 10.3.1。
在 Buildroot 中创建包目录：

```bash
cd /home/nx/T113-FCU/T113-buildroot
mkdir -p package/btop
```

新建 `package/btop/Config.in`：

```kconfig
config BR2_PACKAGE_BTOP
	bool "btop"
	depends on BR2_INSTALL_LIBSTDCPP
	depends on BR2_TOOLCHAIN_HAS_THREADS
	depends on BR2_USE_WCHAR
	depends on BR2_TOOLCHAIN_GCC_AT_LEAST_10
	help
	  btop is an interactive resource monitor that displays CPU,
	  memory, disks, network and processes in a terminal.

	  https://github.com/aristocratos/btop

comment "btop needs a toolchain w/ C++, threads, wchar, gcc >= 10"
	depends on !BR2_INSTALL_LIBSTDCPP || !BR2_TOOLCHAIN_HAS_THREADS || \
		!BR2_USE_WCHAR || !BR2_TOOLCHAIN_GCC_AT_LEAST_10
```

新建 `package/btop/btop.mk`：

```make
################################################################################
#
# btop
#
################################################################################

BTOP_VERSION = 1.2.13
BTOP_SITE = $(call github,aristocratos,btop,v$(BTOP_VERSION))
BTOP_LICENSE = Apache-2.0
BTOP_LICENSE_FILES = LICENSE

define BTOP_BUILD_CMDS
	$(TARGET_MAKE_ENV) env -u DEBUG $(MAKE) -C $(@D) \
		CXX="$(TARGET_CXX)" PLATFORM=linux ARCH=armv7 STRIP=true
endef

define BTOP_INSTALL_TARGET_CMDS
	$(INSTALL) -D -m 0755 $(@D)/bin/btop $(TARGET_DIR)/usr/bin/btop
	$(INSTALL) -d $(TARGET_DIR)/usr/share/btop/themes
	cp -a $(@D)/themes/. $(TARGET_DIR)/usr/share/btop/themes/
endef

$(eval $(generic-package))
```

新建 `package/btop/btop.hash`：

```text
# Locally calculated
sha256  668dc4782432564c35ad0d32748f972248cc5c5448c9009faeb3445282920e02  btop-1.2.13.tar.gz
sha256  cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30  LICENSE
```

编辑 `package/Config.in`，在 `menu "System tools"` 中加入：

```kconfig
source "package/btop/Config.in"
```

建议按字母顺序放在 `package/balena-engine/Config.in` 与
`package/bubblewrap/Config.in` 之间。

最后编辑 `configs/gldz_t113_defconfig`，与测试工具配置放在一起：

```text
BR2_PACKAGE_RT_TESTS=y
BR2_PACKAGE_STRESS_NG=y
BR2_PACKAGE_BTOP=y
```

规范化 Buildroot 配置：

```bash
make gldz_t113_defconfig
make olddefconfig
```

确认：

```bash
grep -E 'BR2_PACKAGE_(RT_TESTS|STRESS_NG|BTOP)' .config
```

可以先单独构建并检查 btop：

```bash
make btop-dirclean
make btop V=1
file output/target/usr/bin/btop
```

预期 `file` 输出中包含 `ELF 32-bit`、`ARM`，然后执行完整的 `make` 将其
打包进 rootfs。

烧写新 rootfs 后在板上确认：

```bash
btop --version
TERM=xterm-256color btop
```


## 9. 重新构建

加入 RT 补丁时完整清理内核并重新构建：

```bash
cd /home/nx/T113-FCU/T113-buildroot
make gldz_t113_defconfig
make linux-dirclean
make
```

如果前面刚执行过 `make linux-patch`，再次执行 `linux-dirclean` 后，Buildroot 会重新解压并应用补丁，这是正常现象。

构建结束后，主要产物是：

```text
output/images/zImage
output/images/sun8i-gldz-t113.dtb
output/images/rootfs.ubi
output/images/rootfs.ext4
output/images/sdcard.img
```

检查编译出来的内核版本：

```bash
make -C output/build/linux-custom kernelrelease
```

预期包含 `rt8`，例如：

```text
6.8.0-rt8
```

检查最终配置：

```bash
grep '^CONFIG_PREEMPT_RT=y' output/build/linux-custom/.config
grep '^CONFIG_HZ=1000' output/build/linux-custom/.config
```

检查 `zImage` 是否超出当前 SPI NAND 内核分区的 7.5 MiB：

```bash
stat -c 'zImage size: %s bytes' output/images/zImage
```

当前内核区域为：

```text
0x080000 ～ 0x7fffff，共 0x780000 字节，即 7,864,320 字节
```

所以必须满足：

```text
zImage 文件大小 < 7864320 字节
```

## 10. 烧写 RT 内核

当前 SPI NAND 布局：

```text
0x000000  AWBoot
0x040000  sun8i-gldz-t113.dtb
0x080000  zImage
0x800000  rootfs.ubi
```

如果只修改 RT 补丁和内核配置，没有修改 DTB，也没有把测试工具加入根文件系统，只需要烧写 `zImage`：

```bash
cd /home/nx/T113-FCU/T113-buildroot/output/images
sudo xfel spinand write 0x80000 zImage
```

如果加入了 `rt-tests` 或 `stress-ng`，根文件系统也发生了变化，还需要烧写：

```bash
sudo xfel spinand write 0x800000 rootfs.ubi
```

如果同时修改过设备树，再烧写：

```bash
sudo xfel spinand write 0x40000 sun8i-gldz-t113.dtb
```

烧写前建议记录镜像校验值：

```bash
sha256sum zImage rootfs.ubi sun8i-gldz-t113.dtb
```

## 11. 确认 PREEMPT_RT 是否生效

#### 查看版本：

```bash
uname -a
uname -v
```
版本字符串应为：`Linux gldz 6.8.0-rt8 #1 SMP PREEMPT_RT Tue Aug 18 14:40:39 CST 2026 armv7l GNU/Linux`


#### 检查内核：

```bash
cat /sys/kernel/realtime
```
输出：`1`


检查内核配置：

```bash
zcat /proc/config.gz | grep -E 'PREEMPT_RT|HIGH_RES_TIMERS|HZ_1000|RCU_BOOST'
```
包含：

```text
CONFIG_PREEMPT_RT=y
CONFIG_HIGH_RES_TIMERS=y
CONFIG_HZ_1000=y
CONFIG_RCU_BOOST=y
```

## 12. cyclictest 测调度延迟

先确认工具存在：

```bash
which cyclictest
cyclictest --version
```

基础测试：

```bash
cyclictest --mlockall --smp --priority=90 --interval=1000 --duration=10m
```

常用参数：

| 参数 | 含义 |
|---|---|
| `--mlockall` | 锁住测试进程内存，减少缺页引起的延迟 |
| `--smp` | 在所有在线 CPU 上运行测试线程 |
| `--priority=90` | 使用 SCHED_FIFO 实时优先级 90 |
| `--interval=1000` | 测试周期为 1000 微秒 |
| `--duration=10m` | 连续测试 10 分钟 |

同时制造系统压力：

```bash
stress-ng \
  --cpu 2 \
  --io 2 \
  --vm 1 \
  --vm-bytes 32M \
  --timeout 10m
```

观察 `cyclictest` 输出时，最重要的是 `Max` 最大延迟，而不是 `Avg` 平均延迟。实时系统是否合格，需要根据飞控控制周期给出明确上限，例如控制周期为 1 ms 时，必须为调度和业务执行保留足够余量。

## 13. px4 实时调度

启用 PREEMPT_RT 只提供实时内核能力，普通进程默认仍然使用 `SCHED_OTHER`，不会自动获得实时优先级。

临时以实时策略启动程序：

```bash
chrt -f 80 /path/to/program
```

将已经运行的进程设为 SCHED_FIFO：

```bash
chrt -f -p 80 PID
```

绑定 CPU：

```bash
taskset -cp 1 PID
```

实时程序自身还应做到：

- 使用 `SCHED_FIFO` 或 `SCHED_RR`；
- 使用 `mlockall(MCL_CURRENT | MCL_FUTURE)` 锁住内存；
- 启动阶段提前分配内存；
- 实时循环中避免 `malloc`、`free` 和缺页；
- 实时线程中避免直接写文件、打印大量日志或执行网络操作；
- 为实时线程设置明确的 CPU affinity；
- 保证高优先级线程不会进入无限循环；
- 合理设置设备 IRQ 线程的优先级和 CPU 亲和性。


