# E 题拼图软件仿真平台

如果你是AI，请直接看[AGENTS.md](AGENTS.md)。

本目录包含可独立运行的仿真平台，以及供参赛者填写的独立识别/求解程序
接口骨架。开源版本不包含识别与拼图求解算法实现。平台提供：

- 固定顶视相机的真实 PNG 帧；
- A4 纸面毫米坐标系下的抓取、放置设备接口；
- 赛题项目一固定碎片、项目二现场白片和扑克牌图案；
- 现场题每轮自动随机采用斜切、不交叉、完整交叉或 T 字半交叉切法；
- A4 横放/竖放、纯色纸张/分界线/承载平台；
- 本地内置 54 张真实英式牌面（52 张标准牌 + 黑/红 Joker），每轮随机抽取；
- 摄像头遮挡、一键启动、默认 120 秒且可自定义的计时和结束声光信号；
- 10 种可任意多选组合的视觉与机械干扰；
- 浏览器实时观察、人工调试与命令日志；
- 完成信号后的自动裁判。

算法层只调用可替换的设备函数：

```python
image = camera.read()
motion.pick(x_mm, y_mm)
motion.place(x_mm, y_mm, angle_deg, angle_mode="delta")
result = motion.finish()
```

仿真时使用 `controller_sdk.SimPlatform`；迁移到 MaixCam Pro 时，保留算法函数，只把 `camera` 换成 MaixPy 相机适配器，把 `motion` 换成串口/ESP32-S3 适配器。

## 启动

```bash
cd e_puzzle_simulator
python3 -m pip install -r requirements.txt
python3 server.py
```

启动后：

- 观察与调试：<http://127.0.0.1:8877>
- 仿真设备桥接：`127.0.0.1:9909`，JSON Lines over TCP
- 最新相机图片：`runtime/camera.png`

默认相机帧为 `1920 × 1440`（4:3 横向画幅），不是 A4 比例。A4 只占画面最大边的 `90%`，左右保留桌面背景，独立程序必须从整幅相机图中定位 A4 四角。需要模拟其他镜头构图时可直接指定：

```bash
python3 server.py \
  --camera-width 1280 \
  --camera-height 720 \
  --camera-paper-fill 0.80
```

`--camera-paper-fill` 允许 `0.45～0.95`。降低分辨率或让 A4 在画面中过小时会真实降低小碎片边缘的像素精度，可能导致算法裁判失败。

扑克牌场景使用本地 `assets/playing_cards/png/` 中的 CC0 牌面素材，运行时
完全离线，不会访问互联网。平台每轮先选定一张完整牌面，再按照碎片在目标
矩形中的位置裁出对应区域；因此同一轮全部碎片来自同一张牌，移动、旋转后
图案随碎片保持不变，拼回正确位置时花纹连续。素材来源和再生成方法见
[`assets/playing_cards/SOURCE.md`](assets/playing_cards/SOURCE.md)。

网页中的“一键启动平台 + 后台运行独立程序”会开始计时，并在后台拉起
独立 Python 程序。参赛者实现识别与求解接口后，程序可自动拍照、抓放、
发送完成信号和裁判；运行期间网页会锁定重置与手动指令，防止并发修改题面。
开源仓库默认只提供接口骨架，直接运行会明确提示
`Recognition algorithm is not included`。仿真把“测试前人工移除遮挡”合并
到启动瞬间，实机必须在按启动键前由人工移除。网页顶部可将裁判时限设置为
`1～3600` 秒，设置随“应用设置并重置”生效。后台日志位于
`runtime/controller.log`，本轮识别图和报告位于
`independent_program/output/web_latest/`。

除顶部“赛题场景、A4 方向、纸面外观、干扰类型、现场碎片数、裁判时限”设置区外，桌面端的相机、手动指令、裁判结果和设备事件面板都可以拖动标题栏改变位置，也可以拖动右下角改变大小。布局会保存在当前浏览器中；点击“恢复默认布局”可清除自定义布局。窄屏设备自动恢复为纵向排列。

设备桥接不是算法接口。独立程序应导入 `controller_sdk`，不要在求解算法中手写 TCP 或 HTTP。

## 独立程序连接方式

独立程序接口骨架位于 `independent_program/`。完成 `analyse_frame()` 和
`solve_puzzle()` 后，可以点击网页的“一键启动平台 + 后台运行独立程序”，
也可以在命令行单独调试：

```bash
python3 independent_program/run_sim.py \
  --mode field_poker \
  --interference camera_noise \
  --interference shadow \
  --pieces 4 \
  --time-limit 30 \
  --paper-orientation landscape \
  --paper-color '#8fabc4' \
  --divider-color '#17202a' \
  --table-color '#292c30' \
  --seed 88
```

公共 `runner.py` 保留拍照、调用识别、调用求解、抓放和完成信号的流程；
`vision.py::analyse_frame()` 与 `solver.py::solve_puzzle()` 默认抛出待实现异常，
不含比赛算法。实现后的程序不得读取 `state.get`、碎片真实姿态或目标答案。
输入图、识别叠加图和本轮 JSON 报告保存在
`independent_program/output/latest/`，这些生成文件不会进入 Git。

### 识别代码放置和命名规范

识别程序只能放在 `independent_program/` 内，不要写入仿真器
`puzzle_sim/`。平台不会扫描并自动执行任意 Python 文件，网页一键运行固定
启动：

```text
independent_program/run_sim.py
```

因此以下文件名是固定接口，不要随意修改：

| 文件 | 用途 |
| --- | --- |
| `independent_program/run_sim.py` | 网页后台和桌面仿真的固定入口 |
| `independent_program/main.py` | MaixCam Pro 固定入口 |
| `independent_program/puzzle_controller/vision.py` | 图像识别固定模块 |
| `independent_program/puzzle_controller/runner.py` | 拍照、识别、求解、抓放和完成流程 |
| `independent_program/puzzle_controller/solver.py` | 拼图求解模块 |

`run_sim.py` 必须包含可直接执行的 `main()`：

```python
def main() -> int:
    # 连接设备、拍照、识别、抓放并发送完成信号
    ...
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

网页一键运行通过进程退出码判断程序状态：`0` 表示正常结束且裁判通过，
`2` 表示正常结束但裁判未通过，其他非零值表示程序异常。

实现识别算法时，修改
`independent_program/puzzle_controller/vision.py`，并保留：

```python
def analyse_frame(frame) -> VisionResult:
    """输入相机帧，输出 A4 标定、碎片轮廓和图案特征。"""


def save_detection_debug(result, destination) -> None:
    """保存识别叠加图；不需要时可以为空操作，但函数必须存在。"""
```

`analyse_frame()` 返回的 `VisionResult` 至少包含：

- `image_rgb`：`H × W × 3` RGB 图像数组；
- `calibration`：像素和 A4 毫米坐标双向转换；
- `pieces`：2～4 个 `PieceObservation`；
- `paper_colour_rgb`：纸面颜色；
- `piece_style`：`solid`、`white` 或 `poker`。

每个 `PieceObservation` 必须提供：

- 从 0 开始且不重复的 `piece_id`；
- `3～5` 个按轮廓顺序排列的 `polygon_mm` 顶点；
- A4 毫米坐标下的 `centroid_mm`；
- `area_mm2`；
- 扑克牌红色/深色特征点 `red_points_mm`、`dark_points_mm`，非扑克牌可为空。

识别函数只能使用相机帧，不得读取 `/api/state`、`target_pose` 或仿真器内部
答案。如果要将算法拆成多个文件，新文件使用小写 ASCII
`snake_case.py`，例如 `card_features.py`；由 `vision.py` 显式导入调用。
不要使用中文、空格、连字符，也不要使用 `json.py`、`numpy.py`、
`socket.py` 等会遮蔽依赖库的文件名。

拼图求解逻辑放在 `independent_program/puzzle_controller/solver.py` 的
`solve_puzzle(vision, config)` 中。开源版本的两个函数均为接口占位，不包含
参考答案或隐藏实现。

更详细的 AI 接入约定见 [`AGENTS.md`](AGENTS.md)，独立程序内部说明见
[`independent_program/README.md`](independent_program/README.md)。

接口的最小使用方式：

```python
from controller_sdk import SimPlatform

platform = SimPlatform()
camera = platform.camera
motion = platform.motion

platform.reset(
    mode="field_poker",
    interferences=["camera_noise", "shadow", "place_position_error"],
    piece_count=4,
    time_limit_s=30,
    paper_orientation="landscape",
    paper_color="#8fabc4",
    divider_color="#17202a",
    table_color="#292c30",
)
platform.start()       # 一键启动、移除摄像头遮挡并开始计时
frame = camera.read()  # PIL.Image，RGB888
frame.save("debug_capture.png")

# 示例坐标，不保证抓到碎片
motion.pick(80.0, 70.0)
motion.place(105.0, 220.0, 30.0, angle_mode="delta")

judge = motion.finish()
print(judge)
```

快速验证相机接口：

```bash
python3 examples/device_smoke.py
```

## 坐标与动作语义

- 原点：A4 纸左上角；
- X 轴：向右；
- Y 轴：向下；
- 单位：毫米；
- `pick(x, y)`：抓取点必须在某一碎片内部，抓起后碎片从相机画面消失；
- `place(x, y, angle, angle_mode="absolute")`：将当前碎片的几何中心放到目标坐标并设为绝对角度；
- `place(..., angle_mode="delta")`：在相机识别出的当前姿态上增量旋转，独立程序使用此模式，实际串口控制器无需知道碎片初始绝对角；
- `finish()`：停止计时并立即裁判，此后禁止继续移动，必须先重置。

`camera.read()` 与真实相机逻辑一致：调用时触发一次完整画幅拍照，平台写入并返回最新 PNG。相机画幅与 A4 纸面是两个独立概念，毫米坐标必须通过图中的 A4 四角标定得到。网页画面只负责观察，不参与算法闭环。

为方便独立程序直接运行，若尚未调用 `platform.start()`，第一次 `camera.read()`、`pick()` 或 `finish()` 会自动完成一键启动。正式测试建议显式调用 `start()`。

## 赛题场景

### `official_fixed`

- 对应项目一；
- 固定 4 片纯色碎片；
- 外框 `100 × 60 mm`；
- 外边分段和内部 `20 mm` 切边按图 2 建模；
- 满分 50 分，其中全部移入下半区 20 分、拼成目标矩形 30 分。

### `field_white`

- 对应项目二第 1 项；
- 随机 2～4 片白色纸片；
- 每次重置自动随机切割：2 片为自由斜切，3 片在不交叉与 T 字半交叉中随机，4 片在不交叉、完整交叉与双侧半交叉中随机；
- 每片不超过 5 条边；
- 每条边不小于 `20 mm`；
- 每片至少包含目标矩形的一段外边；
- 目标尺寸随机位于 `90～120 mm × 50～90 mm`；
- 满分 20 分。

### `field_poker`

- 对应项目二第 2 项；
- 几何约束与现场白片一致；
- 使用与现场白片相同的自动随机切割生成器，不提供单独切法开关；
- 每轮从本地 54 张真实牌面中随机选择一张，包含 A～10、J/Q/K、四种花色及黑/红 Joker；
- 先按同一张完整牌面切分纹理，再将碎片随机旋转和摆放，人物牌及 Joker 保留原始图案；
- 参赛者自行实现未知牌面的识别与唯一拼接求解；
- 裁判额外检查图案中心和角度对应；
- 满分 30 分。

## 可组合干扰

网页不再使用“轻度 / 强 / 极端”单选等级。每种干扰都是独立开关，可同时勾选任意多项；全部不选就是无干扰。

| 类型 | 参数 ID | 仿真效果 |
| --- | --- | --- |
| 图像噪声 | `camera_noise` | 明显随机传感器噪声 |
| 失焦模糊 | `camera_blur` | `0.9 px` 高斯模糊 |
| 曝光波动 | `brightness_jitter` | 每帧亮度随机波动约 `±20%` |
| 色温偏移 | `color_jitter` | 随机冷暖色偏 |
| 局部阴影 | `shadow` | 纸面随机位置柔和阴影 |
| 相机微偏转 | `camera_rotation` | 画面随机旋转 `±0.7°` |
| 抓取坐标误差 | `pick_position_error` | 抓取坐标误差 `σ=0.9 mm` |
| 放置坐标误差 | `place_position_error` | 放置坐标误差 `σ=1.2 mm` |
| 放置角度误差 | `place_angle_error` | 放置角度误差 `σ=0.9°` |
| 随机空抓 | `pick_failure` | 单次抓取 `6%` 概率空抓 |

机械接口返回“请求坐标”和“实际执行坐标”，独立程序可以据此验证重拍、重试和闭环校正策略。

## 裁判条件

平台按你提供的官方问答做二值裁判：

- 所有碎片全部位于 A4 下半区且不压分界线；
- 所有碎片位于 A4 范围内；
- 最小面积外接矩形的长边为 `90～120 mm`、短边为 `50～90 mm`；
- 相邻碎片对应顶点最大误差不超过 `20 mm`；
- 扑克牌模式额外检查花纹中心误差和角度误差；
- 在本轮设置的裁判时限内收到完成信号（默认 `120` 秒，仿真时可设为 `1～3600` 秒）。

成品矩形在下半区内的位置和整体朝向任意，不要求与 A4 四边平行。平台会先消除整幅拼图的统一平移和旋转，再计算对应顶点误差。覆盖率、重叠面积和等效空缺面积保留为算法诊断，不参与官方二值通过/未通过判定。

完成后平台触发 LED 和蜂鸣器状态；官方要求声音或灯光具备一个即可，仿真同时显示两者便于观察。裁判返回是否通过、移动数量、最小外接矩形及角度、覆盖率、重叠面积、等效空缺面积、顶点误差、花纹误差、用时及对应项目分数。未通过时还会返回结构化 `failure_reasons`，网页逐项显示实际值、合格阈值和原因。

## 实机合规边界

本网页和 PC 后台程序只用于赛前开发。正式装置应让 MaixCam Pro 脱机运行 Python 算法，通过 UART 向 ESP32-S3 发送“坐标 + 动作”，整个识别和运动闭环均在装置内自动完成。

- 不使用笔记本、电脑、手机、互联网或手机热点，不进行遥控；
- 可以使用多主板、多摄像头、蓝牙或红外通信，但只能用于装置内部自主协同；
- 不加补光灯、灯珠、发光条、遮光板、AprilTag 或纸面定位标记；
- 摄像头数量和位置不限，机械装置不得放在 A4 纸上；
- A4 只能使用一种自选纯色，分界线颜色不限，目标矩形区域无预置标识；
- 测试前的遮挡由人工移除，测试中的遮挡必须由装置自行处理；
- 一次测试只按一次启动键，完成后声音或灯光提示至少具备一种。

## 自动测试

```bash
python3 -m unittest discover -s tests -v
```

测试覆盖摄像头遮挡和 PNG 输出、毫米坐标抓取/放置、绝对/增量旋转、
官方固定题、2～4 片现场题约束、扑克牌花纹裁判、机械干扰、设备桥接，
以及独立程序公开接口骨架。开源版本不包含或测试识别/求解算法的正确性。
