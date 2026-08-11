# T113-FCU

PX4 based on T113

## 1. 下载代码

本仓库包含三个子模块：

- `T113-buildroot`：跟踪 `gldrone_t113` 分支
- `T113-awboot`：跟踪 `gldrone_t113` 分支
- `T113-PX4-Autopilot`：跟踪 `GLPX4_T113_V1.14.2` 分支

为减少网络波动的影响，先只克隆主仓库

```bash
git clone https://github.com/nixe-kzh/T113-FCU.git
cd T113-FCU
```

然后按顺序逐个下载顶层子模块

```bash
# 1. Buildroot
git submodule update --init --progress T113-buildroot

# 2. awboot
git submodule update --init --progress T113-awboot

# 3. PX4 主仓库
git submodule update --init --progress T113-PX4-Autopilot
```

PX4 主仓库下载完成后，再单独下载它内部的子模块

```bash
git -C T113-PX4-Autopilot submodule update --init --recursive --progress --jobs 1
```

如果某一步因网络问题中断，重新执行即可，无需从第一个子模块重新开始。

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

## 3.下载

烧写使用xfel：https://github.com/xboot/xfel.git

两种方式进入下载模式（选择一种）：

- 飞控接typec上电，按住fel按键不松手，然后按一下rst按键，然后可以松开fel按键
- 按住fel按键不松手，飞控接typec上电，然后可以松开fel按键

进入下载模式后,可以使用下面命令检测设备是否进入下载模式且连接成功：

- 输入lsusb，返回内容中有一行: Bus 001 Device 002: ID 1f3a:efe8 Allwinner Technology sunxi SoC OTG connector in FEL/flashing mode

- 输入sudo xfel spinand,返回：Found spi nand flash 'GD5F1GQ5UExxG' with 134217728 bytes

如果上面两个命令执行成功，接下来按照下面命令进行烧写即可：
```bash
sudo xfel spinand erase 0 0x8000000
sudo xfel spinand write 0 awboot-boot-spi.bin
sudo xfel spinand write 0x40000 sun8i-gldz-t113.dtb
sudo xfel spinand write 0x80000 zImage
sudo xfel spinand erase 0x800000 0x7800000
sudo xfel spinand write 0x800000 rootfs.ubi
```


## 4.px4程序上传
修改PX4-Autopilot/boards/px4/t113/cmake/upload.cmake文件中的此行：set(AUTOPILOT_HOST "10.10.20.1")的IP地址（飞控的IP），然后执行：
```bash
make px4_t113_default upload
```
即可将编译好的飞控可执行文件和配置上传至飞控