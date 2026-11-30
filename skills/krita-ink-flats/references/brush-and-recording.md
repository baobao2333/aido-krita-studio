# 压感笔与窗口录像

## 选笔和用笔

| 在画面上要解决的问题 | 本机 Krita 5 里验证过的笔刷用法 |
| --- | --- |
| 找坐姿、关节和负形 | 用 `c) Pencil-2` 轻搭，缩到最终阅读大小看一次。 |
| 铺头发、服装、厚投影的剪影 | 用 `t) Shapes Fill` 沿轮廓手绘一笔闭合。裙摆负形、贴着脖子的发梢等遮挡处分开落笔。 |
| 衣摆转折、眼睑、发束收锋 | 用 `b) Basic-5 Size`。落笔较轻，在弧线转向时按下，过转折逐步卸压。想让两条线自然相接，可以一笔压住，另一笔从它后面轻轻探出。 |
| 擦掉肤色面上几像素的饰纹 | 就近取肤色，用 `b) Basic-1` 的实心圆头顺着皮肤短扫。放大查装饰墨线的边缘有没有残留。 |
| 皮肤或虹膜的浅色过渡 | 只在需要柔边的小区域用 `b) Airbrush Soft`。需要约束边缘时临时锁定该层透明度，完成后恢复。 |

可以用实体笔直接画，也可以用随附的 [krita_stylus.py](../scripts/krita_stylus.py) 把自己设计的笔势送进当前画布。它在 Krita 5 的 Qt 5 环境内向自由画笔发送按下、连续移动、抬起事件。笔尖会出现在画布录像中。接口接收**文档像素**，第一个点为起点，此后每三个点为两枚控制点和一个终点。控制点由画者观察结构后设定。压力沿笔迹弧长插值，和鼠标更新频率无关。[Krita 自由画笔](https://docs.krita.org/en/reference_manual/tools/freehand_brush.html)

下面的示例适用于已经选好可见绘画图层、前景色，并已将示例位置移入视口的测试画板。将当前 Skill 的 `scripts` 目录加入 Krita 的 Python 搜索路径。在画布可接收事件时调用。用 Scripter 启动时，先收起脚本窗口，再通过 Qt 定时器开始执行。执行中可用 Escape 提笔终止。

```python
from krita import Krita
from krita_stylus import stroke

app = Krita.instance()
view = app.activeWindow().activeView()
document = view.document()
layer = document.activeNode()
view.setCurrentBrushPreset(app.resources("preset")["b) Basic-5 Size"])
view.setBrushSize(8.0)
stroke(document, layer, [(105, 180), (126, 153), (155, 160), (179, 133)],
       pressure=(0.12, 0.65, 0.92, 0.56, 0.05))
```

## 只录 Krita 窗口

在 Windows 上用 OBS 的窗口捕获选定 Krita，或用支持 Windows Graphics Capture 的 FFmpeg。若 Krita 已开，在进入本次文件前启动录制。若要求录到程序启动，先在 OBS 建立按可执行文件匹配的来源并开录，再启动 Krita。核实画布已经出现在捕获中再落第一笔。

下面的 PowerShell 示例在只打开一个可见 Krita 主窗口时使用。若有多个窗口，按标题和画稿名选出目标。文件写在当前目录。录制过程中保持窗口展开，结束时在 FFmpeg 中按 `q` 封装文件。

```powershell
$studio = @(Get-Process -Name krita | Where-Object MainWindowHandle -ne 0)
if ($studio.Count -ne 1) { throw "Select one visible Krita main window." }
$kritaHandle = $studio[0].MainWindowHandle.ToInt64()
$captureSource = "gfxcapture=hwnd=${kritaHandle}:capture_cursor=0:display_border=0:resize_mode=scale_aspect:max_framerate=24"
$videoFilter = "hwdownload,format=bgra,scale=1920:1080:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,format=yuv420p"
ffmpeg -n -f lavfi -i $captureSource -vf $videoFilter -r 24 -an -c:v libx264 -crf 18 -preset veryfast "Krita-window.mkv"
```

检查开头画板、绘制中的压感笔尖以及结尾画面。窗口曾被遮挡时查看对应时段，剪掉实际受影响的片段。保留本机原速母带，发布用剪辑另存。
