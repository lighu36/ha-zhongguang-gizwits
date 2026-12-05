# 中广舒适家 Zhongguang (Gizwits) for Home Assistant

<!-- ha-marketplace:exclude-start -->
[![HACS / Marketplace Custom](https://img.shields.io/badge/HACS%20%2F%20Marketplace-Custom-41BDF5.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=lighu36&repository=ha-zhongguang-gizwits&category=integration)
[![Validate](https://github.com/lighu36/ha-zhongguang-gizwits/actions/workflows/validate.yml/badge.svg)](https://github.com/lighu36/ha-zhongguang-gizwits/actions/workflows/validate.yml)
<!-- ha-marketplace:exclude-end -->

把「中广舒适家」App 里的**中广欧特斯家用变频两联供（空气源热泵）外机**接入 Home Assistant：读取水温、制冷剂侧温度压力、压缩机频率等，并可开关机、切换制热/制冷、设定目标水温。

> 非官方项目，与中广欧特斯、机智云（Gizwits）没有任何关系。接口来自对 App 网络请求的观察，厂商随时可能改动。控制的是真实的采暖/制冷设备，请自行评估风险。

English summary: unofficial Home Assistant integration for Zhongguang/Outes air-to-water heat pumps controlled by the "中广舒适家" app (Gizwits cloud). Cloud polling; sign in with the app's phone number + password; tokens renew automatically.

---

## 目录

- [两类机型（重要）](#两类机型重要)
- [功能一览](#功能一览)
- [支持的设备](#支持的设备)
- [安装](#安装)
- [登录方式](#登录方式)
- [使用说明](#使用说明)
  - [实体清单](#实体清单)
  - [控制怎么用](#控制怎么用)
  - [已知限制](#已知限制)
- [排查问题](#排查问题)
- [协议备忘](#协议备忘)
- [反馈](#反馈)
- [许可](#许可)

---

## 两类机型（重要）

集成按 `product_key` 自动区分两种上报格式，**你不需要做任何选择**。先看下表确认自己属于哪一类，后面所有说明都按机型分开写。

| | 打包 hex 机型 | 散字段机型 |
|---|---|---|
| 典型 product_key | `fb80943e1165424baab2529ca3bdc2ac` | `2deb4968b90941e1a90efc0f691bf69d` |
| 数据形式 | `Mst_Temp`、`Slv1_Sensor` 等**十六进制数组**，按字节偏移解析 | 700+ 个**具名字段**（`Slv1_Tao`、`Para_Mode`…），值已是物理量 |
| 控制方式 | `Ctrl_Set` 整段 16 字节读改写 | 直接写具名字段（`Cmd_Power` / `Para_Mode` / `Para_*SetTemp1`） |
| 多从机 | 支持（`Slv1_*` 对应从机1） | 当前版本按单机映射 |

**怎么确认自己是哪一类**：设置 → 设备与服务 → 中广舒适家 → 设备 → 点「外机开关」→ 看属性里的 `raw_attrs`。

- 里面有一堆 `Slv1_C1_Ts` 这样的**具名字段** → 散字段机型
- 里面是 `Mst_Temp: "0abc0def..."` 这样的**长串十六进制** → 打包 hex 机型

---

## 功能一览

### 控制

从 v0.5.0 起不再用空调式的 `climate` 温控盘，改成和线控器一样**分开设定**：

| 实体 | 类型 | 说明 |
|---|---|---|
| 外机开关 | `switch` | 开 / 关 |
| 运行模式 | `select` | 制热 / 制冷（只切模式，**不顺带开机**） |
| 制热目标水温 | `number` | 见下方范围表 |
| 制冷目标水温 | `number` | 两个设定值各自独立，任何模式下都能改 |

**目标水温范围**（按机型不同）：

| | 打包 hex 机型 | 散字段机型 |
|---|---|---|
| 制热 | 16–55 °C，步进 1 | **22–55 °C，步进 0.5** |
| 制冷 | 7–25 °C，步进 1 | **10–30 °C，步进 0.5** |

散字段机型的范围来自线控器实测（面板可设 40.5，说明支持 0.5 步进）。越界直接拒绝，不会下发。

### 传感器

**散字段机型**（40+ 个，按 `raw_attrs` 字段逐项映射）：

- 水温：出水、回水、进水、水箱（默认关）
- 制冷剂侧：吸气温度、蒸发温度、排气温度、翅片温度、排气饱和温度、排气过热度（派生）
- 环境：室内温度、室外环境温度
- 电气：母线电压、AC 输入电压、压缩机相电流、IPM 温度、PFC 温度
- 机械：压缩机频率、直流风机 1/2、制冷/制热电子膨胀阀步数
- 设定值回读：制热设定水温、制冷设定水温、室内设定温度、水箱设定温度
- 版本：控制板软件版本、从机软件版本

**打包 hex 机型**：出水/回水温度、室外环境温度、翅片/板换/吸气/排气温度、排气饱和温度与压力、排气过热度、压缩机频率、直流风机、AC 输入电压、母线电压、IPM 温度、电子膨胀阀步数、线控器室内温度。

### 二值传感器

**散字段机型**（对应线控器「1号机组状态」第 3 页）：

压缩机运行、水泵状态、直流水泵、四通阀、增焓电磁阀、除霜、电加热、报警保护、驱动器状态、压缩机过热停机保护、防冻保护、远程关机。

> 线控器上有、但**云端不上报**的项（交流风机、PFC 开关、升频/降频/稳频、油温加热带、底盘电加热）不建实体——建了也永远是「未知」。

**打包 hex 机型**：压缩机运行（按频率）、压缩机运行位（状态位，变化即报，启停沿更准）、云端在线。

### 其它

- token 失效时用保存的账号自动重新登录
- 诊断信息下载（token / 密码 / 手机号 / DID 已脱敏）
- 云端在线状态

---

## 支持的设备

已对照线控器「机组状态」面板逐项验证的型号：

| 产品 | product_key | 验证程度 |
|---|---|---|
| 中广欧特斯 家用变频两联供 | `fb80943e1165424baab2529ca3bdc2ac` | 打包 hex，字段全部面板对照 |
| 中广欧特斯 家用变频两联供（散字段主控板） | `2deb4968b90941e1a90efc0f691bf69d` | 散字段，40+ 字段面板对照，控制经 App 对照 |

其他走同一个 App 的中广设备也许能连上，但传感器含义可能不同，集成会在日志里提示 `product_key xxx 未经面板对照验证`。这**不是错误**，只是提醒。欢迎在 issue 里附上「诊断信息」和线控器面板照片，一起把映射补上。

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
| 手机号 + 密码 | 中广 App「密码登录」用的账号；没设过密码的先在 App 里设一个 | **自动重新登录**（推荐） |
| 粘贴加密登录请求 | 抓包得到的 `POST app.outes.com/app/smart_home/login/pwd` 请求体（JSON） | 自动重新登录；不保存明文密码；改了 App 密码要重新粘贴 |
| User Token | 抓包得到的 `X-Gizwits-User-token` 请求头和设备 DID | 只能手动再换 |

**自动续期规则**：

- 机智云返回 token 失效（`9004`）时登录一次并重试
- 同一时间只登录一次，两次自动登录至少间隔 **5 分钟**
- **账号或密码被拒会立即停止并要求重新验证**，不会反复尝试，避免账号被锁

账号、密码（或加密串）和 token 保存在 HA 本机的配置条目里（`.storage/core.config_entries`），与其他需要登录的集成一样。

---

## 使用说明

### 实体清单

按机型不同，实体数量差别很大。**散字段机型**大约长这样：

```
外机开关              switch.zhongguang_wai_ji_kai_guan
运行模式              select.zhongguang_yun_xing_mo_shi
制热目标水温(直控)     number.zhongguang_zhi_re_mu_biao_shui_wen
制冷目标水温(直控)     number.zhongguang_zhi_leng_mu_biao_shui_wen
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

直接点「外机开关」实体。散字段机型写 `Cmd_Power`（1=开 / 0=关），打包 hex 机型改 `Ctrl_Set` 第 0 字节。

**切模式**

「运行模式」选「制热」或「制冷」。**只切模式，不会顺带开机**——需要开机请单独点开关。

散字段机型写 `Para_Mode`（1=制冷 / 2=制热），打包 hex 机型改 `Ctrl_Set` 第 3 字节。

**调水温**

两个 number 实体各自独立：

- 「制热目标水温」写 `Para_HeatSetTemp1`
- 「制冷目标水温」写 `Para_ColdSetTemp1`

任何模式下都能改，不会因为你当前在制热就不让改制冷的设定值。改完去线控器面板确认一下是否真的生效。

**仪表盘示例**

```yaml
type: entities
title: 中广热泵
entities:
  - entity: switch.zhongguang_wai_ji_kai_guan
  - entity: select.zhongguang_yun_xing_mo_shi
  - entity: number.zhongguang_zhi_re_mu_biao_shui_wen
  - entity: sensor.zhongguang_1_hao_ji_chu_shui_wen_du
  - entity: sensor.zhongguang_1_hao_ji_hui_shui_wen_du
  - entity: sensor.zhongguang_1_hao_ji_ya_suo_ji_pin_lv
  - type: attribute
    entity: switch.zhongguang_wai_ji_kai_guan
    attribute: cloud_updated_at
    name: 云端更新于
```

### 已知限制

**通用**

- **目标温度是外机的目标水温，不是室温。** 按**出水**还是**回水**控制，取决于线控器里的「控制方式」参数——只能在线控器上改，App 改不了，HA 也读不出这个参数。
- **云端上报有延迟。** 外机大约每 3 分钟才上传一次模拟量，所以温度、频率会有延迟；状态位变化即报。集成每 **5 秒**轮询一次云端，但云端数据本身的刷新没那么快。
- **没有电流数据。** 线控器上的压机相电流、AC 输入电流，散字段机型部分有（`Slv1_CompPhaseI1`），打包 hex 机型完全没上传。算不了精确耗电和 COP。
- **TLS 密码套件。** 机智云接口只支持 TLS 1.2 + `AES128-SHA`，HA 默认的密码套件不含它，所以本集成的会话放宽了密码套件（**仍然校验证书**）。

**打包 hex 机型**

- 制冷设定值的位置（`Ctrl_Set` 字节 4–5）是**推断**的，还没在制冷季实写验证。
- 制热下限 16 °C、制冷上限 25 °C 没有对照线控器。
- 在读到设备当前的控制字之前，集成**拒绝下发**任何控制，避免用默认值覆盖设备设置。如果你看到「还没从云端读到设备当前的控制字」的报错，说明该机型不上报 `Ctrl_Set`，应改用散字段机型的实现。

**散字段机型**

- `Para_Mode` 的 `1=制冷 / 2=制热`、`Cmd_Power` 的 `1=开 / 0=关` 已经过**官方 App 对照确认**。
- 传感器缩放系数已按线控器面板核对：母线电压/输入电压 **×10**、排气压力 **×0.6**、软件版本 **×100**。
- 「地暖电磁阀(测试)」是**实验性**实体，映射到 `Para_Rev2`（保留位里唯独这个非零）。尚未验证，可能不是地暖阀。介意可以在实体注册表里禁用它。
- 「直流风机 1/2」的**单位待确认**，目前按原始数值显示。
- 云端**不会回传**控制结果。下发后集成会乐观更新本地值，但如果设备拒绝，HA 里会短暂显示错误值，下一轮轮询（5 秒）后自动纠正。

---

## 排查问题

### 日志里出现「product_key xxx 未经面板对照验证」

**这不是错误。** 只是提示该型号还没人提交过面板对照数据。传感器仍能工作，但含义可能不准。如果发现某个字段明显不对，欢迎提 issue。

### 所有控制实体都是「未知」/ 点不动

按顺序检查：

1. **看「外机开关」的属性 → `raw_attrs`**，确认里面有 `Cmd_Power`、`Para_Mode` 这些字段
2. **看日志**搜索 `命名字段下发`，确认下发有没有发出、云端返回了什么
3. 如果是打包 hex 机型，看到「还没从云端读到设备当前的控制字」→ 该机型不上报 `Ctrl_Set`，属于机型不匹配

### 控制点了没反应，但 HA 显示已改变

散字段机型是**乐观更新**：HA 先改本地值，再等云端确认。如果 5 秒后值又变回去了，说明设备拒绝了这次下发。

排查方法：日志搜索 `命名字段下发`，看云端响应里的 `error_code`：

| error_code | 含义 |
|---|---|
| `9025` | 字段只读或不存在（`attr xxx invalid or read only`） |
| `9004` / `9005` / `9006` | token 失效，集成会自动重新登录 |
| 其它 | 把日志和诊断信息一起提 issue |

### 实体突然全部消失

升级到 v0.4.x 之前的版本时，旧的 `climate` 实体会被自动移除。从 v0.4.x 升级到 v0.5.0+ 时，`climate` 也换成了 `switch` / `select` / `number`。引用旧实体的仪表盘和自动化需要手动改。

### 升级后版本号看起来变小了

HACS 按 `manifest.json` 的 `version` 判断更新。如果显示的版本比原来低，说明装错了包，检查一下 `custom_components/zhongguang_gizwits/manifest.json` 里的 `version` 字段。

### 抓包 / 看原始数据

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

**打包 hex 机型**：

```json
{"attrs": {"Ctrl_Set": "<16 字节 hex>"}}
```

`Ctrl_Set` 布局：

| 字节 | 含义 |
|---|---|
| `[0]` | `05` 开 / `04` 关（现场实测） |
| `[3]` | `01` 制冷 / `08` 制热（现场实测） |
| `[4:6]` | 制冷目标水温，大端，°C × 10（**推断，未实写验证**） |
| `[6:8]` | 制热目标水温，大端，°C × 10（实测 30→29→30） |
| 其余 | 原样保留 |

**散字段机型**：

```json
{"attrs": {"Cmd_Power": 1}}          // 开机
{"attrs": {"Para_Mode": 2}}          // 制热
{"attrs": {"Para_HeatSetTemp1": 45.5}}   // 制热目标水温
{"attrs": {"Para_ColdSetTemp1": 12}}     // 制冷目标水温
```

| 字段 | 取值 | 验证 |
|---|---|---|
| `Cmd_Power` | 1=开 / 0=关 | 官方 App 对照确认 |
| `Para_Mode` | 1=制冷 / 2=制热 | 官方 App 对照确认 |
| `Para_HeatSetTemp1` | 22.0–55.0，0.5 步进 | App 改制热温度时此字段变化，确认可写 |
| `Para_ColdSetTemp1` | 10.0–30.0，0.5 步进 | App 切制冷时此字段=10，与制热对称 |

> ⚠️ `Ctrl_Set` 在散字段机型上**是只读的**，写入返回 `error_code=9025`。不要试图用 `Ctrl_Set` 控制散字段机型。

### 数据字段（散字段机型）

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

### 打包 hex 机型的数据结构

- `Mst_Temp`：6 × int16 大端
- `Slv1_Sensor`：25 × int16 大端，各位含义见 `const.py` 里 `SLV1_KEYS` 的注释
- `Slv1_C1_Bit_States` 字节 0 bit 2：压缩机运行位

</details>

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
