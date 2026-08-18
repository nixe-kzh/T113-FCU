# T113-FCU

PX4 based on T113, ref: https://guanglun.github.io/gldrone/gldrone-t113/

## 0. INFO

Linux用户名：root
密码：root

串口4为Linux调试串口，波特率115200

WIFI热点名：DRONE5G
密码：12345678
默认IP:10.10.20.1

## 1. 下载代码

本工程由四个相互独立的 Git 仓库组成。`T113-FCU` 不使用 Git submodule，
另外三个仓库目录已加入 `T113-FCU/.gitignore`，需要分别克隆、提交和推送。

先克隆主仓库：

```bash
git clone https://github.com/nixe-kzh/T113-FCU.git
```

然后在主仓库目录中分别克隆 Buildroot、awboot 和 PX4：

```bash
cd T113-FCU

# Buildroot
git clone --branch gldrone_t113 \
  https://github.com/nixe-kzh/T113-buildroot.git T113-buildroot

# awboot
git clone --branch gldrone_t113 \
  https://github.com/nixe-kzh/T113-awboot.git T113-awboot

# PX4
git clone --branch GLPX4_T113_V1.14.2 \
  https://github.com/nixe-kzh/T113-PX4-Autopilot.git T113-PX4-Autopilot
```

PX4 自己仍包含上游依赖子模块。PX4 主仓库下载完成后，再初始化它内部的子模块：

```bash
git -C T113-PX4-Autopilot submodule update --init --recursive --progress --jobs 1
```

如果某一步因网络问题中断，进入对应仓库重新执行即可。检查各仓库状态时也要分别执行：

```bash
git status -sb
git -C T113-buildroot status -sb
git -C T113-awboot status -sb
git -C T113-PX4-Autopilot status -sb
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

## 3.下载至板卡

烧写使用xfel：https://github.com/xboot/xfel.git

```bash
sudo apt update

sudo apt install -y \
  git build-essential pkg-config \
  libusb-1.0-0-dev usbutils

mkdir -p ~/src
cd ~/src

git clone https://github.com/xboot/xfel.git
cd xfel

make -j"$(nproc)"
sudo make install
```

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
**wsl 的话可以使用 usbipd-win**
```bash
# 在powershell执行
winget install --interactive --exact dorssel.usbipd-win
```
在带管理员权限的powershell执行:

```bash
usbipd list

# 找到 1f3a:efe8 对应的 BUSID, 假设是 4-4：
usbipd bind --busid 4-4
```

普通 PowerShell 执行：
```bash
usbipd attach --wsl --busid 4-4
usbipd list
```

回到 WSL 检查：
```bash
lsusb
# 应该会看到：ID 1f3a:efe8 Allwinner Technology

sudo xfel version
sudo xfel spinand
# 应该会看到：Found spi nand flash 'GD5F1GQ5UExxG'
```
> USB attach 不是永久的：板子复位、重新插拔或 USB 重新枚举后，通常需要再次执行 usbipd attach

## 4.rcS修改

**希望板卡连接WIFI**
```bash
rm /etc/init.d/S45*
cp /etc/S45wifi_client /etc/init.d/
vim /etc/wpa_supplicant.conf
# 将ssid和psk后引号内修改成用户路由器热点信息
```

**打开/关闭PX4程序开机运行**
```bash
vim /etc/init.d/rcS
# 取消或者打开最后两行
```

## 5.px4程序上传
修改 `T113-PX4-Autopilot/boards/px4/t113/cmake/upload.cmake` 文件中的
`set(AUTOPILOT_HOST "10.10.20.1")`，将其改为飞控的 IP 地址，然后执行：
```bash
make px4_t113_default upload
```
即可将编译好的飞控可执行文件和配置上传至飞控
