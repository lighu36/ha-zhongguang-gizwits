# 中广舒适家 Zhongguang (Gizwits) for Home Assistant

<!-- ha-marketplace:exclude-start -->
[![HACS / Marketplace Custom](https://img.shields.io/badge/HACS%20%2F%20Marketplace-Custom-41BDF5.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=lighu36&repository=ha-zhongguang-gizwits&category=integration)
[![Validate](https://github.com/lighu36/ha-zhongguang-gizwits/actions/workflows/validate.yml/badge.svg)](https://github.com/lighu36/ha-zhongguang-gizwits/actions/workflows/validate.yml)
<!-- ha-marketplace:exclude-end -->

把「中广舒适家」App 里的**中广欧特斯家用变频两联供（空气源热泵）外机**接入 Home Assistant：读取水温、制冷剂侧温度压力、压缩机频率等，并可开关机、切换制热/制冷、设定目标水温。

> 非官方项目，与中广欧特斯、机智云（Gizwits）没有任何关系。接口来自对 App 网络请求的观察，厂商随时可能改动。控制的是真实的采暖/制冷设备，请自行评估风险。

English summary: unofficial Home Assistant integration for Zhongguang/Outes air-to-water heat pumps controlled by the "中广舒适家" app (Gizwits). Two transports: **direct local LAN connection to the device** (no cloud, no account) or Gizwits cloud polling (phone + password, tokens renew automatically).

---

## 目录

- [支持的设备](#支持的设备)
- [功能一览](#功能一览)
- [安装](#安装)
- [登录方式](#登录方式)
- [局域网直连（不走云端）](#局域网直连不走云端)
- [使用说明](#使用说明)
  - [实体清单](#实体清单)
  - [控制怎么用](#控制怎么用)
  - [已知限制](#已知限制)
- [排查问题](#排查问题)
- [协议备忘](#协议备忘)
- [版本与更新日志](#版本与更新日志)
- [反馈](#反馈)
- [许可](#许可)

---

## 支持的设备

| 产品 | product_key |
|---|---|
| 中广欧特斯 家用变频两联供 | `2deb4968b90941e1a90efc0f691bf69d` |

本集成针对**散字段主控板**实现：设备不上报打包的十六进制数组，而是逐个上报具名变量（`Slv1_Tao`、`Para_Mode` 等），值已是物理量。

其他走同一个 App 的中广设备也许能连上，但字段名和含义大概率不同，传感器会显示「未知」或数值明显不对。遇到这种情况欢迎提 issue，附上诊断信息。

### 怎么确认自己的设备

设置 → 设备与服务 → 中广舒适家 → 设备 → 点「外机开关」→ 看属性里的 `raw_attrs`。

如果里面是一堆 `Slv1_C1_Ts`、`Data_RoomTemp` 这样的**具名字段**，就是本集成支持的机型。

---

## 功能一览

### 控制

控制实体和线控器一样**分开设定**，不用空调式的 `climate` 温控盘：

| 实体 | 类型 | 说明 |
|---|---|---|
| 外机开关 | `switch` | 开 / 关，写 `Cmd_Power` |
| 运行模式 | `select` | 制热 / 制冷（只切模式，**不顺带开机**），写 `Para_Mode` |
| 目标水温 | `number` | **滑块**，一个实体随模式自动换字段与量程：制热 22–55 °C 写 `Para_HeatSetTemp1`，制冷 10–30 °C 写 `Para_ColdSetTemp1` |

「目标水温」只有一个实体，避免两个温度框来回切：

- 呈现方式是**滑块**（不是数字输入框），0.5 °C 一步，线性拖动
- 上下限跟着「运行模式」自动变：制热 22–55 °C、制冷 10–30 °C
- 只调温度，**不擅自切模式**；超出当前模式限位的写入会被夹到边界，并按 0.5 对齐后再下发
- 属性里能看到 `setpoint_mode`、`raw_field`、`raw_value`、`limit_min` / `limit_max`，方便对照实际下发的字段

范围来自线控器实测（面板可设 40.5，说明支持 0.5 步进）。

### 传感器

40+ 个，按 `raw_attrs` 字段逐项映射，均已与线控器面板对照：

- **水温**：出水、回水、进水、水箱（默认关）
- **制冷剂侧**：吸气温度、蒸发温度、排气温度、翅片温度、排气饱和温度、排气过热度（派生）
- **环境**：室内温度、室外环境温度
- **电气**：母线电压、AC 输入电压、压缩机相电流、IPM 温度、PFC 温度
- **机械**：压缩机频率、直流风机 1/2、制冷/制热电子膨胀阀步数
- **设定值回读**：制热设定水温、制冷设定水温、室内设定温度、水箱设定温度
- **版本**：控制板软件版本、从机软件版本

### 二值传感器

对应线控器「1号机组状态」第 3 页：

压缩机运行、水泵状态、直流水泵、四通阀、增焓电磁阀、除霜、电加热、报警保护、驱动器状态、压缩机过热停机保护、防冻保护、远程关机。

> 线控器上有、但**云端不上报**的项（交流风机、PFC 开关、升频/降频/稳频、油温加热带、底盘电加热）不建实体——建了也永远是「未知」。

### 其它

- token 失效时用保存的账号自动重新登录
- 诊断信息下载（token / 密码 / 手机号 / DID 已脱敏）
- 云端在线状态

---

<!-- ha-marketplace:exclude-start -->
## 安装

本仓库还不在默认目录（catalog）里，需要作为**自定义存储库**添加。

[![在 Home Assistant 中打开本仓库](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=lighu36&repository=ha-zhongguang-gizwits&category=integration)

### Home Assistant 2026.11 及以后（Marketplace）

HACS 已经内置进 Home Assistant，改名 **Marketplace**（设置 → Marketplace），不用再装 HACS，也装不了。

1. 点上面的按钮，确认添加为自定义存储库（类别 **Integration**）。添加自定义存储库需要在 Marketplace 里连接 GitHub 账号。也可以手动添加 `https://github.com/lighu36/ha-zhongguang-gizwits`
2. 下载「中广舒适家」。首次安装不用重启；以后更新会有修复提示，按提示重启即可
3. 设置 → 设备与服务 → 添加集成 → 搜索「中广舒适家」

### Home Assistant 2026.10 及更早（HACS）

1. HACS → 右上角 ⋮ → **自定义存储库**，填 `https://github.com/lighu36/ha-zhongguang-gizwits`，类别选 **Integration**
2. 在 HACS 里搜索「中广舒适家」并下载
3. 重启 Home Assistant
4. 设置 → 设备与服务 → 添加集成 → 搜索「中广舒适家」

### 手动安装

把 `custom_components/zhongguang_gizwits` 复制到 HA 配置目录的 `custom_components/` 下，然后重启。

```bash
# 示例：HA 配置目录为 /config
cd /config/custom_components
# 先备份旧版
mv zhongguang_gizwits zhongguang_gizwits.bak
# 解压新版本到此处，确保路径为 /config/custom_components/zhongguang_gizwits/manifest.json
```

> ⚠️ 解压时注意**不要多套一层目录**。如果变成 `custom_components/zhongguang_gizwits/zhongguang_gizwits/`，HA 会加载失败。
<!-- ha-marketplace:exclude-end -->

---

## 登录方式

添加集成、重新验证、重新配置时都可以选：

| 方式 | 需要什么 | token 失效后 |
|---|---|---|
| **局域网直连** | 设备 IP（会自动发现）；HA 与热泵在同一局域网 | 不涉及，**不需要账号** |
| 手机号 + 密码 | 中广 App「密码登录」用的账号；没设过密码的先在 App 里设一个 | 自动重新登录 |
| 粘贴加密登录请求 | 抓包得到的 `POST app.outes.com/app/smart_home/login/pwd` 请求体（JSON） | 自动重新登录；不保存明文密码；改了 App 密码要重新粘贴 |
| User Token | 抓包得到的 `X-Gizwits-User-token` 请求头和设备 DID | 只能手动再换 |

**自动续期规则**：

- 机智云返回 token 失效（`9004`）时登录一次并重试
- 同一时间只登录一次，两次自动登录至少间隔 **5 分钟**
- **账号或密码被拒会立即停止并要求重新验证**，不会反复尝试，避免账号被锁

账号、密码（或加密串）和 token 保存在 HA 本机的配置条目里（`.storage/core.config_entries`），与其他需要登录的集成一样。

---

## 局域网直连（不走云端）

除了走机智云服务器，还可以让 HA **直接连设备的局域网端口**。两种方式读到的字段名、取值完全一致，所有实体不需要任何改动。

| | 云端 | 局域网直连 |
|---|---|---|
| 依赖 | `api.gizwits.com` 可用 | 只要 HA 和设备在同一局域网 |
| 需要账号 | 是 | **否** |
| 断网 | 不可用 | **可用** |
| 延迟 | 受服务器与网络影响 | 局域网内，通常 < 100 ms |
| 厂商停服 | 失效 | **不受影响** |

### 怎么切换

- **新建**：添加集成 → 选「局域网直连」→ 从自动发现列表里选设备（选不到就手填 IP）。
- **已有条目**：设置 → 设备与服务 → 中广舒适家 → **配置** → 在「连接方式」里改。
  切到局域网会先试连一次，连不上不会保存，原配置保持不变。

### 原理

设备固件里的 GAgent 自带一个局域网服务：

| 端口 | 协议 | 用途 |
|---|---|---|
| UDP 12414 | 二进制 | 设备发现 |
| TCP 12416 | 二进制 | passcode / 登录 / 读状态 / 下发控制 / 心跳 |

集成会取 passcode、登录，然后每 5 秒读一次全量状态，同时监听设备主动上报的增量。心跳 10 秒一次。

> 注：Windows 上把 UDP 发往 `255.255.255.255` 常常出不去，所以发现用的是各网段的**定向广播**（如 `192.168.3.255`），由本机 IP 自动推算。如果自动发现失败，直接手填设备 IP 即可。

### 安全提醒

**passcode 在局域网内不需要任何认证就能取到**，这是 GAgent 的设计。也就是说，任何能连上 12414/12416 的设备都能读取并控制你的热泵。建议：

- 不要把这台设备或这两个端口暴露到公网
- 有条件的话把 IoT 设备放在独立的 VLAN / 访客网络

### 兼容性

本地模式用的是数据点 schema（`product_key` 对应的点位表），字段 id 与名称内置于 `lan_client.py` 的 `DP_ATTRS`。当前只收录了本机型（`2deb4968b90941e1a90efc0f691bf69d`，764 个点位）的映射；换其它机型需要重新对照。

---

## 使用说明

### 实体清单

装好后大约长这样：

```
外机开关              switch.zhongguang_wai_ji_kai_guan
运行模式              select.zhongguang_yun_xing_mo_shi
目标水温              number.zhongguang_mu_biao_shui_wen
室内温度              sensor.zhongguang_shi_nei_wen_du
出水温度              sensor.zhongguang_1_hao_ji_chu_shui_wen_du
回水温度              sensor.zhongguang_1_hao_ji_hui_shui_wen_du
1号机 吸气温度         sensor.zhongguang_1_hao_ji_xi_qi_wen_du
1号机 排气温度         sensor.zhongguang_1_hao_ji_pai_qi_wen_du
1号机 排气过热度       sensor.zhongguang_1_hao_ji_pai_qi_guo_re_du
1号机 压缩机频率       sensor.zhongguang_1_hao_ji_ya_suo_ji_pin_lv
1号机 压缩机           binary_sensor.zhongguang_1_hao_ji_ya_suo_ji
云端在线              binary_sensor.zhongguang_yun_duan_zai_xian
...
```

> 实体 ID 由名称自动生成，实际以你的 HA 里看到的为准。所有传感器都带 `raw_field` / `raw_value` 属性，方便对照原始数据。

### 控制怎么用

**开关机**

直接点「外机开关」实体，写 `Cmd_Power`（1=开 / 0=关）。

**切模式**

「运行模式」选「制热」或「制冷」，写 `Para_Mode`（1=制冷 / 2=制热）。

**只切模式，不会顺带开机**——需要开机请单独点开关。

**调水温**

只有一个「目标水温」实体，**滑块式**线性调节，上下限随「运行模式」自动切换：

| 当前模式 | 写入字段 | 滑块范围 | 步长 |
|---|---|---|---|
| 制热 | `Para_HeatSetTemp1` | 22–55 °C | 0.5 °C |
| 制冷 | `Para_ColdSetTemp1` | 10–30 °C | 0.5 °C |

拖动滑块松手即下发；超出当前模式限位的值会被夹到边界，并按 0.5 °C 对齐后再写。改完去线控器面板确认一下是否真的生效。

**仪表盘示例**

```yaml
type: entities
title: 中广热泵
entities:
  - entity: switch.zhongguang_wai_ji_kai_guan
  - entity: select.zhongguang_yun_xing_mo_shi
  - entity: number.zhongguang_mu_biao_shui_wen
  - entity: sensor.zhongguang_1_hao_ji_chu_shui_wen_du
  - entity: sensor.zhongguang_1_hao_ji_hui_shui_wen_du
  - entity: sensor.zhongguang_1_hao_ji_ya_suo_ji_pin_lv
  - type: attribute
    entity: switch.zhongguang_wai_ji_kai_guan
    attribute: cloud_updated_at
    name: 云端更新于
```

### 已知限制

- **目标温度是外机的目标水温，不是室温。** 按**出水**还是**回水**控制，取决于线控器里的「控制方式」参数——只能在线控器上改，App 改不了，HA 也读不出这个参数。
- **云端上报有延迟。** 外机大约每 3 分钟才上传一次模拟量，所以温度、频率会有延迟；状态位变化即报。集成每 **5 秒**轮询一次云端，但云端数据本身的刷新没那么快。
- **控制结果是乐观更新。** HA 先改本地值，再等云端确认。如果 5 秒后值又变回去了，说明设备拒绝了这次下发（见下方排查）。
- **没有精确耗电数据。** 有压缩机相电流（`Slv1_CompPhaseI1`），但没有完整的功率采样，算不了精确 COP。
- **TLS 密码套件。** 机智云接口只支持 TLS 1.2 + `AES128-SHA`，HA 默认的密码套件不含它，所以本集成的会话放宽了密码套件（**仍然校验证书**）。
- **「地暖电磁阀(测试)」是实验性实体**，映射到 `Para_Rev2`（保留位里唯独这个非零）。尚未验证，可能不是地暖阀。介意可以在实体注册表里禁用它。
- **「直流风机 1/2」的单位待确认**，目前按原始数值显示。

---

## 排查问题

### 日志里出现「product_key xxx 未经面板对照验证」

**这不是错误。** 只是提示该型号还没人提交过面板对照数据。传感器仍能工作，但含义可能不准。如果发现某个字段明显不对，欢迎提 issue。

### 所有控制实体都是「未知」/ 点不动

按顺序检查：

1. **看「外机开关」的属性 → `raw_attrs`**，确认里面有 `Cmd_Power`、`Para_Mode` 这些字段
2. **看日志**搜索 `命名字段下发`，确认下发有没有发出、云端返回了什么
3. 如果 `raw_attrs` 里没有这些字段，说明设备型号与本文档不符

### 控制点了没反应，但 HA 显示已改变

乐观更新的正常表现。如果 5 秒后值又变回去了，说明设备拒绝了这次下发。

排查方法：日志搜索 `命名字段下发`，看云端响应里的 `error_code`：

| error_code | 含义 |
|---|---|
| `9025` | 字段只读或不存在（`attr xxx invalid or read only`） |
| `9004` / `9005` / `9006` | token 失效，集成会自动重新登录 |
| 其它 | 把日志和诊断信息一起提 issue |

> 本机型的 `Ctrl_Set` 字段就是只读的（返回 9025）。集成**不使用** `Ctrl_Set` 控制，而是直连 `Cmd_Power` / `Para_Mode` / `Para_*SetTemp1` 这些具名字段。

### 升级后版本号看起来变小了

HACS 按 `manifest.json` 的 `version` 判断更新。如果显示的版本比原来低，说明装错了包，检查 `custom_components/zhongguang_gizwits/manifest.json` 里的 `version` 字段。

### 怎么提供数据

**不要贴原始抓包文件**——里面有可以直接登录你账号的凭据。

要贡献数据，用**诊断信息**：设置 → 设备与服务 → 中广舒适家 → ⋮ → **下载诊断信息**。这个文件已经自动脱敏（token / 密码 / 手机号 / DID 都替换成 `**REDACTED**`）。

---

## 协议备忘

<details>
<summary>展开（供二次开发参考）</summary>

### 登录

```
POST https://app.outes.com/app/smart_home/login/pwd
{"appKey": "<AppID>", "data": {"account", "password", "lang"}, "version": "1.0"}
```

响应 `data.userToken` 即机智云 user token。AppID `37931b372b4f402f87038c9c1844e7f8` 是中广 App 的公开值，不是密钥。

### 读数据

```
GET https://api.gizwits.com/app/devdata/{did}/latest
Headers: X-Gizwits-Application-Id, X-Gizwits-User-token
```

### 控制

```
POST https://api.gizwits.com/app/control/{did}
```

请求体是具名字段的键值对，**一次只改一个字段**：

```json
{"attrs": {"Cmd_Power": 1}}              // 开机
{"attrs": {"Cmd_Power": 0}}              // 关机
{"attrs": {"Para_Mode": 2}}              // 制热
{"attrs": {"Para_Mode": 1}}              // 制冷
{"attrs": {"Para_HeatSetTemp1": 45.5}}   // 制热目标水温
{"attrs": {"Para_ColdSetTemp1": 12}}     // 制冷目标水温
```

| 字段 | 取值 | 验证 |
|---|---|---|
| `Cmd_Power` | 1=开 / 0=关 | 官方 App 对照确认 |
| `Para_Mode` | 1=制冷 / 2=制热 | 官方 App 对照确认 |
| `Para_HeatSetTemp1` | 22.0–55.0，0.5 步进 | App 改制热温度时此字段变化，确认可写 |
| `Para_ColdSetTemp1` | 10.0–30.0，0.5 步进 | App 切制冷时此字段=10，与制热对称 |

> ⚠️ 本机型的 `Ctrl_Set` **是只读的**，写入返回 `error_code=9025`。不要试图用它控制。

### 数据字段

全部字段名见 `const.py` 里的 `NAMED_SENSOR_KEYS`。几个容易搞错的：

| 字段 | 含义 | 备注 |
|---|---|---|
| `Slv1_ToutAC` | 出水温度 | — |
| `Slv1_TinAC` | **回水**温度 | 名字像"进水"，实际是回水 |
| `Slv1_C1_Tc` | 蒸发温度 | 制热时其实是板换（冷凝）侧 |
| `Slv1_C1_Tdef` | 翅片温度 | 名字像"除霜"，实际是翅片 |
| `Slv1_Tao` | 室外环境温度 | — |
| `Slv1_Pd_t` | 排气压力 | 原始值 ×0.6 = bar |
| `Slv1_BusbarU1` | 母线电压 | 原始值 ×10 = V |
| `Slv1_InAcU1` | AC 输入电压 | 原始值 ×10 = V |
| `Slv1_CompRunFreq` | 压缩机频率 | 0 表示停机 |
| `Slv1_CompPhaseI1` | 压缩机相电流 | 单位 A |

### 局域网协议

帧格式（`lan_client.py`）：

```
魔术字 4B 00 00 00 03 | 长度 varint(LEB128) | flag 1B | cmd 2B 大端 | payload
```

长度统计 `flag + cmd + payload`，**不含**魔术字和长度字段本身。长度 >127 时占 2 字节
（全量快照 `720 = d0 05`），只按 1 字节解析会错位。

| cmd | 方向 | 用途 |
|---|---|---|
| `0x0003` / `0x0004` | UDP 12414 | 发现请求 / 应答 |
| `0x0006` / `0x0007` | TCP 12416 | 取 passcode |
| `0x0008` / `0x0009` | TCP | 登录（payload `00` = 成功） |
| `0x0090` / `0x0091` | TCP | 读：payload `12` 要全量、`02` 要增量 |
| `0x0093` / `0x0094` | TCP | 控制（带 4B 序号，设备原样回显） |
| `0x0015` / `0x0016` | TCP | 心跳 |

数据点编码（`protocolType = var_len`）：

```
body = [ flags : ceil(764/8) = 96 字节 ][ values ]
flags[95 - id//8] |= 1 << (id % 8)          // 字节倒序 + 字节内 LSB 优先
values = bool 段 → uint8 序列 → uint16 序列
```

本机 764 点：bool 404（id 0–403）、uint8 151（id 404–554）、uint16 209（id 555–763），
全量 values 恰好 620 字节。

> ⚠️ **bool 段有两套布局，读和写不一样**（真机实测确认，这是最容易踩的坑）：
>
> | 帧类型 | bool 段布局 | 宽度 |
> |---|---|---|
> | 全量快照（`0x91`，payload `12`） | **大端位图**，bit 位置直接对应数据点 id | 固定 51 字节 |
> | 增量上报（`0x94` / push，payload `02`） | **紧凑位流**，按本次置位的 bool 顺序排 | ceil(本次置位个数 / 8) |
>
> 早期实现两处都按紧凑位流解，导致全量快照里 `Cmd_Power` 被解成 0，
> HA 里表现为「点开外机开关立刻回弹」。`decode_body` 现在用 `bool_layout`
> 参数区分 `BOOL_LAYOUT_BITMAP` / `BOOL_LAYOUT_PACKED`，未显式指定时按值段
> 长度是否等于 620 字节判断。

四个实测踩过的坑：

1. **数值是大端**。官方 MCU 文档写小端，但本机固件实测大端（大端 360/360 落在
   schema 区间内，小端只有 297/360）。
2. **全量快照的 bool 段是 51 字节定宽位图**，不是按置位个数压缩的位流；按位流解会把
   数值段整体读错位，传感器数值全乱。
3. **写控制帧时 bool 段宽度 = ceil(本次置位的 bool 数 / 8)**，不是全部 bool 的总宽度。
   多留零字节会让数值段整体错位——表现为写 47.0 读回 22.0、模式被误改。
4. **`0x94` 的 ACK 不代表生效**。设备无论写入是否成功都回同一个 ACK，必须回读确认。
   集成在下发后会立刻读一次全量。

</details>

---

## 版本与更新日志

当前版本见 `custom_components/zhongguang_gizwits/manifest.json` 的 `version` 字段
（当前 **0.7.8**）。HACS / Marketplace 按这个字段判断有没有新版本。

完整变更记录见 [CHANGELOG.md](CHANGELOG.md)。近期主要变化：

| 版本 | 要点 |
|---|---|
| 0.7.8 | 「目标水温」合并为单个**滑块**实体，量程随运行模式自动切换（制热 22–55 / 制冷 10–30） |
| 0.7.2 | 修复「外机开关点开立刻回弹」——局域网全量快照的 bool 段是 51 字节位图，不是紧凑位流 |
| 0.7.1 | 修复局域网模式下控制实体不工作（`product_key` 为空导致机型误判） |
| 0.7.0 | 新增**局域网直连**，不需要账号、不依赖云端 |
| 0.6.0 | 散字段机型完整支持，未接入从机不建实体 |

> 从 0.6.0 起本仓库只实现散字段机型，不再包含原打包 hex 机型的解析分支。

---

## 反馈

提 issue 时请附上：

1. **诊断信息**（设置 → 设备与服务 → 中广舒适家 → ⋮ → 下载诊断信息，已自动脱敏）
2. **线控器面板照片**（如果涉及字段含义问题）
3. HA 版本、集成版本（诊断信息里都有）

**不要**贴原始抓包文件，也不要贴含 `X-Gizwits-User-token` 的日志——那些能直接登录你的账号。

---

## 许可

MIT
