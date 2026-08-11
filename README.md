# T113-FCU

PX4 based on T113

## 1. 下载代码

本仓库包含三个子模块：

- `T113-buildroot`：跟踪 `gldrone_t113` 分支
- `T113-awboot`：跟踪 `gldrone_t113` 分支
- `T113-PX4-Autopilot`：跟踪 `GLPX4_T113_V1.14.2` 分支

为减少网络波动的影响，先只克隆主仓库，不要在 `git clone` 时使用 `--recursive`：

```bash
git clone https://github.com/nixe-kzh/T113-FCU.git
cd T113-FCU
```

然后按顺序逐个下载顶层子模块。这里使用完整克隆，确保 PX4 能够读取 Git 历史和版本标签：

```bash
# 1. Buildroot
git submodule update --init --progress T113-buildroot

# 2. awboot
git submodule update --init --progress T113-awboot

# 3. PX4 主仓库
git submodule update --init --progress T113-PX4-Autopilot
```

PX4 主仓库下载完成后，再单独下载它内部的子模块。`--jobs 1` 会串行下载，避免并发请求过多：

```bash
git -C T113-PX4-Autopilot submodule update --init --recursive --progress --jobs 1
```

如果某一步因网络问题中断，重新执行同一条命令即可，无需从第一个子模块重新开始。

查看顶层模块状态：

```bash
git submodule status
```

## 2.编译

1. awboot

```bash
cd T113-awboot
make spi-boot.img
```
> 产物： T113-awboot/awboot-boot-spi.bin
2. buildroot

```bash
cd T113-buildroot
make gldz_t113_defconfig
make
```
> 此处较为耗时，产物： dtb、zImage、rootfs
T113-buildroot/output/images/sun8i-gldz-t113.dtb
T113-buildroot/output/images/zImage
T113-buildroot/output/images/rootfs.ubi


3. PX4

```bash
cd T113-PX4-Autopilot
make px4_t113_default
```
> 产物： T113-FCU/T113-PX4-Autopilot/build/px4_t113_default/bin/px4
