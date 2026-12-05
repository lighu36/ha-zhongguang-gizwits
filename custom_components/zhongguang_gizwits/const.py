"""Constants for the Zhongguang Gizwits integration."""

DOMAIN = "zhongguang_gizwits"
# 机智云服务端只接受 TLS1.2 + AES128-SHA（无前向保密的老套件），HA 默认密码套件
# 不包含它，所以会话用 SSLCipherList.INSECURE（仍校验证书，只放宽套件）。
API_BASE = "https://api.gizwits.com"
DEFAULT_SCAN_INTERVAL = 10
MANUFACTURER = "中广欧特斯 (Gizwits)"

CONF_APP_ID = "app_id"
CONF_TOKEN = "token"
CONF_DID = "did"
CONF_PRODUCT_KEY = "product_key"
CONF_ACCOUNT = "account"            # 手机号，规范成 +86XXXXXXXXXXX
CONF_PASSWORD = "password"          # 明文密码（encrypt=False）或 App 抓到的密文（encrypt=True）
CONF_ENCRYPTED = "encrypted"

# 中广 App（机智云「超级 App」RN 网关）自己的登录服务器。App 用 http，这里走 https（证书校验正常）。
# POST /app/smart_home/login/pwd  信封 {"appKey": appid, "data": {...}, "version": "1.0"}
#   data.userToken 就是 api.gizwits.com 的 X-Gizwits-User-token；token 有效期内重复登录返回同一个 token
OUTES_API = "https://app.outes.com"
OUTES_LOGIN_PATH = "/app/smart_home/login/pwd"
DEFAULT_APP_ID = "37931b372b4f402f87038c9c1844e7f8"   # 中广 App 的机智云 AppID（公开值，不是密钥）
# 网关业务码（字符串）：1000033 账号或者密码错误，1000000 用户不存在 → 凭据问题，绝不重试（防锁号）
OUTES_BAD_CREDENTIAL_CODES = {"1000033", "1000000"}
RELOGIN_COOLDOWN = 300              # 两次自动登录至少间隔 5 分钟

# 机智云业务错误码（HTTP 400 + error_code），token 失效是 9004，不是 401/403
GIZ_AUTH_ERROR_CODES = {9004, 9005, 9006}

# Ctrl_Set layout:
#   [0]     0x04 = off, 0x05 = on                      （现场实测）
#   [3]     0x01 = cool, 0x08 = heat                   （现场实测）
#   [4:6]   制冷目标水温, big endian, degC * 10         （推断：作者机器上值为 10.0，与末端控制器的供冷目标一致；未实写验证）
#   [6:8]   制热目标水温, big endian, degC * 10         （现场实测 30→29→30）
CTRL_TEMPLATE = "05000008006400dc1122000000640000"   # 仅作长度/格式参考；没读到真实 Ctrl_Set 前拒绝下发

# 字段解码只在这个 product_key 上对照过线控器面板（其他型号可能不同）
VERIFIED_PRODUCT_KEYS = {"fb80943e1165424baab2529ca3bdc2ac"}

HVAC_MODE_TO_BYTE = {"cool": 0x01, "heat": 0x08}
BYTE_TO_HVAC_MODE = {v: k for k, v in HVAC_MODE_TO_BYTE.items()}
SETPOINT_OFFSET = {"cool": 4, "heat": 6}

# 目标水温可写范围（出水还是回水由线控器参数决定）。外机极端天气下会用到：制热最高 55 °C、制冷最低 7 °C（用户按线控器给出）。
# 制热下限 16、制冷上限 25 沿用旧值，未对照线控器。设备里按 ×10 存，但只实写验证过整数，所以步进取 1。
SETPOINT_RANGE = {"heat": (16.0, 55.0), "cool": (7.0, 25.0)}
SETPOINT_STEP = 1.0

# 原始字段里体积大且全零/无意义的，不放进实体属性（避免 recorder 膨胀）
RAW_ATTR_SKIP = {"Time_Set", "OTA_FlashMsg", "Update_Ctrl"}

# 传感器定义: (key, name, scale, kind, enabled_default)
#   scale: 原始 int16 乘以该系数
#   kind:  "temp" | "freq" | "volt" | "raw"
# Mst_Temp: 6 x int16 big endian
MST_TEMP_KEYS = [
    ("outlet_water_temp", "出水温度", 0.1, "temp", True),
    ("inlet_water_temp", "回水温度", 0.1, "temp", True),
    ("mst_temp_3", "主机温度3", 0.1, "temp", False),
    ("mst_temp_4", "主机温度4", 0.1, "temp", False),
    ("ambient_temp", "室外环境温度", 0.1, "temp", True),
    ("mst_temp_6", "主机温度6", 0.1, "temp", True),
]

# Slv1_Sensor: 25 x int16 big endian。
# 2026-11-03 晚用线控器「1号机组状态」面板照片逐项对照（停机后约 6 分钟的快照几乎逐位相等）。
# 面板沿用制冷工况的叫法：「蒸发温度」在制热时其实是板换（冷凝）侧温度。
# key 保持 v0.1.0 的不变（unique_id 不变，历史保留），只改名称/系数/单位。
SLV1_KEYS = [
    ("slv1_ambient", "翅片温度", 0.1, "temp", True),            # [0] 面板 16.2
    ("slv1_suction", "蒸发温度（板换）", 0.1, "temp", True),     # [1] 面板 25.0
    ("slv1_coil", "吸气温度", 0.1, "temp", True),               # [2] 面板 18.4
    ("slv1_discharge", "排气温度", 0.1, "temp", True),          # [3] 面板 39.2
    ("slv1_outdoor", "从机1 未知温度4", 0.1, "temp", False),     # [4] 恒 -7.7，面板无对应
    ("slv1_outlet_water", "从机1 出水温度", 0.1, "temp", True),   # [5]
    ("slv1_inlet_water", "从机1 回水温度", 0.1, "temp", True),    # [6]
    ("slv1_s7", "从机1 模拟量7", 1, "raw", False),
    ("slv1_s8", "从机1 模拟量8", 1, "raw", False),
    ("slv1_room", "从机1 室外环境温度", 0.1, "temp", True),       # [9] = Mst 环境温度
    ("slv1_s10", "从机1 模拟量10", 1, "raw", False),
    ("slv1_s11", "从机1 模拟量11", 1, "raw", False),
    ("slv1_s12", "排气饱和温度", 0.1, "temp", True),            # [12] 面板 16.9
    ("slv1_s13", "排气压力", 0.01, "pressure", True),          # [13] 面板 12.3 bar
    ("slv1_s14", "AC 输入电压", 1, "volt", True),               # [14] 面板 220
    ("slv1_s15", "压缩机频率", 1, "freq", True),                # [15]
    ("slv1_s16", "直流风机1#", 1, "raw", True),                # [16] 运行 59–70，单位未知
    ("slv1_s17", "母线电压", 1, "volt", True),                  # [17] 面板 314
    ("slv1_s18", "IPM 温度", 1, "temp", True),                  # [18] 面板 50.0（运行时也恒 50）
    ("slv1_s19", "从机1 模拟量19", 1, "raw", False),             # 恒 0（可能是直流风机2#）
    ("slv1_s20", "PFC 温度", 1, "temp", False),                 # [20] 面板 -55.0（恒定，像未接探头）
    ("slv1_s21", "从机1 模拟量21", 1, "raw", False),             # 21–24 运行时也恒 0；面板上的
    ("slv1_s22", "从机1 模拟量22", 1, "raw", False),             # 压机相电流/AC输入电流/输出电压/
    ("slv1_s23", "从机1 模拟量23", 1, "raw", False),             # 直流水泵开度 未在云端看到非零值
    ("slv1_s24", "从机1 模拟量24", 1, "raw", False),
]

# 派生 / 其他字段
DISCHARGE_SUPERHEAT_KEY = "discharge_superheat"   # 排气温度 − 排气饱和温度（面板「排气过热度」同算法）
PANEL_ROOM_KEY = "panel_room_temp"                 # Reserve_ReadSLow[0:2] ×0.1，线控器「室内温度」

COMPRESSOR_FREQ_KEY = "slv1_s15"

# Slv1_C1_ExvSteb: 6 x int16；idx2 = 制热阀 EXV1 步数（面板对照确认）
EXV_KEYS = [
    ("slv1_exv_steps", "制热阀 EXV1", 2),   # 面板 300（运行 276–278）
]

# Slv1_C1_Bit_States 字节0 bit2：压缩机运行位。11-03 运行时线控器第3页亮 压缩机/驱动器/PFC/稳频/水泵，
# 云端只有这一位（待机水泵亮时它为0）→ 云端不镜像第3页，这位随压缩机组一起开关；变化即报，是最准的启停沿
RUN_REQUEST_BYTE = 0
RUN_REQUEST_MASK = 0x04

# ---------------------------------------------------------------------------
# 散字段机型（新一代主控板）
# ---------------------------------------------------------------------------
# 这类设备的 product_key 不在打包 hex 机型之列。数据点以「具名标量」上报，
# 值已经是物理量（温度就是 °C），不需要 ×0.1 缩放。
# 用 product_key 识别，避免误判；未登记的机型仍走原来的打包 hex 分支。
SCATTER_PRODUCT_KEYS = {"2deb4968b90941e1a90efc0f691bf69d"}

# 传感器定义格式：(key, 名称, 原始字段名, kind, 默认启用, 备注)
# kind: temp / volt / freq / steps / raw / pressure
# 字段名中的 {N} 会展开为从机编号 1..8，实现 8 台从机全覆盖。
# value 已是物理量（温度即 °C），无需缩放。
# 备注标「待确认」的含义尚未用线控器面板逐项核对，按英文命名推测接入。

# 从机级字段模板（每台从机结构一致）
# 注意：只在「已接入的从机」上建实体（见 ZGCoordinator.active_slaves），
# 所以这里全部默认启用，不会因为 8 台从机全建而造成实体刷屏。
_SCATTER_SLV_TEMPLATE = [
    ("outdoor_temp",       "室外环境温度",    "Tao",            "temp",  True,  ""),
    ("discharge_temp",     "排气温度",        "C1_Td",          "temp",  True,  ""),
    ("suction_temp",       "吸气温度",        "C1_Ts",          "temp",  True,  "含义待线控器确认"),
    ("condensing_temp",    "冷凝温度",        "C1_Tc",          "temp",  True,  "含义待线控器确认"),
    ("evap_defrost_temp",  "蒸发/除霜温度",   "C1_Tdef",        "temp",  True,  "含义待线控器确认"),
    ("discharge_sat_temp", "排气饱和温度",    "Pd_t",           "temp",  True,  "含义待线控器确认"),
    ("ipm_temp",           "IPM 模块温度",    "PimTemp1",       "temp",  True,  ""),
    ("driver_temp",        "驱动板温度",      "DriverTemp1",    "temp",  True,  ""),
    ("ac_in_temp",         "电控进风温度",    "TinAC",          "temp",  True,  "含义待确认"),
    ("ac_out_temp",        "电控出风温度",    "ToutAC",         "temp",  True,  "含义待确认"),
    ("compressor_freq",    "压缩机频率",      "CompRunFreq",    "freq",  True,  ""),
    ("comp_phase_current", "压缩机相电流",    "CompPhaseI1",    "raw",   True,  "单位待确认"),
    ("exv_heat_steps",     "制热阀 EXV 步数", "C1_ExvHotSteb",  "steps", True,  ""),
    ("exv_cool_steps",     "制冷阀 EXV 步数", "C1_ExvColdSteb", "steps", True,  ""),
    ("fan1_speed",         "直流风机1转速",   "DcFan1Spd1",     "raw",   True,  ""),
    ("fan2_speed",         "直流风机2转速",   "DcFan2Spd1",     "raw",   True,  ""),
    ("busbar_voltage",     "母线电压",        "BusbarU1",       "volt",  True,  "量程待确认"),
    ("ac_input_voltage",   "交流输入电压",    "InAcU1",         "volt",  True,  "量程待确认，非标准电压"),
    ("ac_input_current",   "交流输入电流",    "InAcI1",         "raw",   True,  "单位待确认"),
    ("four_way",           "四通阀",          "FourWay",        "raw",   True,  "0/1 状态，含义待确认"),
    ("water_pump_ac",      "交流水泵",        "_ACPump",        "raw",   True,  "0/1 状态"),
    ("water_pump_dc",      "直流水泵",        "DCPump",         "raw",   True,  "0/1 状态"),
    ("exv_hydraulic",      "电子膨胀阀开度",  "EviHydSteb",     "steps", True,  "含义待确认"),
]

# 整机级字段（无从机前缀）
_SCATTER_GLOBAL_TEMPLATE = [
    ("panel_room_temp",    "线控器室内温度",  "Data_RoomTemp",      "temp", True,  ""),
    ("in_water_temp",      "进水温度",        "Data_InWaterTemp",   "temp", True,  ""),
    ("tank_temp",          "水箱温度",        "Data_TankTemp",      "temp", True,  ""),
    ("room_setpoint",      "室内设定温度",    "Para_RoomSetTemp",   "temp", True,  "设定值（只读展示）"),
    ("heat_setpoint",      "制热设定水温",    "Para_HeatSetTemp",   "temp", True,  "设定值（只读展示）"),
    ("cool_setpoint",      "制冷设定水温",    "Para_ColdSetTemp",   "temp", True,  "设定值（只读展示）"),
    ("tank_setpoint",      "水箱设定温度",    "Para_WaterTankSetTemp", "temp", True, "设定值（只读展示）"),
]

def _build_scatter_sensors() -> list[tuple[str, str, str, str, bool, str, int]]:
    """展开从机模板为 8 台 + 整机字段。

    第 7 项为从机号（0 表示整机级字段），平台层据此跳过未接入的从机。
    """
    out: list[tuple[str, str, str, str, bool, str, int]] = []
    for n in range(1, 9):
        for key, name, field, kind, enabled, note in _SCATTER_SLV_TEMPLATE:
            # 从机1 不加编号后缀，保持与旧版 unique_id 兼容；从机2..8 加 _sN
            suffix = "" if n == 1 else f"_s{n}"
            out.append((f"{key}{suffix}", f"从机{n} {name}",
                        f"Slv{n}_{field}", kind, enabled, note, n))
    for key, name, field, kind, enabled, note in _SCATTER_GLOBAL_TEMPLATE:
        out.append((key, name, field, kind, enabled, note, 0))
    return out

SCATTER_SENSORS = _build_scatter_sensors()

# 从机级字段模板的公开别名（协调器用它判定哪些从机真正接入）
SCATTER_SLV_TEMPLATE = _SCATTER_SLV_TEMPLATE

# 散字段机型提供的全部传感器 key（用于升级后解禁被旧版默认禁用的实体）
SCATTER_SENSOR_KEYS = {s[0] for s in SCATTER_SENSORS}

# 打包 hex 机型遗留的 key：散字段机型升级后要从实体注册表里清掉，否则一直「不可用」
PACKED_LEGACY_KEYS = (
    {k for k, *_ in MST_TEMP_KEYS}
    | {k for k, *_ in SLV1_KEYS}
    | {k for k, *_ in EXV_KEYS}
)

# 未接从机 / 无效数据时设备上报的哨兵值，解析时跳过
SCATTER_INVALID_VALUES = {-50, -500}

SCATTER_SUPERHEAT_KEY = "discharge_superheat"  # 复用已有 key，保持 unique_id 稳定（从机1）
SCATTER_SUPERHEAT_NAME = "排气过热度"

def build_superheat_keys() -> list[tuple[str, str, bool]]:
    """每从机的排气过热度 (key, 名称, 默认启用)。从机1 用旧 key，其余加 _sN。"""
    out = [(SCATTER_SUPERHEAT_KEY, "排气过热度", True)]
    for n in range(2, 9):
        out.append((f"{SCATTER_SUPERHEAT_KEY}_s{n}", f"从机{n} {SCATTER_SUPERHEAT_NAME}", False))
    return out

SCATTER_SUPERHEAT_KEYS = build_superheat_keys()

# --- 散字段机型的控制字段（基于诊断数据推断，未经线控器实测）---
# 依据：诊断快照中 Cmd_Power=1(开机)、Para_Mode=2、Para_HeatSetTemp=20(有效)、
# Para_ColdSetTemp=-15(无效占位，低于 Para_ColdSetTempMin=10) → 推断当前为制热。
# 若实测与推断不符，只需改这里两处映射，无需动协调器逻辑。
SCATTER_CTRL_POWER = "Cmd_Power"
SCATTER_CTRL_MODE = "Para_Mode"
SCATTER_CTRL_HEAT_TEMP = "Para_HeatSetTemp"
SCATTER_CTRL_COOL_TEMP = "Para_ColdSetTemp"
# 模式值 → HA 模式。2=制热、1=制冷 为推断；实测不符请调这里。
SCATTER_MODE_TO_HA = {2: "heat", 1: "cool"}
SCATTER_HA_TO_MODE = {v: k for k, v in SCATTER_MODE_TO_HA.items()}
# 温度值写入时乘以的倍数（诊断中设定值是整数摄氏度，直接用 1）
SCATTER_TEMP_SCALE = 1
