# 1.awboot

对比官方的有几项改动：
- 调试串口更换为 UART4；
- 关闭EMMC支持，启动时走 SPI NAND；
- 将 DTB 名称更换为项目的 DTB 名称(只更换名称)；

当前 SPI NAND 布局为：
```bash
0x000000  AWBoot
0x040000  sun8i-gldz-t113.dtb
0x080000  zImage
0x800000  rootfs.ubi
```

| Flash 地址 | 内容 | 作用 |
|---|---|---|
| `0x000000` | AWBoot | 引导程序，负责初始化 CPU、DDR、SPI NAND，并加载 DTB 和内核 |
| `0x040000` | `sun8i-gldz-t113.dtb` | 设备树，描述这块板子的硬件，例如内存、串口、网口、GPIO 和外设地址 |
| `0x080000` | `zImage` | Linux 内核，负责进程、内存、驱动、网络和文件系统等核心功能 |
| `0x800000` | `rootfs.ubi` | 根文件系统，包含用户空间程序、动态库、配置文件、启动脚本以及 PX4 运行环境 |

需要注意：
```
AWBoot 区域：0x000000 ～ 0x03FFFF   256 KiB
DTB 区域：   0x040000 ～ 0x07FFFF   256 KiB
内核区域：   0x080000 ～ 0x7FFFFF   7.5 MiB
```

系统启动顺序：
```bash
T113 芯片内部 BootROM
        ↓
读取 0x000000 的 AWBoot
        ↓
AWBoot 初始化 DDR、SPI NAND
        ↓
读取 0x040000 的 DTB
读取 0x080000 的 zImage
        ↓
启动 Linux 内核
        ↓
Linux 根据 DTB 初始化硬件
        ↓
挂载 0x800000 的 rootfs.ubi
        ↓
运行 init、网络服务、PX4 等程序
```

# 2.buildroot

## 2.1 增加 T113 板型

新增构建配置：
```bash
make gldz_t113_defconfig
```
核心配置在 /T113-FCU/T113-buildroot/configs/gldz_t113_defconfig 包括：
- ARM Cortex-A7 + VFPv4
- 主机名改为 gldz
- root 密码改为 root
- 使用 GLDZ 自己的内核配置、DTS 和根文件系统覆盖层
- 同时生成 SD 卡镜像和 SPI NAND 使用的 UBI 镜像

## 2.2 定制内核

没有使用 Buildroot 默认内核，而是指定：
`https://github.com/guanglun/linuxv6.8-t113-v0.6`

新增加了一些内核配置，关键的有：
- AIC8800/AIC8800D80 Wi-Fi
- USB 摄像头 UVC
- USB Gadget 串口
- SPI spidev

## 2.3 新增板级设备树

路径为：
```bash 
T113-FCU/T113-buildroot/board/gldz/t113/devicetree/linux/sun8i-gldz-t113.dts
```

主要描述了外设情况，如：
- 128MB 内存
- UART0~5
- IIC0、IIC1
- SPI0 连接 SPI NAND
- SPI1 提供两个片选

同时，SPI NAND 的四分区布局也是在这里定义的。

## 2.4 新增 SPI NAND 的文件系统
原来的 MangoPi 配置主要生成 `rootfs.ext4`：
当前配置额外生成：
```bash
rootfs.ubi
rootfs.ubifs
```
> SPI NAND 启动使用 rootfs.ubi。因此需要分别烧写awboot、dtb、zImage、roofts，而 SD 卡启动则直接刷 .ext4 到卡中即可；


## 2.5 新增 WiFi 相关

添加了 AIC8800/AIC8800D80 固件，以及两套网络脚本：
```
# 固件
T113-FCU/T113-buildroot/board/gldz/t113/rootfs/lib/firmware/aic8800
# 脚本
T113-FCU/T113-buildroot/board/gldz/t113/rootfs/etc/init.d/S45wifi_ap
T113-FCU/T113-buildroot/board/gldz/t113/rootfs/etc/S45wifi_client
```

## 2.6 新增虚拟串口
在 ttyGS0 启动登录终端，通过 USB 连接电脑后，可以表现为 USB 串口并登录 Linux
```
T113-FCU/T113-buildroot/board/gldz/t113/rootfs/etc/init.d/S30usb
```

## 2.7 新增用户空间工具

SSH、SFTP、htop、Vim、hosypad等


# 3.px4-autopilot