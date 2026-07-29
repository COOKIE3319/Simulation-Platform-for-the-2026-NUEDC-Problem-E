# E 题拼图仿真平台：AI 操作手册

本文件只面向接手本项目的 AI 代理。人类用户文档见 `README.md`。

## 1. 项目位置与目标

- 项目根目录：包含本 `AGENTS.md` 与 `server.py` 的仓库根目录
- 网页控制台：`http://127.0.0.1:8877`
- 仿真设备桥接：`127.0.0.1:9909`，JSON Lines over TCP
- 最新相机帧：`runtime/camera.png`
- 推荐设备适配器：`controller_sdk.SimPlatform`

平台模拟固定顶视相机、A4 纸、随机拼图碎片、抓取/放置机构、干扰、
计时、声光提示和最终裁判。网页用于观察和人工操作；算法程序应通过
`controller_sdk` 调用相机与运动设备。

开源版本只保留独立程序架构和接口，故意不包含图像识别及拼图求解算法。
`vision.py::analyse_frame()` 和 `solver.py::solve_puzzle()` 默认抛出待实现
异常。不要将这个接口骨架描述为“自带可运行识别算法”。

## 2. AI 必须遵守的边界

1. “一键启动平台 + 后台运行独立程序”会启动 `independent_program`。
2. `SimPlatform.debug_state()`、`GET /api/state` 和网页状态中含有碎片真实
   姿态及 `target_pose`。它们只允许用于平台开发、测试和故障定位，绝不能
   作为被测识别/求解算法的输入，否则等同于读取答案。
3. 被测算法的正常信息闭环只能是：
   `camera.read()` → 图像处理 → `motion.pick/place()` → `motion.finish()`。
4. 不要为了检查服务而重复启动服务器。先请求 `/api/state`；只有端口确实
   未监听时才启动新实例。
5. 不要停止不属于当前 AI 启动的服务器进程。需要重启时，先确认进程及
   工作目录。
6. 一轮完成裁判后平台进入 `judged`，继续动作会返回 `run_finished`；
   开始下一轮必须先 `reset()`。

## 3. 启动与健康检查

首次安装依赖：

```bash
python3 -m pip install -r requirements.txt
```

如果遇到依赖无法安装，请检查用户有没有clash代理，一般是7897端口，如果没有，提醒用户开启。

先检查服务是否已经运行：

```bash
curl -fsS http://127.0.0.1:8877/api/state
```

返回形如 `{"ok":true,"result":...}` 即表示网页服务和模拟器正常，不要再
启动第二个实例。未运行时：

```bash
python3 server.py
```

默认启动信息：

```text
Web console:  http://127.0.0.1:8877
Device bridge: tcp://127.0.0.1:9909
Camera image:  .../runtime/camera.png
```

可选相机参数：

```bash
python3 server.py \
  --camera-width 1280 \
  --camera-height 720 \
  --camera-paper-fill 0.80
```

限制：

- 相机宽、高至少 `320 px`；
- `camera-paper-fill` 范围为 `0.45～0.95`；
- 相机画幅不等于 A4 比例，算法需要从完整画面定位 A4。

设备桥接检查：

```bash
python3 - <<'PY'
from controller_sdk import SimPlatform
print(SimPlatform().ping())
PY
```

预期结果包含：

```python
{"protocol_version": 1, "device": "e-puzzle-simulator"}
```

## 4. 推荐的 Python 使用方式

优先使用 SDK，不要在算法中直接实现 TCP 或 HTTP：

```python
from controller_sdk import SimPlatform

platform = SimPlatform(host="127.0.0.1", port=9909)

state = platform.reset(
    seed=88,
    mode="field_poker",
    interferences=[],
    piece_count=4,
    time_limit_s=120,
    paper_orientation="portrait",
    paper_color="#8fabc4",
    divider_color="#17202a",
    table_color="#292c30",
)

platform.start()
image = platform.camera.read()  # PIL.Image，RGB

# 以下坐标只是接口示例，不保证抓到碎片。
platform.motion.pick(80.0, 70.0)
platform.motion.place(
    105.0,
    220.0,
    30.0,
    angle_mode="delta",
)

judge = platform.motion.finish()
print(judge["success"], judge["failure_summary"])
```

`camera.read()`、第一次 `pick()` 或 `finish()` 在未显式启动时会自动启动本轮
并开始计时。为了让执行顺序清楚，正式流程仍应显式调用 `platform.start()`。

## 5. 识别程序的放置位置与调用规范

### 5.1 固定目录

独立识别和求解程序必须放在：

```text
independent_program/
```

不要把识别算法放入 `puzzle_sim/`、`controller_sdk/` 或 `static/`：

- `puzzle_sim/` 是仿真环境；
- `controller_sdk/` 是可替换的设备接口；
- `static/` 是网页；
- `independent_program/` 才是被测的相机识别、拼图求解和动作决策程序。

当前结构：

```text
independent_program/
├── run_sim.py                       # 网页和桌面仿真的固定入口
├── main.py                          # MaixCam Pro 的固定入口
├── app.yaml                         # MaixCam 应用描述
└── puzzle_controller/
    ├── __init__.py                  # Python 包标记
    ├── vision.py                    # 固定识别模块
    ├── solver.py                    # 拼图求解
    ├── runner.py                    # 拍照、识别、抓放、完成流程
    ├── geometry.py                  # 几何工具
    └── maix_device.py               # MaixCam/ESP32-S3 设备适配
```

### 5.2 平台如何调用

网页“一键启动平台 + 后台运行独立程序”不会扫描目录，也不会自动寻找任意
Python 文件。服务器固定执行：

```text
independent_program/run_sim.py --no-reset --host 127.0.0.1 --port 9909 ...
```

因此 `run_sim.py` 文件名不可随意修改，并必须包含：

```python
def main() -> int:
    ...
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

退出码约定：

- `0`：程序正常结束且仿真裁判通过；
- `2`：程序正常结束，但裁判未通过；
- 其他非零值：程序异常。

`run_sim.py` 创建 `PuzzleController` 后，`runner.py` 固定调用：

```python
vision = analyse_frame(frame)
save_detection_debug(vision, debug_path)
```

所以实现图像识别算法时，应修改：

```text
independent_program/puzzle_controller/vision.py
```

不能只新建 `recognition.py`、`detect.py` 或其他文件并期待平台自动调用。

### 5.3 `vision.py` 必须保留的公开接口

`runner.py` 和 `solver.py` 依赖以下名称：

```python
def analyse_frame(frame: Any) -> VisionResult:
    """从一帧相机图像得到 A4 标定、碎片轮廓和花纹特征。"""


def save_detection_debug(
    result: VisionResult,
    destination: str | Path,
) -> None:
    """保存识别叠加图；不需要调试图时也必须保留此函数，可实现为空操作。"""
```

并且必须保留或兼容以下数据类型：

```python
@dataclass
class Calibration:
    pixel_to_mm_matrix: np.ndarray
    mm_to_pixel_matrix: np.ndarray
    paper_corners_px: list[tuple[float, float]]
    paper_width_mm: float
    paper_height_mm: float

    def pixel_to_mm(self, point): ...
    def mm_to_pixel(self, point): ...


@dataclass
class PieceObservation:
    piece_id: int
    polygon_mm: list[tuple[float, float]]
    centroid_mm: tuple[float, float]
    area_mm2: float
    red_points_mm: list[tuple[float, float]]
    dark_points_mm: list[tuple[float, float]]


@dataclass
class VisionResult:
    image_rgb: np.ndarray
    calibration: Calibration
    pieces: list[PieceObservation]
    paper_colour_rgb: tuple[float, float, float]
    piece_style: str
```

返回约束：

- `image_rgb`：`H × W × 3` 的 RGB `uint8` 数组；
- `pieces`：必须识别出 `2～4` 块；
- `piece_id`：从 `0` 开始且不得重复；
- `polygon_mm`：按轮廓顺序排列的 `3～5` 个 A4 毫米坐标顶点；
- `centroid_mm`：同一 A4 毫米坐标系中的抓取中心；
- `area_mm2`：碎片面积；
- `red_points_mm`、`dark_points_mm`：扑克牌红色和深色图案特征点；
  非扑克牌模式可以为空列表；
- `piece_style`：只能为 `solid`、`white` 或 `poker`。

`analyse_frame()` 的输入来自 `camera.read()`。仿真时通常是
`PIL.Image.Image`；迁移 MaixCam 时也可能是能转换为 RGB 数组的相机图像
对象。识别函数不得读取 `/api/state`、`target_pose` 或仿真器内部文件。

当前开源实现会抛出 `RecognitionNotImplementedError`。拼图求解入口是：

```python
def solve_puzzle(
    vision: VisionResult,
    config: SolverConfig,
) -> AssemblySolution:
    ...
```

位于 `puzzle_controller/solver.py`，当前会抛出
`SolveNotImplementedError`。实现必须返回每块碎片的刚体变换及解的诊断
字段，供 `runner.py` 生成抓放动作和报告。

### 5.4 完整程序入口必须做什么

无论内部算法如何改写，`run_sim.py::main()` 最终必须完成以下流程：

```python
platform.start()
frame = platform.camera.read()
vision = analyse_frame(frame)
# 根据 vision 求出移动方案
platform.motion.pick(...)
platform.motion.place(...)
judge = platform.motion.finish()
```

如果重写整个控制流程而不使用 `PuzzleController`，仍需保留
`run_sim.py::main()` 作为仿真入口，并且最后必须调用 `motion.finish()`；
否则平台不会进行裁判。

MaixCam Pro 上的入口固定为 `independent_program/main.py`，同样应包含：

```python
def main() -> None:
    ...


if __name__ == "__main__":
    main()
```

### 5.5 文件命名规范

- 平台固定入口必须命名为 `run_sim.py`；
- MaixCam 固定入口必须命名为 `main.py`；
- 当前固定识别模块必须命名为 `vision.py`；
- Python 包目录必须保留 `puzzle_controller/__init__.py`；
- 新增辅助模块使用小写 ASCII `snake_case.py`，例如
  `card_features.py`、`contour_filter.py`；
- 不使用中文、空格或连字符命名 Python 文件；
- 不得命名为 `json.py`、`socket.py`、`typing.py`、`numpy.py`、`PIL.py`
  或 `controller_sdk.py`，避免遮蔽依赖模块；
- 测试文件使用 `test_<模块名>.py`；
- 识别输出只能放在 `independent_program/output/`，不要写入源码目录。

如果需要把算法拆到新文件中，让 `vision.py` 显式导入并调用它；平台仍只通过
上述固定接口进入识别流程。

## 6. 场景重置参数

`platform.reset(...)` 支持：

| 参数 | 合法值 | 说明 |
| --- | --- | --- |
| `seed` | 整数或 `None` | 固定随机题面，便于复现 |
| `mode` | `official_fixed` | 项目一，固定 4 片 |
|  | `field_white` | 项目二，现场白片 |
|  | `field_poker` | 项目二，随机真实扑克牌面 |
| `piece_count` | `2`、`3`、`4` 或 `None` | 仅现场题有效，`None` 为随机 |
| `paper_orientation` | `portrait`、`landscape` | A4 竖放或横放 |
| `paper_color` | `#RRGGBB` | A4 纯色 |
| `divider_color` | `#RRGGBB` | 上下区域分界线 |
| `table_color` | `#RRGGBB` | A4 外承载平台 |
| `time_limit_s` | `1～3600` | 本轮裁判时限 |
| `interferences` | 字符串数组 | 可组合干扰；空数组表示无干扰 |

可组合干扰 ID：

```text
camera_noise
camera_blur
brightness_jitter
color_jitter
shadow
camera_rotation
pick_position_error
place_position_error
place_angle_error
pick_failure
```

新代码应使用 `interferences=[...]`。旧的 `interference="none|mild|strong|extreme"`
仍被兼容，但网页使用的是可多选干扰。

现场题没有单独的切割方式参数。每次 `reset()` 会根据碎片数自动随机选择
单刀斜切、多刀不交叉、完整交叉、T 字半交叉或双侧半交叉。实际结果记录在
`state["scene"]["cut_variant"]` 和 `cut_variant_label`。所有候选都会先检查：

- 数量不大于 4；
- 每片 3～5 条边；
- 每条边不短于 20 mm；
- 每片至少有一条边位于目标矩形外边；
- 所有碎片总面积与目标矩形面积一致。

## 7. 相机和坐标

`platform.camera.read()` 每调用一次就触发一次新拍照：

- 返回：`PIL.Image`，模式 `RGB`；
- 文件：覆盖写入 `runtime/camera.png`；
- 默认画面：`1920 × 1440`、`RGB888`；
- A4 原点：纸张左上角；
- X 轴：向右；
- Y 轴：向下；
- 运动坐标单位：毫米。

`platform.camera.read_path()` 返回最新拍照文件的 `Path`。网页可通过
`GET /api/camera.png` 查看同一帧。

初始状态 `camera_covered=true`，图像为测试前遮挡。调用 `start()` 或首次
拍照会模拟人工移除测试前遮挡，此后相机显示实际场景。

## 8. 抓取与放置

### 抓取

```python
result = platform.motion.pick(x_mm, y_mm)
```

抓取点必须落在某块碎片内部。成功后：

- `result["piece_id"]`：碎片编号；
- `result["requested"]`：请求坐标；
- `result["executed"]`：加入机械干扰后的实际坐标；
- 被抓碎片从相机画面消失；
- 同一时刻只能抓一块。

### 放置

```python
result = platform.motion.place(
    x_mm,
    y_mm,
    angle_deg,
    angle_mode="absolute",
)
```

`x_mm, y_mm` 表示碎片几何中心的目标位置。

- `absolute`：把碎片绝对角度设为 `angle_deg`；
- `delta`：在碎片当前角度上增加 `angle_deg`；
- 返回的 `result["pose"]` 是加入机械干扰后的实际执行姿态。

实机算法通常更适合使用 `delta`，因为它只需要从相机估计需要旋转的角度差。

建议每次抓放后重新拍照做闭环确认。`pick_failure`、坐标误差和角度误差均
可能导致重试。

## 9. 完成与裁判

```python
judge = platform.motion.finish()
```

调用后立即停止计时、进入 `judged` 并给出声光状态。必须检查：

```python
judge["success"]
judge["failure_summary"]
judge["failure_reasons"]
judge["score"]
judge["elapsed_s"]
judge["time_valid"]
```

失败时不要只输出“未通过”。逐项读取：

```python
for reason in judge["failure_reasons"]:
    print(reason["code"])
    print(reason["title"])
    print(reason["message"])
    print(reason["requirement"])
```

常见失败代码：

| 代码 | 含义 |
| --- | --- |
| `pieces_not_in_lower_half` | 有碎片未完全进入下半区或压分界线 |
| `outside_a4` | 成品有部分超出 A4 |
| `gripper_not_empty` | 发送完成信号时仍抓着碎片 |
| `invalid_rectangle_dimensions` | 最小外接矩形尺寸不在题目范围 |
| `vertex_error_too_large` | 相邻碎片对应顶点误差超过 20 mm |
| `poker_pattern_mismatch` | 扑克牌碎片的相对图案位置或角度错误 |
| `time_limit_exceeded` | 用时超过本轮自定义时限 |

`coverage_too_low` 和 `overlap_too_large` 当前保留为诊断信息；是否参与二值
判定应以 `failure_reasons` 和 `judge_basis` 的实际返回为准，不要自行猜测。

成品矩形只要完整位于 A4 下半区即可，整体位置和整体朝向任意，不要求与
A4 边平行。

## 10. 扑克牌场景

本地牌面位于：

```text
assets/playing_cards/png/
```

包括 52 张标准英式牌面及黑、红 Joker，共 54 张。运行时不联网。

`field_poker` 每轮先随机选择一张完整牌面，再按照各碎片在目标矩形中的位置
裁切纹理，最后随机摆放和旋转碎片。因此：

- 同一轮所有碎片来自同一张牌；
- 移动和旋转碎片时图案与碎片绑定；
- 正确拼合后图案连续；
- 网页“本轮牌面”只用于仿真观察；
- 算法不得通过 `/api/state` 读取 `poker_pattern` 代替图像判断。

素材清单与哈希在 `assets/playing_cards/png/manifest.json`，来源说明在
`assets/playing_cards/SOURCE.md`。

## 11. HTTP 接口仅用于网页和平台调试

成功响应统一为：

```json
{"ok": true, "result": {}}
```

失败响应统一为：

```json
{
  "ok": false,
  "error": {
    "code": "错误代码",
    "message": "可读错误说明"
  }
}
```

接口：

| 方法 | 路径 | 请求体 |
| --- | --- | --- |
| `GET` | `/api/state` | 无 |
| `GET` | `/api/camera.png` | 无 |
| `POST` | `/api/reset` | 与 `reset()` 同名参数 |
| `POST` | `/api/start` | `{}` |
| `POST` | `/api/capture` | `{}` |
| `POST` | `/api/pick` | `{"x_mm":80,"y_mm":70}` |
| `POST` | `/api/place` | `{"x_mm":105,"y_mm":220,"angle_deg":30,"angle_mode":"delta"}` |
| `POST` | `/api/finish` | `{}` |
| `POST` | `/api/controller/run` | `{}`，启动独立程序 |

示例：

```bash
curl -fsS -X POST http://127.0.0.1:8877/api/reset \
  -H 'Content-Type: application/json' \
  -d '{"mode":"field_poker","piece_count":4,"interferences":[]}'

curl -fsS -X POST http://127.0.0.1:8877/api/capture \
  -H 'Content-Type: application/json' \
  -d '{}'
```

后台独立程序运行期间，网页会禁止重置和手动动作并返回
`controller_running`。只验证平台时不要请求 `/api/controller/run`。

## 12. 生命周期与常见设备错误

正常状态顺序：

```text
armed -> running -> judged -> reset -> armed
```

- `armed`：题面已生成，相机仍可能遮挡；
- `running`：已经启动并计时；
- `judged`：已收到完成信号，必须重置后才能继续。

常见错误：

| 代码 | 处理 |
| --- | --- |
| `pick_missed` | 抓取点不在碎片内部，重新拍照和定位 |
| `pick_failed` | 随机空抓，重新拍照并自动重试 |
| `gripper_busy` | 已抓着一块，先放置 |
| `gripper_empty` | 没有抓取碎片，不能放置 |
| `invalid_angle_mode` | 使用 `absolute` 或 `delta` |
| `run_finished` | 本轮已裁判，先重置 |
| `invalid_coordinate` | 坐标或角度必须是有限数值 |
| `invalid_piece_count` | 现场题使用 2、3 或 4 片 |
| `invalid_color` | 颜色必须是 `#RRGGBB` |
| `controller_running` | 等待独立程序结束，不要并发修改题面 |

## 13. AI 的平台验收流程

当用户要求“确保仿真平台正常”，按以下顺序执行：

1. `curl -fsS http://127.0.0.1:8877/api/state`，复用已运行的服务；
2. 编译检查平台代码；
3. 运行平台侧测试，不运行独立识别程序测试；
4. 网页选择一个场景并应用重置；
5. 点击“相机拍照”，确认页面状态、拍照次数、本轮牌面等更新；
6. 查看 `runtime/camera.png`，确认 A4、分界线和碎片可见；
7. 对需要裁判验证的改动，用平台测试中的真实目标姿态构造精确解；
8. 确认失败裁判同时返回具体 `failure_reasons`；
9. 向用户报告网页地址、测试数量、当前场景和未验证的范围。

推荐命令：

```bash

python3 -m py_compile \
  puzzle_sim/core.py \
  puzzle_sim/renderer.py \
  puzzle_sim/bridge.py \
  puzzle_sim/web.py \
  controller_sdk/sim_device.py \
  server.py

python3 -m unittest tests.test_platform.PuzzleSimulatorTests -v
python3 -m unittest tests.test_independent_program_contract -v
```

只验证平台时，不要运行：

```text
independent_program/run_sim.py
POST /api/controller/run
网页“一键启动平台 + 后台运行独立程序”按钮
```

平台验收完成的最低标准：

- `/api/state` 正常；
- `SimPlatform().ping()` 正常；
- 平台侧测试通过；
- 相机能生成有效 PNG；
- 抓取、放置和完成接口可调用；
- 正确拼合能通过裁判；
- 错误拼合能返回具体失败原因；
- 网页可显示场景、相机、计时、牌面和裁判结果。
