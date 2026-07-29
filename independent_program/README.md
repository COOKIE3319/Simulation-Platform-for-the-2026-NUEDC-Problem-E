# E 题独立拼图程序

这是和仿真平台分离的 Python 控制程序接口骨架。开源版本故意不包含图像
识别和拼图求解算法；参赛者需要实现 `analyse_frame()` 与
`solve_puzzle()`。算法层只能看到：

```python
frame = camera.read()
motion.pick(x_mm, y_mm)
motion.place(x_mm, y_mm, angle_delta_deg, angle_mode="delta")
motion.finish()
```

它不会读取仿真平台的内部状态、碎片编号、初始姿态、目标姿态或答案。

## 运行仿真

终端一：

```bash
cd e_puzzle_simulator
python3 server.py
```

终端二：

```bash
cd e_puzzle_simulator
python3 independent_program/run_sim.py \
  --mode official_fixed \
  --interference camera_noise \
  --interference place_position_error \
  --pieces 4 \
  --time-limit 30 \
  --paper-orientation landscape \
  --paper-color '#8fabc4' \
  --divider-color '#17202a' \
  --table-color '#292c30' \
  --seed 2026
```

`--interference` 每次启用一种干扰，可重复传入以叠加多项；不传即为无干扰。可选值与网页中的 10 个勾选项一致。`--time-limit` 设置本轮裁判时限，单位为秒，允许 `1～3600`，默认 `120`。`--paper-orientation` 可选 `portrait` 或 `landscape`，三个颜色参数均为纯色 `#RRGGBB`。

实现算法接口后，也可以只启动 `server.py`，在
<http://127.0.0.1:8877> 点击“一键启动平台 + 后台运行独立程序”。服务器
会把本程序作为独立后台进程启动，网页实时显示运行状态和最终裁判。未实现
接口时直接运行属于预期失败，日志会提示
`Recognition algorithm is not included`。

可选模式为 `official_fixed`、`field_white`、`field_poker`；碎片数为 2～4。加 `--no-reset` 时，程序直接处理网页里当前已经布置并启动的题面。

实现算法并成功执行后，每轮输出：

- `camera_input.png`：独立程序实际读取的相机图；
- `vision_detection.png`：A4 边界、碎片轮廓和抓取中心叠加图；
- `run_report.json`：识别、求解、每条动作和裁判结果。

默认保存到 `independent_program/output/latest/`。

## 识别程序接入规范

### 固定入口

网页“一键启动平台 + 后台运行独立程序”固定执行本目录下的 `run_sim.py`，
不会自动扫描其他 Python 文件。`run_sim.py` 必须保留：

```python
def main() -> int:
    ...


if __name__ == "__main__":
    raise SystemExit(main())
```

退出码 `0` 表示正常完成且裁判通过，`2` 表示完成但裁判未通过，其他非零
退出码表示异常。MaixCam Pro 固定入口是 `main.py`。

### 固定识别函数

`puzzle_controller/runner.py` 从 `puzzle_controller/vision.py` 导入并调用：

```python
def analyse_frame(frame) -> VisionResult:
    ...


def save_detection_debug(result, destination) -> None:
    ...
```

因此实现识别算法时应修改 `vision.py`，同时保留 `Calibration`、
`PieceObservation`、`VisionResult`、`analyse_frame` 和
`save_detection_debug` 这些公开名称。`VisionResult` 的字段契约为：

```python
VisionResult(
    image_rgb=...,          # H × W × 3 RGB uint8
    calibration=...,        # 像素/A4 毫米坐标双向转换
    pieces=[...],           # 2～4 个 PieceObservation
    paper_colour_rgb=...,   # 三通道纸面颜色
    piece_style=...,        # solid、white 或 poker
)
```

每个 `PieceObservation` 必须包含：

```python
PieceObservation(
    piece_id=...,           # 从 0 开始，不重复
    polygon_mm=...,         # 3～5 个按轮廓排列的 A4 毫米坐标顶点
    centroid_mm=...,        # 抓取中心
    area_mm2=...,
    red_points_mm=...,      # 非扑克牌可为空
    dark_points_mm=...,     # 非扑克牌可为空
)
```

识别代码不得读取仿真状态或 `target_pose`。如果完全重写控制流程，可以不使用
现有 `PuzzleController`，但仍必须保留 `run_sim.py::main()`，并在末尾调用
`motion.finish()` 触发裁判。

### 文件命名

- 固定文件：`run_sim.py`、`main.py`、`puzzle_controller/vision.py`；
- `puzzle_controller/__init__.py` 必须保留；
- 辅助模块使用小写 ASCII `snake_case.py`；
- 不使用中文、空格或连字符；
- 不使用 `json.py`、`socket.py`、`typing.py`、`numpy.py`、`PIL.py` 等
  会遮蔽依赖模块的名称；
- 测试文件命名为 `test_<模块名>.py`；
- 运行输出写入 `output/`，不要写入源码目录。

新建辅助识别模块后，必须由 `vision.py` 显式导入和调用；仅把文件放进目录
不会被平台自动发现。

## 公共架构

公共骨架只固定数据流，不给出比赛算法：

1. `runner.py` 从相机获取一帧；
2. 调用 `vision.py::analyse_frame(frame)`；
3. 调用 `solver.py::solve_puzzle(vision, config)`；
4. 按 `AssemblySolution` 发送抓取和放置动作；
5. 调用 `motion.finish()` 并保存报告。

以下内容由参赛者自行实现，仓库中没有参考逻辑：

- A4 定位及像素到毫米标定；
- 碎片分割、轮廓和扑克牌图案特征提取；
- 碎片匹配、拼图搜索和解选择；
- 面向实际机构的重拍、校正和动作顺序策略。

正式比赛时 PC 仿真桥接不可使用。`main.py` 在 MaixCam Pro 上脱机运行，装置不连接电脑、手机、互联网或热点，也不依赖补光、AprilTag 或纸面标记。

## MaixCam Pro 迁移入口

`main.py` 与 `app.yaml` 是 MaixCam 风格入口，`puzzle_controller/maix_device.py` 提供：

- `MaixCamera`：封装 `maix.camera.Camera.read()`；
- `MaixUartMotion`：把动作通过 UART1 发给 ESP32-S3；
- 引脚：A19=`UART1_TX`，A18=`UART1_RX`；
- 波特率：115200。

串口帧为 ASCII 加 XOR 校验：

```text
$PUZZLE,PICK,105.20,63.80*CS
$PUZZLE,PLACE,105.00,220.00,-37.50,DELTA*CS
$PUZZLE,FINISH*CS
```

ESP32-S3 只需实现抓取、放置和完成三个动作。机械坐标标定、限位、轨迹规划和执行 ACK 后续可以在保持该接口不变的情况下加入。

## 文件说明

- `puzzle_controller/vision.py`：识别数据类型和待实现入口；
- `puzzle_controller/solver.py`：解数据类型和待实现入口；
- `puzzle_controller/runner.py`：公共调用流程、动作发送和报告；
- `puzzle_controller/geometry.py`：坐标类型和刚体变换基础接口；
- `puzzle_controller/maix_device.py`：MaixCam/ESP32-S3 适配；
- `run_sim.py`：桌面仿真入口；
- `main.py`：MaixCam 入口。
