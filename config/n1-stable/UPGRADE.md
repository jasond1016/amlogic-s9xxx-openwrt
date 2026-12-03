# N1 原地升级评估

**当前结论：保留上游兼容基础与完整晶晨宝盒，按用途减少应用，不再实现 N1 专用升级后端或限制版宝盒。** 已按确认后的应用组合开展本地源码实施：保留 WoL；不安装 Docker、DDNS、FRP、UPnP、ttyd、CoreMark、无线/蜂窝/拨号前端，不额外加入共享、下载或 VPN 服务器。接受首次重刷/迁移的决定不变。本阶段不构建完整镜像、不刷写、不访问 N1、不运行 Actions，也不提交推送。

推荐保持 OpenWrt 25.12.6，沿用 ophub 的 N1/s905d 打包、首次启动扩分区、完整晶晨宝盒及依赖、APK 和配套完整 ophub 模块树。只做应用选包及必要网络/服务配置，保留 OpenClash、Tailscale 和 DNS；不再追求两分区、35 模块或移除运行时包管理。

## 本地实现与交付边界

- 保留原生 `refactor_rootfs`、元数据、rc.local、首次扩分区及上游自带的初始 `/etc` 快照；不增加长期快照计划。N1 默认配置在该初始快照之前应用。
- 固定宝盒源码 `006da042e401d381f793f48c4db0fbf3db7106ab` 及归档 SHA；SDK 构建原版 JS/ucode 宝盒、中文和原有 OpenClash，并用本轮新生成的临时本地构建密钥签名。仅对缺少 dockerd 时写 Docker 配置/自动启用的两处做存在性保护。
- 完整 ophub 模块树逐文件记录摘要及 ELF/vermagic；原有 35 项硬件/代理功能断言仍独立保留，不把它们当裁剪清单。保留运行时 APK/数据库，不伪造官方内核兼容性。
- 默认固件仓库为 `jasond1016/amlogic-s9xxx-openwrt`，标签关键词 `n1-stable-25.12.6-`，不回退通用 ophub 固件。原生 helper 实际按关键词子串筛选，而非强制 profile 签名。现 workflow 仅产 artifact，不发布 release；没有同系列 release 时在线列表应为空，后续发布是独立授权事项。
- 通过原生 `amlogic_backup_list.conf` 选择性保留网络/Dropbear/shadow、OpenClash UCI及 config/custom/backup/game_rules/provider 数据、Tailscale UCI/默认 state、hosts/cron/nft及自定义防火墙文件；不恢复整份 `/etc`、`/etc/config`、旧 APK 数据库、fstab、旧 core 或程序。首次迁移必须把该名单放到运行中的兼容系统；原生升级读取的是运行中系统的名单。
- UTC+8、密钥 SSH/初始锁定 root 密码、eth0 DHCP 客户端、loopback DNS、DHCP/RA 禁用以及初始 OpenClash/Tailscale 停用保留。

**尚不能宣称零接触升级已完成。** 原版服务启用状态、定制 state 路径、Tailscale 写入中备份一致性、OpenClash DNS 接管后的重启仍是原生限制，未新增迁移后端来掩盖它们。完整 UI 保留内核独立更新/eMMC/插件自更新入口，不表示这些是已验证或获准执行的 N1 操作。插件自更新仍用上游 `--allow-untrusted --force-overwrite`，会绕开构建签名策略并可能覆盖本地补丁。APK 官方 kernel/kmod 注册仍是 6.12.112 输入，不匹配运行的 ophub 6.12.120；禁止把任意官方 kmod 安装或整库 `apk upgrade` 当受支持路径。

本地验证结果和后续验收步骤见下文。**以下“盘点/建议”部分保留实施前的评估依据，涉及当时“尚未修改/待选择”的文字不是当前任务状态；以上实现范围优先。**

## 本地验证结果（不接触设备）

2026-12-03 在 Jason-PC 的 WSL 进行以下验证；只生成普通文件树和应用 APK，没有运行 target init、挂载、loop、分区、完整镜像构建或 N1 命令。

| 检查 | 结果与边界 |
| --- | --- |
| 本地回归 | `N1_TEST_APK=.../staging_dir/host/bin/apk python3 -B -m unittest discover -s config/n1-stable -p 'test_*.py'`：33项通过，无跳过；涵盖错误签名、摘要、feed、版本/依赖冲突、未知必需包、收集竞态、额外模块保留/篡改和禁止应用的依赖回流 |
| 真实当前官方依赖 | 281包：275官方＋3个IB自带＋OpenClash/宝盒/中文3个本地签名包；所有索引签名及选中payload均通过，收集后重新读取5个索引，无blocker；含WoL/中文、APK及宝盒工具，不含选包排除项。官方相对历史基线146未变、112新增、16版本变化、1同版本内容变化，非自动更新仓库基线 |
| 传输失败控制 | 首轮 `xfs-mkfs` TLS连接被重置，检查正确阻止安装；随后指定HTTP/1.1的单包获取成功，再以正常工具从官方URL重新完整收集，全部通过。未删除该包、换源或放宽摘要来过关 |
| 冻结输入安装 | 对最终源码按刚通过的签名输入做明确标注的离线重放，再以`--no-network --no-scripts`严格安装，实际281包名称/版本与求解闭包一致；未执行ARM程序或安装脚本 |
| 完整内核树 | 缓存的已审计asset822034254、SHA `b82aedcbc70854809db627139404578db6b264b0504b524fc224aaaa87bb444b`：2907模块；完整内外摘要、全部模块ELF/vermagic与独立35项要求通过。此轮检查缓存归档，不冒充再次查询了当前API身份 |
| 完整finalizer | 在上述普通目录上通过；真实`depmod -e -F`无unknown symbol。APK/数据库、升级/备份/扩分区脚本、boot payload摘要保持不变，首次扩分区触发保留；本次官方包锁未被历史基线覆盖 |
| 选择性备份演练 | 使用原生名单的相同相对路径/eval/tar语义，在合成旧/新目录复制11项SSH/网络/OpenClash/Tailscale/规则数据；5项新系统程序/数据库/fstab/rpcd/core未被覆盖。不是运行中的Tailscale一致性或原生写盘升级测试 |
| Web集成静态检查 | 已安装宝盒的11个JS文件通过Node语法检查；menu/ACL JSON可解析，菜单要求`luci-app-amlogic` ACL及配置存在，upload/check/backuplist等原版入口保留。没有可运行的目标LuCI/rpcd环境，未验证页面渲染、RPC交互或升级按钮 |
| 源码检查 | Python语法、按LF读取的Bash语法、`git diff --check`通过。Windows工作树Bash文件为CRLF，Git索引为LF；本地语法检查使用去CR的输入流，不运行脚本 |

复查时先读仓库AGENTS及专用skill，在新隔离目录运行回归。包级构建调用`build.prepare_packages()`，使用按锁核验的新SDK/IB及新生成的临时签名密钥，不运行`build.main()`或`make image`。用`build.select_userspace()`派生官方IB的真实world，再核对`review.json`无blocker；使用该冻结本地仓库严格安装到普通目录，并检查完整模块及finalizer输出。历史基线刷新另走已有`userspace.py --refresh`授权流程，本轮未执行。

本轮日志/验证摘要在仓库忽略目录`.amp/in/n1-compatible/`，公开包清单及检查证据不含用户秘密。临时验证脚本会清理，保留日志和冻结输入供复查。完整打包、首启、USB卡上更新、服务启用/身份恢复、DNS/出口规则及真实Web交互仍须后续单独验收；当前不是“可直接给运行中旧系统点升级”的交付。

## 证据版本与现场边界

2026-12-03（Asia/Shanghai）读取的公共上游源码：

- [固件仓库 6e949097](https://github.com/ophub/amlogic-s9xxx-openwrt/tree/6e9490970d9c8971a913f1315c0ef3e3ce2f82b4)。
- [晶晨宝盒 006da042](https://github.com/ophub/luci-app-amlogic/tree/006da042e401d381f793f48c4db0fbf3db7106ab)，JS/ucode，26.11.2801。
- [OpenWrt packages 的 openwrt-25.12 Tailscale init](https://github.com/openwrt/packages/blob/openwrt-25.12/net/tailscale/files/tailscale.init)，本轮在线读取的分支版本，不冒充未来镜像里的固定输入。

本地 HEAD 为 [298008d](https://github.com/jasond1016/amlogic-s9xxx-openwrt/commit/298008d854eed316ce5c0a1143c545ccc5f5eae7)；原六文件未提交修改保留并在其上继续实施。实施前源码移除了升级/扩分区/APK并裁剪模块，本轮已恢复兼容构建合同；没有连接 N1，不能将源码布局或历史报告视为当前设备清单。所有新改动仍仅在本地工作树。

## 上游实际构建选项可保持同一 OpenWrt 分支

[ImageBuilder workflow](https://github.com/ophub/amlogic-s9xxx-openwrt/blob/6e9490970d9c8971a913f1315c0ef3e3ce2f82b4/.github/workflows/build-openwrt-using-imagebuilder.yml) 的实际选项包括：

| 项目 | 上游实际选项/默认值 | 最小候选 |
| --- | --- | --- |
| userspace | openwrt:25.12.6（默认）、24.10.8；immortalwrt:25.12.2、24.10.6 | 保持 openwrt:25.12.6，不为了宝盒改发行版 |
| board | 默认 all，含 s905d | 只选 s905d；型号表 101 为 Phicomm-N1、N1 DTB、uEnv.txt |
| kernel | 默认 6.12.y_6.18.y；含单独 6.12.y | 先沿用 6.12 系列配套整套 boot/DTB/modules，不混入另一构建的模块 |
| auto_kernel | 默认 true | 是否跟随最新小版本是后续明确策略，不等同现有固定 6.12.120 策略；本轮未修改 |
| kernel_repo / usage | ophub/kernel / stable | 沿用该来源及 stable，不另建模块仓库 |
| 地址 | 默认 192.168.1.1 | 不能直接接入现网使用该默认路由器配置，首次离线配置为所需旁路由 |
| 分区大小 | remake/action 默认 BOOT/ROOTFS 为 384/1536 MiB；此 workflow 没有单独大小输入 | 先沿用默认，再检查生成镜像及空间，不为瘦身缩小 |

这是 ophub 基于官方 OpenWrt userspace 的第三方硬件打包，不是 OpenWrt 官方原生 N1 固件。本地 fork 的继承工作流仍 disabled；本轮不启用或运行它们。上游的选择/工具链可复用，不表示必须照搬 moving actions、在线下载未固定输入等所有 CI 实现。

## USB 运行中卡有明确源码路径，但尚未实机验证

证据链来自当前源码，不只来自“安装到 eMMC”的文档：

1. [remake](https://github.com/ophub/amlogic-s9xxx-openwrt/blob/6e9490970d9c8971a913f1315c0ef3e3ce2f82b4/remake#L759-L831) 对 Amlogic 先生成 MBR、P1 FAT BOOT、P2 Btrfs。`refactor_rootfs` 写入 `.todo_rootfs_resize`，保留 rc.local 启动脚本。
2. [start_service.sh](https://github.com/ophub/amlogic-s9xxx-openwrt/blob/6e9490970d9c8971a913f1315c0ef3e3ce2f82b4/make-openwrt/openwrt-files/common-files/etc/custom_service/start_service.sh#L160-L166) 在首次启动调用 `openwrt-tf`，并非出厂 `.img` 天生已有四分区。
3. [openwrt-tf](https://github.com/ophub/amlogic-s9xxx-openwrt/blob/6e9490970d9c8971a913f1315c0ef3e3ce2f82b4/make-openwrt/openwrt-files/common-files/usr/sbin/openwrt-tf#L39-L129) 通过 `/boot` 推导磁盘，对 `sdX` 使用 USB 分支，新增约 1024 MiB P3 Btrfs 和余下空间 P4 Btrfs；也处理 mmc/nvme。介质必须有足够未分配空间，实际创建/挂载仍须验证。
4. [luci.amlogic](https://github.com/ophub/luci-app-amlogic/blob/006da042e401d381f793f48c4db0fbf3db7106ab/luci-app-amlogic/root/usr/share/rpcd/ucode/luci.amlogic#L556-L568) 将 `sda2/sda3` 上传目录映射为 `/mnt/sda4`；`start_update` 调用平台升级脚本，没有“USB 只能安装到内置盘”的限制。
5. [openwrt-update-amlogic](https://github.com/ophub/luci-app-amlogic/blob/006da042e401d381f793f48c4db0fbf3db7106ab/luci-app-amlogic/root/usr/sbin/openwrt-update-amlogic#L83-L223) 从当前 `/`、`/overlay` 或 `/rom` 找根分区，将 `sdX[1-4]` 分类为 USB。当前根为 P2 就写同盘 P3，为 P3 就写同盘 P2；P4 放镜像，BOOT 从当前 `/boot` 查得，最后改启动 UUID 并重启。

**所以可确认“有 USB 启动盘自身升级的源码支持”，不能确认“这张 USB 读卡器 microSD 已可无拔卡升级”。** 当前两分区深度裁剪系统不满足该合同；在内置 eMMC 上的成功例子也不能代替这条链路的验证。`安装 OpenWrt` 是从外部介质写 eMMC 的另一个操作，不是卡上升级必需步骤，不应误点。

风险仍包括首次扩分区、设备名/挂载识别、P3 容量、P4 解压空间、读卡器稳定性、BOOT 更新及启动 UUID。双根切换也不是断电安全事务，BOOT 仍共享，不能保证自动回滚。

另一个不能隐瞒的行为：[升级器 L730-L737](https://github.com/ophub/luci-app-amlogic/blob/006da042e401d381f793f48c4db0fbf3db7106ab/luci-app-amlogic/root/usr/sbin/openwrt-update-amlogic#L730-L737) 在 `ANDROID_UBOOT` 文件存在时可写当前根盘的原始 bootloader 区域，不受“写 mainline u-boot=no”完全阻止。N1 型号表提供 Android bootloader 名，remake 生成相应元数据。实际镜像是否携带该文件本轮未构建核验；因此不能承诺原版路径只写 rootfs、绝不碰启动扇区，也不能把变量名 EMMC_NAME 误解成必然写内置盘。

## 应用盘点：默认选包不等于最终安装清单

优先建议不安装 Docker、DDNS、FRP 客户端/服务端、UPnP、ttyd，以及未用的共享/下载/VPN服务。保留完整宝盒、SSH/LuCI、APK、OpenClash/mihomo、Tailscale、必要 DNS/防火墙和配套 ophub 内核模块。除 Docker 已获用户接受外，其余是待审阅建议，本轮没有实际删包。

### 来源分层与证据强度

| 层次 | 实际内容 | 如何解释 |
| --- | --- | --- |
| 上游脚本显式选择 | `imagebuilder.sh` 的 `my_packages`，含 Docker 栈、ttyd、LuCI、宝盒及大量命令行工具 | 是请求安装的集合，不是排他白名单；从此列表删除某包，仍可能由其他包拉回 |
| 配置显式选择 | `config/imagebuilder/config` 中 `=y` 的 ddns、dockerman、firewall、frpc、frps、package-manager、ttyd、upnp、wol 的 LuCI 应用及中文，material 主题 | 脚本仅解析 `CONFIG_PACKAGE_...=y`；`# ... is not set` 不会变成 `-包名`，不能保证依赖不会安装该包；`CONFIG_BUSYBOX_DEFAULT_FALLOCATE=y` 不会让 ImageBuilder 重编 BusyBox |
| 官方 target 默认 | 本地既有25.12.6 ImageBuilder的 `.targetinfo` / `.config` 中：Dropbear、dnsmasq、firewall4/nftables、odhcp6c/odhcpd-ipv6only、netifd、PPP/PPPoE及基础系统 | 不写在 `my_packages` 中也可能被安装。现存 IB 是之前验证用的非完整工作副本，不冒充本轮重新验证过的官方归档 |
| 默认 profile | `.profiles.mk` 的 Generic EFI Boot，主要是多平台网卡/PHY/watchdog/GPIO/I2C等 kmod 与 partx-utils | 空 `PROFILE=""` 不能推导为“无默认包”；现存 Makefile把默认包、profile包、用户包合并。N1硬件适配仍由后续 ophub 打包替换内核/模块完成 |
| 依赖引入 | ddns-scripts、frpc/frps、miniupnpd、etherwake、rpcd、库及解释器等 | 已核查部分 LuCI Makefile，未对新组合运行 solver；不能将源码依赖推导写成已求解的完整闭包 |
| 后续必须加入 | OpenClash/mihomo、Tailscale及出口规则 | 不在这份上游显式选择中，不能宣称原版镜像已经包含 |
| 打包覆盖层 | `remake`、`common-files`、首次启动及升级脚本 | 包列表不能覆盖这层行为；如 Docker 被重新启用、IRQ脚本、扩分区和swap |

固定版本依据见上文两个 commit 的源码链接。官方 LuCI/packages 的补充依赖与默认配置链接采用 `openwrt-25.12` 分支，是本轮读取时的证据，不是已锁定的未来 APK 元数据。实际是否安装成功、最终版本/依赖、服务自启和监听地址均须在后续冻结输入求解及成品检查中确认。

### 可选网络与管理应用的取舍

下表“攻击面”描述安装并启用相应功能后的能力，不是对当前 N1 的端口扫描结果。除明确引用的配置外，端口仅为常见协议/程序约定；监听地址、自启与认证必须查最终配置，不能凭包名认定公网开放或安全关闭。

| 应用及来源 | 用途、场景与进程/攻击面 | 宝盒依赖及不安装影响 | 建议 |
| --- | --- | --- | --- |
| Docker：docker、dockerd、docker-compose、containerd、runc、tini，脚本显式；dockerman及中文，配置显式 | 在N1跑容器/NAS等额外服务；dockerd/containerd常驻，通常本地Unix socket，容器可新增端口、网桥、NAT和高权限，能访问daemon常接近root；不能假定默认开放2375 | 非宝盒声明依赖。dockerman还依赖ttyd；删菜单不足以删引擎，反过来保留菜单可能重新拉回它们。不装失去容器，不影响所需原生代理/VPN应用 | **用户已接受不装整套**；共享库只在无剩余依赖时移除 |
| DDNS：luci-app-ddns → ddns-scripts | 公网IP变化时更新域名；周期脚本出站查询IP及调用供应商API，保存API凭据；通常不是入站服务器 | 非宝盒依赖；不装失去自动更新自己的域名，不影响一般DNS解析、订阅下载或Tailscale | **建议不装**，除非确有公网域名更新需求 |
| FRP客户端：luci-app-frpc → frpc | 主动连接自有FRP服务器，把家中端口发布出去；frpc常驻、持有token，可能有本地代理/管理监听；即使只出站也可暴露内网服务 | 非宝盒依赖；不装不能用FRP穿透。Tailscale可满足已授权成员远程访问，但不等价于给任何公网访客发布服务 | **建议不装**；需要公网发布时单独选择 |
| FRP服务端：luci-app-frps → frps | 自己充当FRP中转，接收客户端及访客；常驻、多个TCP/UDP/HTTP监听。所读配置以frps用户运行、bind_port=7000，非默认root；暴露面仍大 | 非宝盒依赖；家中N1做出口节点一般不需兼做公网中转 | **建议不装**，已有Tailscale并不需要它 |
| UPnP：luci-app-upnp → miniupnpd | 为游戏/主机自动创建端口映射；常驻，SSDP UDP1900、HTTP控制及可能PCP/NAT-PMP UDP5351，能改NAT/防火墙映射 | 非宝盒依赖；旁路由一般不是公网NAT网关，不装不影响Tailscale自己的NAT穿透，只失去这个设备提供的UPnP映射服务 | **建议不装** |
| 网页终端：ttyd脚本显式、luci-app-ttyd配置显式 | 浏览器交互shell，ttyd为额外Web/WebSocket服务，常见7681；所读配置绑定`@lan`、执行`/bin/login`，init默认enable=1，不能当作只装菜单、默认不监听，也不能仅以LuCI登录替代独立终端认证 | 非宝盒依赖；dockerman依赖ttyd，但Docker已排除。不装仍有SSH、LuCI和宝盒上传升级 | **建议不装程序/菜单/中文** |
| WoL：luci-app-wol → etherwake | 从页面发魔术包唤醒内网电脑；按需短进程/raw网络发包，无独立常驻监听 | 非宝盒依赖；不装只失去网页远程唤醒入口 | **用户可选，默认建议不装**；收益小于移除常驻服务 |
| Wi-Fi/mesh：wpad-mesh-openssl、hostapd-common、iw/iwinfo及brcm/cfg80211/mac80211 kmod，脚本显式 | 当AP/无线客户端/mesh；配置后wpad/hostapd处理无线认证和管理帧，高权限控制无线，不等于普通TCP监听 | 非宝盒声明依赖；纯有线N1可不选无线应用，但模块/固件跟完整ophub硬件栈保留，不做第二轮深裁剪；先确认是否需要N1无线 | **用户可选；纯有线建议不选无线应用**，求解确认无替代包重新拉入 |
| 蜂窝与拨号：comgt/comgt-ncm、uqmi、wwan、usb-modeswitch、PPP/PPPoE及LuCI 3g/ncm/qmi/ppp协议 | USB上网卡、4G/5G备网或PPPoE拨号；多为按需辅助程序，连接后有pppd等进程，操作modem/网络设备 | 非宝盒依赖；现网旁路由不拨号可不装，但可能降低今后更换用途的便利；保留内核模块不意味着保留这些应用 | **无蜂窝/拨号需求则建议不选** |
| 其他隧道协议：luci-proto-openconnect/ipip/relay等，脚本显式 | 在LuCI配置特定WAN/VPN/桥接；协议前端不等于已启用VPN守护进程，具体后端由各包依赖决定 | 不属于宝盒升级依赖；不装失去对应配置入口，不能据菜单有无判断所有隧道功能 | **仅保留实际需要的协议，IPv6基础支持先保留** |
| Samba/ksmbd/NFS/FTP、DLNA、打印与下载服务 | 局域网共享磁盘/媒体、下载任务；启用后有SMB TCP445、NFS TCP/UDP2049及RPC、FTP/下载RPC/peer监听等，访问文件/磁盘 | 已读显式清单未选择Samba/ksmbd/aria2/Transmission/miniDLNA等；不能把Btrfs工具、curl/wget、Git或“含NFS模块”说成已装共享服务器。尚未验证最终依赖闭包/全部overlay | **不主动加入**，不提供NAS、媒体库、打印或下载服务；后续成品确认未意外引入 |
| 额外VPN/代理：OpenVPN、WireGuard服务端、SoftEther、Shadowsocks、SmartDNS/Unbound等 | 独立隧道/代理/解析器，会增加进程、配置和可能监听；其存在于配置注释并不表示安装 | 未被所读上游显式选择；Tailscale所用WireGuard技术不要求额外开一个WireGuard服务端，OpenClash也不要求另装Shadowsocks服务器 | **不额外加入**，只保留下表已需的OpenClash/Tailscale/DNS |

依赖原文：[dockerman](https://github.com/openwrt/luci/blob/openwrt-25.12/applications/luci-app-dockerman/Makefile)、[DDNS](https://github.com/openwrt/luci/blob/openwrt-25.12/applications/luci-app-ddns/Makefile)、[frpc](https://github.com/openwrt/luci/blob/openwrt-25.12/applications/luci-app-frpc/Makefile)、[frps](https://github.com/openwrt/luci/blob/openwrt-25.12/applications/luci-app-frps/Makefile)、[UPnP](https://github.com/openwrt/luci/blob/openwrt-25.12/applications/luci-app-upnp/Makefile)、[WoL](https://github.com/openwrt/luci/blob/openwrt-25.12/applications/luci-app-wol/Makefile)、[ttyd配置](https://github.com/openwrt/packages/blob/openwrt-25.12/utils/ttyd/files/ttyd.config)/[init](https://github.com/openwrt/packages/blob/openwrt-25.12/utils/ttyd/files/ttyd.init)、[frps配置](https://github.com/openwrt/packages/blob/openwrt-25.12/net/frp/files/frps.config)。这些源码不代替本次实际APK的依赖核验。

### 必需保留的服务也要限制暴露面

| 组件/来源 | 用途、进程与权限 | 保留边界 |
| --- | --- | --- |
| LuCI、uhttpd、rpcd、cgi-io、ubus/ucode，脚本/依赖 | Web管理与宝盒RPC；uhttpd通常HTTP/HTTPS，rpcd执行高权限配置/升级，宝盒无须另开独立Web服务器 | **保留**；管理面只向可信LAN/Tailscale授权来源开放，不开放WAN或自动转发。HTTPS/认证及实际监听仍需成品核验 |
| Dropbear，官方默认 | SSH管理/排错，通常TCP22，高权限登录；客户端工具不等于额外SSH服务器 | **保留**；保留主机身份与授权密钥，禁公网暴露，不能以删SSH代替缩小服务攻击面 |
| 晶晨宝盒及中文，脚本显式 | 完整系统/内核/插件更新、备份、安装等管理员操作；通过已有LuCI/rpcd执行root级脚本，能格式化/写盘/重启 | **完整保留**；不是低权限状态页面。独立换核、eMMC和插件自更新风险另见下节，不冒充已适配/实测 |
| APK与luci-app-package-manager，系统/配置 | 安装更新用户空间软件，按需联网与执行安装脚本；LuCI菜单没有自己的常驻网络端口 | **保留**，不用删除数据库或force绕过依赖来换取瘦身；官方签名仓库策略与第三方自更新不同 |
| OpenClash＋mihomo，必须另加 | 订阅、分流、DNS/透明代理；core常驻，按配置监听DNS/代理/controller，控制路由/TUN/防火墙，需要高权限 | **保留**；controller和DNS尽量本机/授权来源，不能照搬可被LAN匿名访问的默认值；不得将真实订阅、认证或core state入仓 |
| Tailscale，必须另加 | tailscaled常驻、TUN与出口转发、UDP打洞和HTTPS控制/DERP，本地管理socket；exit-node需要转发/防火墙权限 | **保留**；只提供既定tailnet出口。Tailscale SSH是另外可选功能，不默认因装tailscaled而开启；身份/preferences继续私密保留 |
| dnsmasq，官方默认；是否换full变体待依赖确认 | 本机解析/代理DNS衔接；DNS TCP/UDP53，若启用DHCP还会处理UDP67 | **保留DNS，loopback监听，禁DHCP**；OpenClash未开时不能只指向不存在的7874上游 |
| firewall4/nftables＋LuCI firewall，默认/配置 | 出口转发、隔离、include规则；通过内核过滤，不是额外Web服务 | **保留**，不因“有主路由”而删；核对OpenClash/Tailscale规则与原有自定义规则 |
| odhcp6c/odhcpd-ipv6only，官方默认 | 前者为IPv6客户端，后者可提供IPv6 RA/DHCPv6；不是两个相同服务 | IPv6栈先保留，但**旁路由RA/DHCPv6服务禁用**，不能把默认router配置接入现网；是否不安装服务端后续求解决定 |
| netifd/procd/logd/cron/时间同步、CA与随机数、UCI等基础 | 网络/服务生命周期、日志、计划任务、TLS与时间；部分常驻但不属于多余应用，NTP是否作为服务器取决于配置 | **保留基础系统与UTC+8**，不为减少端口误删DNS/时间/熵源；核对cron中没有残留已删除服务 |

### 工具与硬件组件不按“有二进制就删除”处理

| 组及显式选择示例 | 用途与后台行为 | 建议 |
| --- | --- | --- |
| 宝盒声明依赖：bash、blkid、block-mount、curl、dosfstools、e2fsprogs、fdisk、jq、losetup、lsblk、parted、perl、pv、uuidgen，加luci-base/rpcd/rpcd-mod-ucode | 磁盘识别/格式化/备份/下载及RPC。多为按需命令，不各自开端口；破坏能力来自管理员调用。Perl并非只因某个可选应用而存在 | **保留**，不能为移除Docker顺带递归删除 |
| Btrfs及归档：btrfs-progs、tar/bsdtar、gzip/pigz、bzip2、xz、zstd、unzip/ziptool | 根分区、快照、镜像解压、配置备份；无独立常驻监听 | **保留**，虽未全部写入宝盒Makefile，原生功能确实使用；不开展工具瘦身 |
| 其他文件系统/磁盘工具：exfat-mkfs、f2fs-tools/f2fsck/mkf2fs、xfs-fsck/xfs-mkfs、resize2fs、tune2fs、dumpe2fs、e2freefrag、mount-utils、blockd | 格式化/检查/自动挂载、eMMC共享分区格式选择；blockd可为后台挂载组件，其余多为按需命令 | **随完整宝盒/上游保留**。未打算用eMMC不等于这些都能安全删，先不裁依赖外的功能工具 |
| 系统/文本工具：attr/chattr/lsattr、bc、gawk/getopt、coreutils及base64/nohup/truncate、lscpu、rename、which/whereis、jshn、iconv、Perl子模块和JSON/LuCI库 | 脚本/界面运行支撑，多为按需工具或库，不是对应数量的守护进程 | **先保留**，只移除已确认无人使用的应用专属依赖，避免无收益的深度裁剪 |
| curl/wget-ssl/uclient-fetch、openssl-util、Git、CA/TLS库 | 更新/订阅/证书及规则获取客户端，通常仅出站；Git包不等于Git服务器 | **保留升级/应用实际需要的工具**，不为禁止下载服务器而删除它们；Git是否仍需可后续核查OpenClash脚本，无需为本轮冒险删 |
| coremark，脚本显式 | CPU跑分，执行时满载，无网络监听；所读官方Makefile仅安装`/bin/coremark`，没有init或每日cron。已读ophub启动脚本亦未发现调度，不能称“默认每日跑分服务” | **建议不选**，不影响宝盒升级；安全收益低，主要少装无用工具 |
| acpid，脚本显式 | ACPI电源事件守护，通常非TCP服务，对ARM N1需求未确认；不属于宝盒声明依赖 | **可不选，须成品/启动确认**，不把它与N1关机必然绑定 |
| ophub完整kernel/initrd/DTB/modules和firmware | 驱动/TUN/netfilter/文件系统等，模块有潜在内核攻击面，但并不都加载或开启服务 | **保留配套整树**；不重新回到35模块裁剪，也不宣称所有官方kmod包因此ABI兼容 |

打包脚本不全由包管理器控制。[start_service.sh](https://github.com/ophub/amlogic-s9xxx-openwrt/blob/6e9490970d9c8971a913f1315c0ef3e3ce2f82b4/make-openwrt/openwrt-files/common-files/etc/custom_service/start_service.sh) 会条件启动`balethirq.pl`、板型灯/风扇脚本、扩分区，已有P4 swapfile时通过loop启用swap；OpenVFD默认开关为no。这些不是新的Web应用，但属于root启动行为，最终N1 overlay是否带入及运行需检查，不为本轮应用取舍改它们。coremark依据：[官方Makefile](https://github.com/openwrt/packages/blob/openwrt-25.12/utils/coremark/Makefile)。

### 原版宝盒的安全边界不会被删应用自动解决

- [RPC ACL](https://github.com/ophub/luci-app-amlogic/blob/006da042e401d381f793f48c4db0fbf3db7106ab/luci-app-amlogic/root/usr/share/rpcd/acl.d/luci-app-amlogic.json) 将升级、安装、上传、快照和关机等高权限方法交给获授权的LuCI会话。这不是已确认的未授权漏洞，但取得管理员会话意味着可执行写盘操作；隐藏菜单也不等于撤销RPC能力。
- [插件更新/上传安装](https://github.com/ophub/luci-app-amlogic/blob/006da042e401d381f793f48c4db0fbf3db7106ab/luci-app-amlogic/root/usr/share/rpcd/ucode/luci.amlogic#L374-L458) 对APK使用`--allow-untrusted --force-overwrite`；[下载helper](https://github.com/ophub/luci-app-amlogic/blob/006da042e401d381f793f48c4db0fbf3db7106ab/luci-app-amlogic/root/usr/share/amlogic/amlogic_check_plugin.sh) 从GitHub release下载，已读路径未见独立签名/摘要校验。HTTPS传输不等于已验证的包发布者签名。保留原版入口不代表其自更新符合现有构建时冻结/签名策略；建议默认通过整套固件更新宝盒，独立自更新需单独评审，不静默改上游。
- 原版配置仍指向通用ophub固件仓库/标签，**尚未落实防误刷保证**。后续选包镜像必须持续提供同系列下载来源/标签或人工上传，并验证默认入口不推荐通用固件；改一个URL仍不能提供密码学profile认证，也不能防管理员主动选错镜像。
- [eMMC安装器](https://github.com/ophub/luci-app-amlogic/blob/006da042e401d381f793f48c4db0fbf3db7106ab/luci-app-amlogic/root/usr/sbin/openwrt-install-amlogic) 识别`mmcblk*boot0`后写内部盘，独立换核则更新boot/DTB/modules及可选bootloader。均非本项目已实测路径，不能当作USB卡完整升级的按钮别名；保持完整宝盒同时接受这些高权限功能存在，不代表授权执行。
- 无需启用长期快照。保留宝盒快照功能和Btrfs工具不等于部署快照计划，也不是断电恢复保证。

本轮推荐组合尚未落地。后续先只改变应用选择及必要默认配置，求解并核对包含清单/不含清单、首启及升级后启用状态，再验证管理面与DNS边界；不以默认停用或防火墙遮挡代替已决定的不安装。身份/配置保留及原版备份缺口见下文，仍需实测，不能承诺原版自动完整迁移。

## 应用最小化优先于裁剪系统基础

[imagebuilder.sh](https://github.com/ophub/amlogic-s9xxx-openwrt/blob/6e9490970d9c8971a913f1315c0ef3e3ce2f82b4/config/imagebuilder/imagebuilder.sh#L199-L231) 有硬编码基础包，另加 [config/imagebuilder/config](https://github.com/ophub/amlogic-s9xxx-openwrt/blob/6e9490970d9c8971a913f1315c0ef3e3ce2f82b4/config/imagebuilder/config) 的选中项。不存在一个“无 Docker/最小版”workflow 开关；仅取消 luci-app-dockerman 的配置也不会取消硬编码的 docker/dockerd/containerd。

| 组件 | 最小建议 | 不能省略的边界 |
| --- | --- | --- |
| 晶晨宝盒、LuCI/rpcd、APK/仓库、完整配套 ophub kernel/initrd/DTB/modules | 沿用上游，不裁剪功能或数据库 | 宝盒依赖 bash、blkid、block-mount、curl、dosfstools、e2fsprogs、fdisk、jq、losetup、lsblk、parted、perl、pv、uuidgen、rpcd-mod-ucode；另保留 Btrfs 工具、解压工具 |
| Docker/dockerman/containerd/runc/tini/compose | 推荐在这个系列每份镜像中不安装应用栈，而不是只 disable 一次 | 宝盒 Makefile 不依赖 Docker；扩分区可在无 dockerd 时跳过 Docker 段。升级器仍建 docker 目录/链接并可能留下调用不存在 init 的错误，不能称零残留、零风险；需要后续构建/启动验证依赖闭包 |
| ddns、frpc/frps、UPnP、ttyd | 按最新减少攻击面目标，建议不安装应用及其 LuCI/i18n，待用户审阅 | 均不是宝盒声明依赖；ttyd 非 Web 升级必要。停用不等于卸载，不影响仍需保留的 SSH/Web 管理；最终移除依赖由 solver 判断，不手动递归删库 |
| WoL 菜单、其他主题/翻译 | 不需要可不选 | WoL 通常不是常驻服务，禁自启没有相同含义；先不做主题精简更省改动 |
| OpenClash/mihomo、Tailscale、firewall/DNS、相关工具/模块 | 必须另行加入并保证以后镜像仍包含 | 该上游 ImageBuilder 默认选包不含 OpenClash/Tailscale，不能以“上游兼容”推断开箱已有出口功能；配置在但程序不在不能工作 |

Docker 是特别例外：[openwrt-tf L130-L168](https://github.com/ophub/amlogic-s9xxx-openwrt/blob/6e9490970d9c8971a913f1315c0ef3e3ce2f82b4/make-openwrt/openwrt-files/common-files/usr/sbin/openwrt-tf#L130-L168) 对存在的 dockerd 在扩分区后重新 start/enable；[updater L679-L694](https://github.com/ophub/luci-app-amlogic/blob/006da042e401d381f793f48c4db0fbf3db7106ab/luci-app-amlogic/root/usr/sbin/openwrt-update-amlogic#L679-L694) 注入首启 rc.local 包装，再 enable/start dockerd/dockerman。故原版“保留 Docker 但永久仅停用”无法由现有设置保证。若坚持安装它，须接受升级后可能先启动，或另行评审小范围上游行为修正；本轮不改脚本，也不设计替代后端。

## 包管理可保留，但不能承诺任意官方 kmod 可安装

上游保留正常 userspace 包管理，25.12.6 使用 APK；不是旧教程里的所有 opkg 命令都适用。普通用户空间应用可使用对应发行版/架构仓库和正常依赖校验；第三方 OpenClash仍需兼容 APK 来源/依赖。

同时，[remake L914、L961-L981](https://github.com/ophub/amlogic-s9xxx-openwrt/blob/6e9490970d9c8971a913f1315c0ef3e3ce2f82b4/remake#L914-L981) 仍用 ophub 模块替换官方 `/lib/modules`。本地已审计25.12.6官方 kmod feed 为6.12.112 ABI，而现有 ophub 是6.12.120；保留全部 ophub 模块不会将官方 kmod ABI 自动变匹配。推荐使用该 ophub 构建自带的配套模块，整体内核更新走宝盒整套 boot/DTB/modules；不要用 force-depends/覆盖或假注册绕过版本。完全自由的官方内核/kmod feed 兼容不是这条上游打包路线已提供的保证。

## 上游保留配置不是自动语义迁移或重装全部应用

[openwrt-backup](https://github.com/ophub/luci-app-amlogic/blob/006da042e401d381f793f48c4db0fbf3db7106ab/luci-app-amlogic/root/usr/sbin/openwrt-backup#L11-L86) 默认保留整个 `/etc/config`、Dropbear、shadow、rc.local、cron、OpenClash 多个数据目录、`/etc/tailscale` 等。非空 `/etc/amlogic_backup_list.conf` 替代默认列表，**不是自动追加**；可以用宝盒原生列表配置必要路径，不需要自建迁移后端。

[updater L599-L618](https://github.com/ophub/luci-app-amlogic/blob/006da042e401d381f793f48c4db0fbf3db7106ab/luci-app-amlogic/root/usr/sbin/openwrt-update-amlogic#L599-L618) 调用新镜像的 backup helper，但其绝对 `/etc/...` 路径读取运行中系统；恢复后重新使用新系统 fstab、LuCI 与 rpcd 配置。以下不能承诺自动完整保持：

- 网络/SSH、订阅/覆写/认证通常在所列 UCI/Dropbear/OpenClash数据中；实际目录及版本兼容仍需检查，不能把目录命中等同运行结果。
- Tailscale 官方分支 init 默认状态为 `/etc/tailscale/tailscaled.state`，且可由 `tailscale.settings.state_file` 改写。默认路径被备份，其他路径必须加入列表；state通常携带身份/偏好，但正在写入时直接 tar 没有一致性保证，不自动保证免重登。
- `/etc/nftables.d`、额外 `/etc/firewall.*.nft`、自定义 UID/GID 映射、`/etc/rc.d` 启用链接没有被默认完整覆盖。保留 firewall UCI 不表示 include 文件也在；保留配置不表示服务启用状态被保留。
- 备份不会重新安装所有原有用户包，不能把旧 APK 数据库恢复到新系统冒充安装。每次镜像仍须包含 OpenClash、core及 Tailscale；用户后装应用可能须重装。
- 不提供逐项 schema 合并。整份旧 `/etc/config` 会带入旧 DNS/防火墙语义，特别是 OpenClash残留7874上游与代理未启用的组合。同一发行版降低风险，不消除它。

最小做法是首次迁移时建立并验证原生备份列表，以后同系列镜像继续带必要应用、服务基线和相同路径；升级后仍核对服务启用、DNS及出口规则。不再承诺“任意版本升级无需任何检查/手工修复”。

## 当前系统按一次重刷与一次迁移规划

现有源码的两分区/无 updater/APK/resize 合同不满足上游升级。理论上可现场补工具再扩分区，但这是额外在线改盘迁移，不是已验证的原生升级；不建议作为最小方案。本阶段规划为**一次外部重刷兼容镜像和一次选择性迁移**，不是现在授权执行。当前设备未读，若以后发现布局已不同须重新核验。

首次迁移先在本机私密位置备份必要网络/SSH身份、OpenClash配置/订阅/认证/规则、Tailscale state和UCI、自定义nft规则/owner映射、服务启用信息；不要入仓、打印秘密或把旧 `/etc` 整包盖回。首次启动应隔离现网，核对 P3/P4 扩分区完成，再设置旁路由 DHCP/RA 禁用、DNS监听和管理认证。OpenClash/Tailscale出口需要可恢复的启用策略及防火墙/转发/sysctl配合，不只是安装包；还需防止二者与Docker等网络链冲突。UTC+8继续保留。

迁移完成且验收后，未来标准步骤才是：

1. 选同一25.12.6应用组合的 s905d/N1 ophub格式 `.img.gz`，核对来源/校验和。若用 fork 最小应用组合，通过宝盒原生下载站点/标签设置指向该系列，或手动上传；原版通用在线镜像可能重新带回Docker、遗漏OpenClash/Tailscale。
2. 下载一份私密配置备份，核对原生备份列表、P4空间、P2/P3挂载和BOOT；安排出口中断窗口，确保状态备份一致。
3. 在“手动上传更新/在线下载更新”里做**完整系统升级**，勾选保留配置；不要选“安装 OpenWrt至eMMC”。采用原脚本切另一根分区并更新BOOT、重启。
4. 重连后核对新根UUID/内核、包和配套模块、SSH身份、网络、时间、DNS、OpenClash/Tailscale身份与出口、自定义隔离规则、服务启用和非必要监听。通过后才能把这条卡上路径视为实测支持。

理论上以后无需拔卡重刷，但首次卡上升级/重启验收尚未进行，不能预先保证每次成功，也不保证长期跨分支配置兼容。宝盒内核独立更新/eMMC功能仍原样存在，不能将它们的支持范围和风险与已验证的整套卡升级混为一谈。

## 已确认取舍与后续验收

已决定：上游兼容布局、原版宝盒、配套完整模块、保留25.12.6/OpenClash/Tailscale/DNS、接受一次重刷/迁移、不安装Docker应用栈。不再重复索取这些取舍，也不恢复已拒绝的专用后端。

其余应用已确认：不装DDNS、frpc/frps、UPnP、ttyd和CoreMark；不增加文件共享/下载/额外VPN服务器；保留WoL，不选无线及蜂窝/拨号前端，保留完整配套内核模块。宝盒工具依赖、APK、SSH/LuCI及基础系统继续保留。无需用户提供密钥/订阅/state，也无需作eMMC安装决定。

后续验收顺序：完整镜像构建/静态检查 → 首次重刷与一次选择性迁移 → 隔离首启及P3/P4/空间/UUID核验 → 同系列卡上完整升级。需要读设备时先报告板型、mount/UUID/父盘、分区/空间、RAM及工具/配置路径的只读范围，不读秘密内容。实际刷卡、改盘、服务变更、重启和联网出口验收均需另行授权。

本轮有本地源码改动，必须区分包级/普通目录 finalizer 测试与完整镜像/ARM验收。`git diff --check`不能替代运行验证。`UPGRADE.md`和其余修改仍未提交。以下仅保留被拒绝方案的历史证据，不再作为执行计划。

---

# 历史：已拒绝的 N1 专用升级后端方案

Status: rejected by the user. No updater, LuCI integration or upgrade artifact
was implemented. The following original assessment is historical, not a pending
request for approval and not the current recommendation.

## Upstream cannot be installed unchanged

Reviewed ophub/luci-app-amlogic main at
`006da042e401d381f793f48c4db0fbf3db7106ab` on 2026-12-03 (Asia/Shanghai).
Source: https://github.com/ophub/luci-app-amlogic/tree/006da042e401d381f793f48c4db0fbf3db7106ab

The local fork HEAD and the publicly queried origin main are both
`298008d854eed316ce5c0a1143c545ccc5f5eae7`. Six pre-existing modified files remain
uncommitted: build.py, userspace.py, test_userspace.py, README.md, root AGENTS.md
and the checking-n1-userspace skill. This assessment does not replace them.

| Observed source contract | Conflict with this N1 build |
| --- | --- |
| `openwrt-update-amlogic` chooses the opposite P2/P3 root, formats it and switches boot UUID | `remake:make_image` creates only P1 BOOT and P2 Btrfs ROOTFS; there is no alternate root |
| Updater changes directory to `/mnt/<disk>4/`; RPC upload path also selects P4 | This build has no P4 and deliberately disables automatic extra partition creation |
| Updater accepts `sdX` as USB, as well as SD/eMMC | USB reader naming is supported upstream, but does not remove its P3/P4 requirements; actual live topology is unverified |
| Default config points at `ophub/amlogic-s9xxx-openwrt` and `OpenWrt_lede_` | It can select generic firmware, not this fork's N1 profile |
| `openwrt-backup` includes all `/etc/config/`, rc.local, cron and many application trees | This would restore obsolete system configuration and does not express selective N1 migration |
| RPC implements plugin, kernel, firmware, install, rescue and snapshot operations | Hiding menu items alone would leave callable dangerous methods |
| Plugin APK update/install invokes `apk ... --allow-untrusted --force-overwrite` | Runtime APK/database are intentionally removed after swapping the official kernel; package updates must remain build-time only |
| Makefile pulls partitioning/formatting tools, Perl and other dependencies | Installing the full upstream package expands the slim runtime beyond its required upgrade function |
| Updater may write Android/mainline bootloader, changes mount defaults and adds Docker startup | These are outside USB-reader whole-system upgrade and conflict with this profile's boot/network/service policy |

The updater's existing success path requires a spare root partition even with
configuration restoration disabled. Removing only that test is unsafe: copying
over the executing root can mix old executable mappings with new files/libraries.
It is not an acceptable single-root upgrade implementation.

Current N1 artifact output is a full `.img.gz` plus unsigned `sha256sums` and
provenance, uploaded as an Actions artifact with three-day retention. There is no
dedicated authenticated runtime upgrade bundle, updater trust anchor or published
N1 update catalog. Merely changing the upstream repository URL does not supply
these contracts. A checksum supplied alongside a file detects corruption, not
independent publisher identity.

## Recommended route requires an N1-specific upgrade backend

Keep P1/P2 and the user's no-A/B, no-long-term-snapshot policy. Reuse the reviewed
upstream LuCI JS/ucode integration pattern and useful presentation components,
but ship an explicitly labelled N1 restricted edition, not the full stock plugin.
Use a single-use RAM upgrade environment to replace the existing root only after
leaving it, then update BOOT with a matching kernel/initrd/DTB. Do not retain the
old root as a rollback slot, repartition the card or touch bootloader sectors.
Loss of power after destructive work can require external reflashing.

This is a new backend, not a small patch of the upstream dual-root updater.
The material decision is whether this reduced reuse meets the requested
"Amlogic toolbox" integration. Do not silently substitute it for the stock
toolbox. The alternative of installing stock upstream needs a P3/P4 layout and
dual-root switching and is not recommended under the user's stated constraints.

Proposed boundaries if this route is accepted:

- Only manual upload of an N1 upgrade bundle initially. No generic firmware
  discovery, kernel-only update, APK/IPK install, plugin self-update, CPU tuning,
  eMMC installation/rescue, partition repair or snapshots, in UI **and backend**.
- Bundle contains the finalized N1 root tree and its matching boot tree, a
  versioned N1 profile/migration contract, size limits and payload hashes. Validate
  release/architecture, N1 DTB, module/boot manifest consistency and forbidden
  files, not just filenames or a user-editable profile string. Do not run package
  scripts or install official kmods on the device.
- For a first local-upload version, require the administrator to supply the
  expected bundle SHA256 from the separately reviewed build output. State clearly
  that this is not publisher-signature authentication. No automatic online update
  until a separate publishing/trust mechanism is chosen; no private key in Git or
  firmware and no improvised ephemeral key trusted by the target.
- Resolve the running root and BOOT to partitions of the same USB parent through
  mount information and sysfs. Never assume `/dev/sda`, infer target from the
  uploaded filename, or accept eMMC as a fallback. Refuse unexpected layouts.
- Stop if upload/staging/migration/RAM space is insufficient, before changing
  services or filesystems. Do not stage an uncompressed full raw disk image in
  memory by default. Exact memory thresholds depend on measured bundle sizes and
  the runtime environment, not a guessed N1 capacity.
- Quiesce state writers, freeze the allowlisted state, enter a self-contained RAM
  environment with all binaries/libraries and required storage support, release
  the old root, replace root/boot, restore selected state and reboot. Failures
  before the destructive boundary must not mutate the running installation.
- Preserve the target filesystem identity or consistently rewrite only generated
  root references. Never carry the old fstab wholesale or write boot environment.
- Generate bundle/provenance from the post-finalizer tree, not the generic
  ImageBuilder tarball. Keep the existing current official APK/same-version
  kernel verification and independent N1 module checks unchanged.

This source removes runtime updaters, and the historical report describes an
installation from that policy. The current device was not inspected. For an
installation without an updater, first adoption needs an explicitly authorized
one-time SSH bootstrap or a new image; future Web upgrades can then carry their
own updater forward. This assessment does not deploy either.

## Migration must preserve identity without restoring the old system tree

The migration is part of every supported upgrade, not an optional manual backup.
Use an explicit schema/allowlist, retain permissions, reject escapes through
symlinks/hardlinks and never emit secret values in reports or logs.

| State to carry | Boundary |
| --- | --- |
| Network, SSH access, Dropbear host keys and authorized keys | Allowlisted network/dropbear configuration; merge root password field into the new shadow rather than copying passwd/group/shadow wholesale |
| OpenClash subscription, overwrite/auth settings, chosen config and custom rules | Carry application UCI data and reviewed data directories; keep the newly built core/init scripts rather than old binaries or entire `/etc/openclash` |
| Tailscale identity and preferences | Use the pinned package init/UCI state-directory contract, not a guessed `/var/lib` location; stop the daemon before copying; never request or print the state contents |
| Firewall/custom rules | Carry reviewed user-owned rule files and include declarations; preserve coherent owner/group identifiers if rules depend on them, without replacing the entire new account database |
| Service enablement | Record enabled/disabled state for surviving services, recreate links using new init metadata; never copy old rc.d wholesale or start services during host-side validation |
| Hostname, timezone/NTP and relevant LuCI authentication | Migrate reviewed settings with new defaults as the base; keep the established UTC+8 policy unless intentionally changed by the user |

Do not migrate old APK registrations, modules, boot payloads, init scripts,
generated caches, all of `/etc/config`, fstab, resolver symlinks or rc.local by
default. OpenClash's persisted runtime DNS takeover needs explicit handling: a
disabled proxy must not leave dnsmasq pointing only at an absent core. Preserve
the no-DHCP/RA and loopback-only DNS safety contract. Unknown custom paths must be
reported by path only and reviewed before destructive upgrade, not silently lost.

## Local tests required before offering a destructive entry point

The following are a test plan, not executed upgrade tests:

- Bundle positive/negative controls: valid N1; generic ophub image; wrong release,
  architecture, module manifest or DTB; modified/truncated payload; absolute/path
  traversal/duplicate members and escaping links; unknown migration schema.
- Migration with entirely synthetic credentials/state: changed root password,
  host keys, OpenClash subscribe/overwrite/auth/custom data, configured Tailscale
  state path, rule owner/group and enabled/disabled services. Assert their
  observable preservation and that new binaries/defaults/remaining accounts win.
- DNS cases: direct upstream; proxy enabled with takeover; proxy disabled with
  residual takeover. Never restore an unusable resolver just to preserve bytes.
- Target detection fixtures: USB microSD `sda1/sda2`, another USB disk present,
  renamed device, mismatched BOOT parent, overlay/missing mount, eMMC and unexpected
  partitions. Unsupported targets must fail without invoking a writer.
- Missing tools, insufficient RAM/disk, concurrent requests and changed staged
  content must fail before the destructive boundary. A dry run must not stop
  production services, mount, format, reboot or open a block device for writing.
- Disposable regular-file root/boot fixtures exercise the actual migration and
  payload replacement code and inject failure at each phase. Do not claim they
  validate pivot/unmount, ARM execution, power-loss recovery or bootability.
- Exercise the restricted Web page with the real LuCI/rpcd workflow when available;
  test both ACL denial and direct RPC rejection for every prohibited operation.
  Render and inspect upload/check/rejection/progress states, not just JS syntax.
- Real-device read-only inventory and later upgrade/boot acceptance remain separate
  gates; neither is authorized by this assessment.

## Observed validation and delivery state

WSL ran the existing suite: 31 discovered, 26 passed, five explicitly skipped
because `N1_TEST_APK` was not configured. This is a baseline check only; it does
not re-establish the previous full 31-test host-APK result or test an updater.
`git diff --check` passed. No feeds refreshed, packages added, source locks changed,
images built, Actions triggered, secrets read or N1/disk operations performed.

Before any later read-only N1 inventory, report the proposed scope: board model,
mount/source/UUID/parent/type, free RAM/storage, available upgrade tools and init
script state-path declarations. Do not read private keys, subscriptions or
Tailscale state, and do not revive historical network/phone testing requests.
