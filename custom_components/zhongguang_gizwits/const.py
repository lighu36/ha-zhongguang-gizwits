"""Constants for the Zhongguang Gizwits integration."""

DOMAIN = "zhongguang_gizwits"
# 机智云服务端只接受 TLS1.2 + AES128-SHA（无前向保密的老套件），HA 默认密码套件
# 不包含它，所以会话用 SSLCipherList.INSECURE（仍校验证书，只放宽套件）。
API_BASE = "https://api.gizwits.com"
DEFAULT_SCAN_INTERVAL = 5  # 2026-12-06 用户要求缩短轮询：10 秒 → 5 秒
MANUFACTURER = "中广欧特斯 (Gizwits)"

CONF_APP_ID = "app_id"
CONF_TOKEN = "token"
CONF_DID = "did"
CONF_PRODUCT_KEY = "product_key"
CONF_ACCOUNT = "account"            # 手机号，规范成 +86XXXXXXXXXXX
CONF_PASSWORD = "password"          # 明文密码（encrypt=False）或 App 抓到的密文（encrypt=True）
CONF_ENCRYPTED = "encrypted"

# ---------------------------------------------------------------- 连接方式
#
# cloud：走机智云 HTTP API（api.gizwits.com），需要账号密码换 token，受厂商云端可用性影响。
# local：直接连设备自身的 GAgent 局域网服务（TCP 12416），不经过任何服务器。
#        不依赖账号密码，断网也能用；但要求 HA 与设备在同一局域网。
CONF_CONNECTION = "connection"
CONNECTION_CLOUD = "cloud"
CONNECTION_LOCAL = "local"
CONNECTION_MODES = [CONNECTION_CLOUD, CONNECTION_LOCAL]

CONF_HOST = "host"                  # 本地模式：设备 IP
CONF_LAN_PORT = "lan_port"
CONF_BYTEORDER = "byteorder"        # 数据点数值字节序，本机实测 big
DEFAULT_LAN_PORT = 12416
DEFAULT_BYTEORDER = "big"

# 本地模式轮询：设备全量帧 720 字节，5 秒一次完全够用，而且局域网没有配额限制。
LOCAL_SCAN_INTERVAL = 5
LOCAL_HEARTBEAT_INTERVAL = 10
LOCAL_CONNECT_TIMEOUT = 10
LOCAL_READ_TIMEOUT = 12
LOCAL_WRITE_TIMEOUT = 8
# 连续失败多少次后放弃现有连接、重新握手（设备重启/换 IP 时会触发）
LOCAL_MAX_FAILURES = 3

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

# 用户临时加入：仅抑制“未经面板对照验证”的日志警告，不代表传感器映射已验证。
# 等 raw_attrs 与线控器读数对照完成后，再从这里移除并按实际映射处理。
MUTED_PRODUCT_KEYS = {"2deb4968b90941e1a90efc0f691bf69d"}

# 这台机器上报的是扁平命名变量，而不是 Mst_Temp / Slv1_Sensor 打包十六进制。
# 字段名来自用户 raw_attrs，含义为按变量名推断，尚未与线控器面板逐项确认。
NAMED_PRODUCT_KEY = "2deb4968b90941e1a90efc0f691bf69d"

# (sensor_key, 名称, raw_attrs 字段名, 类别, 默认启用)
# 类别只标“明显可信”的 temperature/frequency，其余先用 raw，避免给错单位。
NAMED_SENSOR_KEYS = [
    ("pk_data_room_temp", "室内温度", "Data_RoomTemp", "temp", True),
    ("pk_data_in_water_temp", "进水温度", "Data_InWaterTemp", "temp", True),
    ("pk_data_tank_temp", "水箱温度", "Data_TankTemp", "temp", False),
    ("pk_slv1_t_s", "1号机 吸气温度", "Slv1_C1_Ts", "temp", True),  # 面板对照确认 12.5
    ("pk_slv1_t_c", "1号机 蒸发温度", "Slv1_C1_Tc", "temp", True),  # 面板对照确认
    ("pk_slv1_t_d", "1号机 排气温度", "Slv1_C1_Td", "temp", True),  # 面板对照确认 65.5 °C
    ("pk_slv1_t_def", "1号机 翅片温度", "Slv1_C1_Tdef", "temp", True),  # 面板对照确认
    ("pk_slv1_tao", "1号机 室外环境温度", "Slv1_Tao", "temp", True),  # 面板对照确认 19.1
    ("pk_slv1_tin_ac", "1号机 回水温度", "Slv1_TinAC", "temp", True),  # 面板对照确认 43.1
    ("pk_slv1_tout_ac", "1号机 出水温度", "Slv1_ToutAC", "temp", True),  # 面板对照确认 46.7
    ("pk_slv1_pim_temp", "1号机 IPM温度", "Slv1_PimTemp1", "temp", True),
    ("pk_slv1_driver_temp", "1号机 PFC温度", "Slv1_DriverTemp1", "temp", True),  # 面板对照确认：PFC温度 49，JSON 50
    ("pk_slv1_comp_freq", "1号机 压缩机频率", "Slv1_CompRunFreq", "freq", True),
    ("pk_slv1_pd_t", "1号机 排气压力", "Slv1_Pd_t", "pressure", True),  # 面板对照确认：49.5 → 29.8 bar，系数 0.6
    ("pk_slv1_busbar_u", "1号机 母线电压", "Slv1_BusbarU1", "volt", True),
    ("pk_slv1_in_ac_u", "1号机 输入电压", "Slv1_InAcU1", "volt", True),
    ("pk_slv1_comp_i", "1号机 压缩机相电流", "Slv1_CompPhaseI1", "current", True),  # 面板对照确认 17.0 A
    ("pk_slv1_in_ac_i", "1号机 AC输入电流(原始)", "Slv1_InAcI1", "raw", False),
    ("pk_slv1_fan1", "1号机 直流风机1", "Slv1_DcFan1Spd1", "fan", True),   # 单位待面板确认
    ("pk_slv1_fan2", "1号机 直流风机2", "Slv1_DcFan2Spd1", "fan", True),   # 单位待面板确认
    ("pk_slv1_exv_cold", "1号机 制冷阀步数", "Slv1_C1_ExvColdSteb", "raw", True),
    ("pk_slv1_exv_hot", "1号机 制热阀步数", "Slv1_C1_ExvHotSteb", "raw", True),
    ("pk_slv1_acpump", "1号机 水泵", "Slv1__ACPump", "raw", False),
    ("pk_data_runstate", "运行状态", "Data_RunState", "raw", False),
    ("pk_cmd_power", "电源命令", "Cmd_Power", "raw", False),
    ("pk_para_mode", "模式参数(2=制热)", "Para_Mode", "raw", False),
    ("pk_para_room_set", "室内设定温度", "Para_RoomSetTemp", "temp", False),
    ("pk_para_heat_set", "制热设定水温", "Para_HeatSetTemp1", "temp", True),  # 官方 App 改温度后此字段变化，确认为真正的制热设定水温
    ("pk_para_cold_set", "制冷设定水温", "Para_ColdSetTemp1", "temp", True),  # 与 Para_HeatSetTemp1 对称；官方 App 切制冷时此字段=10
    ("pk_para_tank_set", "水箱设定温度", "Para_WaterTankSetTemp", "temp", False),
    ("pk_ctrl_softver", "控制板软件版本", "Ctrl_SoftVer", "raw", False),
    ("pk_slv1_softver", "1号机软件版本", "Slv1_SoftVer", "raw", False),
]

# 用户对照面板确认的缩放：
#   电压 ×10（53.9 → 539 V，41.1 → 411 V）
#   排气压力 ×0.6（49.5 → 29.7 ≈ 面板 29.8 bar；2026-12-05 同刻对比）
#   软件版本 ×100（2.1 → 面板 210）
NAMED_SENSOR_SCALE = {
    "pk_slv1_busbar_u": 10,
    "pk_slv1_in_ac_u": 10,
    "pk_slv1_pd_t": 0.6,
    "pk_slv1_softver": 100,
}

# 命名变量型号（本机）没有 Ctrl_Set，控制改走 Para_/Cmd_ 命名字段。
# 先只接制热目标水温一个字段，用户在线控器上确认后再扩展其它控制。
# 2026-12-06 用户用官方 App 改制热温度，只有 Para_HeatSetTemp1 变化（→40.5），
# 证实它才是真正的可写制热设定水温；Para_HeatSetTemp(=20) 不是面板上的设定值。
NAMED_HEAT_SETPOINT_ATTR = "Para_HeatSetTemp1"
NAMED_HEAT_SETPOINT_RANGE = (22.0, 55.0)   # 2026-12-06 用户按线控器确认：制热 22–55 °C
NAMED_HEAT_SETPOINT_STEP = 0.5              # 面板可设 40.5，说明支持 0.5 步进

# 制冷设定：与制热对称，走 Para_ColdSetTemp1（官方 App 切制冷时该字段=10）。
# 用户确认线控器有制冷调温，2026-12-06 起开放实体；范围 10–30 °C，步长同制热 0.5。
NAMED_COLD_SETPOINT_ATTR = "Para_ColdSetTemp1"
NAMED_COLD_SETPOINT_RANGE = (10.0, 30.0)
NAMED_COLD_SETPOINT_STEP = 0.5

# 2026-12-06 官方 App 对照确认：Cmd_Power 1=开/0=关；Para_Mode 1=制冷/2=制热。
NAMED_POWER_ATTR = "Cmd_Power"
NAMED_MODE_ATTR = "Para_Mode"
NAMED_MODE_MAP = {1: "cool", 2: "heat"}

# 本机「1号机组状态」第3页开关状态 → binary_sensor。
# (key, 名称, 原始字段, 亮起规则, 图标)
#   规则: "one" = 值==1 亮; "nz" = 值!=0 亮; "z" = 值==0 亮(故障位取反); "gt0" = 值>0 亮
# 只列 raw_attrs 里确实有字段的项；交流风机/PFC开关/升频/降频/稳频/
# 油温加热带/底盘电加热 云端未上报，做实体永远未知，故不建。
# 2026-12-06 补充：Slv1_PComOverHeatHalt = 压缩机过热停机保护（0=正常）。
NAMED_BINARY_SENSORS = [
    ("pk_bs_compressor",  "1号机 压缩机",      "Slv1_CompRunFreq",    "gt0", "mdi:cog"),
    ("pk_bs_pump",        "1号机 水泵状态",    "Slv1__ACPump",        "one", "mdi:pump"),
    ("pk_bs_fourway",     "1号机 四通阀",      "Slv1_FourWay",        "one", "mdi:valve"),
    ("pk_bs_evihyd",      "1号机 增焓电磁阀",  "Slv1_EviHyd",         "one", "mdi:valve"),
    ("pk_bs_defrost",     "1号机 除霜",        "Slv1_C1_DefAC",       "one", "mdi:snowflake-melt"),
    ("pk_bs_elec_heat",   "1号机 电加热",      "Mst_ACElecHeat",      "one", "mdi:heating-coil"),
    ("pk_bs_alarm",       "1号机 报警保护",    "Err_Unit",            "nz",  "mdi:alert-circle"),
    ("pk_bs_driver",      "1号机 驱动器状态",  "Slv1_CompDriverFail", "z",   "mdi:cog-outline"),
    ("pk_bs_overheat",    "1号机 压缩机过热停机保护", "Slv1_PComOverHeatHalt", "nz", "mdi:thermometer-alert"),
    ("pk_bs_antifreeze",  "1号机 防冻保护",    "Mst_ACAntiFreeze",    "nz",  "mdi:snowflake"),
    ("pk_bs_remote_off",  "1号机 远程关机",    "Mst_RemotePwrOff",    "nz",  "mdi:power-off"),
    ("pk_bs_dcpump",      "1号机 直流水泵",    "Slv1_DCPump",         "one", "mdi:pump"),
    # 2026-12-06 实验：所有 Para_Rev* 保留位中唯独 Para_Rev2 非零(=3)，
    # 厂商常把地暖阀/生活热水切换等扩展功能塞进保留位。待面板切换地暖阀验证。
    ("pk_bs_floor_valve", "1号机 地暖电磁阀(测试)", "Para_Rev2", "nz", "mdi:valve"),
]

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
