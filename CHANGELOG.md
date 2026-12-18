# 更新日志

本文件记录本仓库的变更。版本号见 `custom_components/zhongguang_gizwits/manifest.json`，
HACS / Marketplace 按该字段判断更新。

> 说明：本仓库自 0.6.0 起只针对**散字段主控板**机型
> （product_key `2deb4968b90941e1a90efc0f691bf69d`）实现，
> 不再保留原打包 hex 机型的解析分支。

---

## 0.7.9

**修复局域网握手阶段设备断连导致的未知错误**

- `lan_client._async_read_frame`：捕获 `asyncio.IncompleteReadError` 并转为 `LanError`，
  错误信息带上期望/实际字节数
- 之前该异常会直接冒泡：配置流程显示“未知错误”，轮询时刷
  `Unexpected error fetching zhongguang_gizwits data` traceback
- 现在配置页会正常提示连接失败原因，轮询转为 `UpdateFailed` 并自动重连

## 0.7.8

**目标水温改成单个滑块实体（按模式自动换量程）**

- `number.py`：合并「制热目标水温」「制冷目标水温」两个实体为一个「目标水温」。
  - 呈现方式固定为 `NumberMode.SLIDER`（滑块），不再是数字输入框
  - 量程随「运行模式」自动切换：制热 22–55 °C、制冷 10–30 °C，步长 0.5 °C
  - 写入前夹到当前模式限位内，并按 0.5 °C 对齐
  - 属性暴露 `setpoint_mode` / `raw_field` / `raw_value` / `limit_min` / `limit_max` / `ui_mode`
- 模式切换时重设 `_attr_*` 能力属性并清掉 `cached_property` 缓存，滑块上下限立即跟随
- `__init__.py`：加载时清理 0.7.2 合并后遗留的 `named_heat_setpoint` / `named_cold_setpoint`
  实体注册项
- `async_added_to_hass` 打一条自检日志（`目标水温实体自检: mode=... min=... max=... step=...`），
  便于确认后端下发的呈现方式是否真的是 `slider`

## 0.7.7

- `number.py`：改用 `_attr_mode` 提供呈现方式，配合 `_handle_coordinator_update`
  在模式变化时刷新量程（滑块未生效问题的第 3 次尝试）

## 0.7.5

- `number.py`：量程改用 property 实现，修复 `_attr_name` 与 HA 框架保留名冲突的问题

## 0.7.3

- `number.py`：合并为单一「目标水温」实体的初版

## 0.7.2

**修复「外机开关点开立刻回弹」**

根因是局域网协议里 bool 段**读和写用了两套不同布局**，早期实现统一按紧凑位流解：

- 全量快照（`0x91`，payload `12`）的 bool 段是**固定 51 字节的大端位图**，
  bit 位置直接对应数据点 id（`Cmd_Power` = id 7）
- 增量上报（push）的 bool 段才是**紧凑位流**，宽度 = `ceil(本次置位个数 / 8)`

统一按位流解会让全量快照里的 `Cmd_Power` 被解成 0，HA 里表现为开关刚打开就弹回去。

改动（`lan_client.py`）：

- 新增 `BOOL_LAYOUT_BITMAP` / `BOOL_LAYOUT_PACKED` 两种布局
- `decode_body(body, byteorder, bool_layout)` 增加 `bool_layout` 参数；
  不显式指定时按值段长度是否为 620 字节自动判断
- `async_read_full()` 走 `BITMAP`，`ACTION_PUSH` 走 `PACKED`

真机验证：连续 0/1 切换后回读一致。

## 0.7.1

**修复局域网模式下控制实体不工作**

- `coordinator.py`：新增 `uses_named_fields` 判定——本地模式**始终**按命名字段建实体，
  与 `product_key` 是否有值无关。之前手填 IP 时发现流程可能没拿到 `product_key`，
  实体平台误判成「有 Ctrl_Set 的老型号」，控制实体因此全部失效
- `coordinator.py`：本地模式且 `product_key` 为空时，按本机型 `product_key` 兜底
- `coordinator.py`：只有真正读到过设备的 `Ctrl_Set` 才解析控制字，避免用模板占位串
  解析出假状态
- `entity.py`：`device_info` 在拿不到 DID 时用 `local-<host>` 兜底，避免多台设备撞标识
- `binary_sensor.py` / `number.py` / `select.py` / `sensor.py` / `switch.py`：统一改用
  `coordinator.uses_named_fields` 判断机型，不再各处比较 `product_key`
- `__init__.py`：加载时清理 `Ctrl_Set` 机型遗留的孤儿实体注册项

## 0.7.0

**新增局域网直连（不走云端）**

- 新增 `lan_client.py`：GAgent 局域网协议实现
  - UDP 12414 设备发现（各网段定向广播，规避 Windows 上 `255.255.255.255` 发不出去的问题）
  - TCP 12416 取 passcode / 登录 / 读全量状态 / 下发控制 / 心跳
  - 每 5 秒读一次全量，同时监听设备主动上报的增量，心跳 10 秒一次
- 配置流程新增「连接方式」选择（云端 / 局域网），已有条目可在「配置」里切换，
  切换前会先试连，连不上不保存
- 云端与局域网读到的字段名、取值一致，所有实体不需要改动
- README 补充局域网协议备忘、安全提醒（passcode 无需认证即可获取）

## 0.6.2

- 版本号递增，便于 HACS 识别更新

## 0.6.1

- 版本号递增，便于 HACS 识别更新

## 0.6.0

**散字段机型完整支持**

- 按 `product_key` / 字段存在性自动选择解析格式，散字段机型不再显示「未知」
- 以室外温度 `Tao` 作为特征字段判断从机是否真正接入；未接入的从机不建实体
- 清理历史遗留的旧机型实体注册项，避免大量「不可用」僵尸实体
- 修复错误日志可能带出 token 的问题（`ClientResponseError` 的 repr 含请求头）

## 0.5.1 及更早

见上游仓库 `lsl9119/ha-zhongguang-gizwits` 的提交历史。
