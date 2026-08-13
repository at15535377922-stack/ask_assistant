# 搜题助手 (Ask Assistant)

一款基于**火山方舟视觉大模型**的桌面搜题工具。用摄像头对着题目拍一张照，AI 自动识别并给出答案与解析。

![界面截图](screenshot.png)

## 功能特性

- **实时摄像头取景** — 支持内置 / USB 外接摄像头，自动探测设备，界面内一键切换
- **多图连拍** — 一道题拍不下？空格连拍多张，回车一次性发送，模型自动拼接理解
- **流式输出** — 答案边生成边显示，不用干等
- **深度思考模型支持** — 自动识别并展示 reasoning 思考过程
- **图像预处理** — CLAHE 对比度增强 + USM 锐化，暗光 / 铅笔字也能认
- **多模型热切换** — Shift 键循环切换已配置的模型列表，无需重启
- **历史记录导航** — 左右方向键回看本次会话的所有问答
- **全屏无边框 UI** — 纯键盘操作，最大化屏幕利用率
- **灵活布局** — Tab 交换答案 / 解析位置，Ctrl 全屏取景，+/- 调字号

## 技术栈

| 组件 | 技术 |
|------|------|
| GUI 框架 | PySide6 (Qt 6) |
| 摄像头采集 | OpenCV (cv2) |
| AI 模型调用 | OpenAI SDK（兼容火山方舟端点） |
| 代码高亮 | Pygments |
| 配置格式 | TOML |

## 快速开始

### 环境要求

- **Python** ≥ 3.11（代码使用了 `tomllib` 和新式类型语法）
- **操作系统** — Windows（已测试）/ macOS / Linux
- **摄像头** — 内置或 USB 外接均可
- **火山方舟账号** — 见下方获取 API Key 的步骤

### 获取火山方舟 API Key

1. 访问 [火山方舟控制台](https://console.volcengine.com/ark) 注册/登录
2. 进入「模型广场」，搜索视觉模型（如 `doubao-seed`），点击「开通」
3. 进入「API Key 管理」页面，创建一个新的 API Key 并复制保存

> API Key 等同于调用凭证，请妥善保管，不要提交到 Git 或分享给他人。

### 1. 克隆项目

```bash
git clone https://github.com/at15535377922-stack/ask_assistant.git
cd ask_assistant
```

### 2. 创建虚拟环境并安装依赖

```bash
# Windows
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# macOS / Linux
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 3. 配置 API Key

> 首次运行 `python main.py` 时会自动从模板生成 `config.toml`，也可以提前手动复制：

```bash
# Windows (PowerShell)
Copy-Item config.example.toml config.toml

# macOS / Linux
cp config.example.toml config.toml
```

用任意文本编辑器打开 `config.toml`，填入你的 API Key：

```toml
[model]
api_key = "粘贴你从方舟控制台复制的 API Key"
name = "doubao-seed-2-1-pro-260628"
```

> **关于模型 ID**：`name` 必须是带版本号的完整 ID（如 `doubao-seed-2-1-pro-260628`），
> 不能只写系列名（如 `doubao`），否则会报 404。
> 可在方舟控制台「模型广场 → 视觉理解」中查看完整 ID，
> 也可以使用已部署的接入点 ID（`ep-xxx`）。

> 也可以通过环境变量设置，不必写在文件里：
> ```bash
> set ARK_API_KEY=你的APIKey        # Windows CMD
> $env:ARK_API_KEY="你的APIKey"      # Windows PowerShell
> export ARK_API_KEY=你的APIKey      # macOS / Linux
> ```

### 4. 启动程序

```bash
# 方式一：命令行启动（可看到调试输出）
python main.py

# 方式二：Windows 双击启动（无弹窗）
run.bat
```

## 配置说明

所有配置项均在 `config.toml` 中，首次运行会自动从 `config.example.toml` 生成。

### 模型配置 `[model]`

| 字段 | 默认值 | 说明 |
|------|--------|------|
| `api_key` | `""` | 火山方舟 API Key，留空则读取环境变量 `ARK_API_KEY` |
| `base_url` | `https://ark.cn-beijing.volces.com/api/v3` | OpenAI 兼容端点地址 |
| `name` | `doubao-seed-2-1-pro-260628` | 视觉模型 ID（需带版本号）或接入点 ID（`ep-xxx`） |
| `temperature` | `0.2` | 采样温度，搜题建议偏低 |
| `max_tokens` | `4096` | 单次回答最大 token 数 |
| `timeout` | `120` | 请求超时（秒） |
| `model_names` | `""` | Shift 切换的模型列表，逗号分隔。示例：`"快速=ep-xxx, 深度=ep-yyy"` |

### 摄像头配置 `[camera]`

| 字段 | 默认值 | 说明 |
|------|--------|------|
| `index` | `0` | 摄像头设备索引。0 = 内置，USB 外接一般 1 或 2 |
| `width` | `1920` | 采集分辨率宽 |
| `height` | `1080` | 采集分辨率高 |
| `fps` | `30` | 采集帧率 |

### 图像处理 `[capture]`

| 字段 | 默认值 | 说明 |
|------|--------|------|
| `max_edge` | `1600` | 发送前长边缩放像素值 |
| `jpeg_quality` | `88` | JPEG 压缩质量（1-100） |
| `save_captures` | `true` | 是否将拍摄原图存到 `captures/` |
| `enhance_contrast` | `true` | CLAHE 对比度增强 |
| `enhance_sharpen` | `true` | USM 锐化 |
| `max_images` | `6` | 一次最多连拍张数（上限 12） |

### 界面配置 `[ui]`

| 字段 | 默认值 | 说明 |
|------|--------|------|
| `font_size` | `20` | 答案区默认字号（pt），运行时 +/- 可调 |
| `freeze_on_capture` | `true` | 拍照后短暂定格显示所拍帧 |
| `show_guide` | `true` | 摄像头取景引导线 |

## 快捷键

| 按键 | 功能 |
|------|------|
| `空格` | 拍照（加入待发送队列） |
| `Enter` | 发送所有待发送照片 |
| `退格` | 删除最后一张待发送照片 |
| `Shift + 退格` | 清空所有待发送照片 |
| `Ctrl`（单击） | 全屏取景模式（再按返回） |
| `Tab` | 交换答案 / 解析面板位置 |
| `Alt`（单击） | 切换焦点区域（答案 ↔ 解析） |
| `+` / `-` | 调整右侧面板字号 |
| `←` / `→` | 浏览历史记录 |
| `↑` / `↓` | 当前区域翻页 |
| `Shift`（单击） | 循环切换模型 |
| `Ctrl + C` | 复制答案到剪贴板 |
| `Esc` | 退出程序 |

> 「单击」指按下后没有按其他键就直接松开。

## 项目结构

```
ask_assistant/
├── main.py                      # 启动入口
├── run.bat                      # Windows 一键启动脚本
├── config.example.toml          # 配置模板
├── requirements.txt             # Python 依赖
├── src/ask_assistant/
│   ├── __main__.py              # 程序入口，初始化 Qt 应用
│   ├── config.py                # 配置加载与校验
│   ├── solver.py                # 调用方舟视觉模型解题（流式）
│   ├── camera.py                # 摄像头采集与设备管理
│   ├── image_proc.py            # 图像预处理（CLAHE + USM）
│   ├── prompts.py               # 发给模型的提示词
│   ├── render.py                # Markdown → HTML 渲染
│   ├── history.py               # 搜题历史记录
│   ├── mathtext.py              # 数学公式渲染
│   ├── palette.py               # 调色板常量
│   └── ui/
│       ├── main_window.py       # 主窗口与键盘交互
│       ├── answer_panel.py      # 答案展示面板
│       ├── preview.py           # 摄像头取景预览
│       ├── card.py              # 卡片容器组件
│       ├── strip.py             # 缩略图条
│       ├── textview.py          # 文本阅读视图
│       ├── backdrop.py          # 背景氛围效果
│       ├── icons.py             # 线性图标
│       └── theme.py             # QSS 主题样式
└── captures/                    # 拍摄存档（自动创建）
```

## 使用流程

1. **启动程序** → 自动打开摄像头，全屏显示
2. **对准题目** → 左侧取景框实时预览，有取景引导线辅助对焦
3. **按空格拍照** → 照片进入待发送队列，底部缩略图条显示
4. **需要多张？** → 继续空格连拍（一道题的不同部分、图表等）
5. **按 Enter 发送** → 模型开始流式输出答案
6. **查看答案** → 右侧显示答案，左下显示解析过程
7. **按 ← → 回看** → 浏览本次会话的历史记录

## 常见问题

### 安装依赖时报错

- 确认 Python 版本 ≥ 3.11：`python --version`
- 确认虚拟环境已激活：终端提示符前应有 `(.venv)`
- Windows 如提示 `python` 不是可识别命令，去 [python.org](https://www.python.org/downloads/) 下载安装，**勾选 Add to PATH**
- PySide6 安装较慢（约 200MB），耐心等待即可

### 摄像头打不开

- 检查设备是否被其他程序占用（相机、会议软件、浏览器）
- Windows 用户确认「设置 → 隐私和安全性 → 相机」中已允许桌面应用访问
- 在 `config.toml` 中调整 `[camera].index`（内置通常是 0，USB 外接一般是 1 或 2），或启动后在界面左上角下拉框切换

### 启动后弹窗提示「缺少 API Key」

- 按步骤 3 在 `config.toml` 中填写 `api_key`，或设置环境变量 `ARK_API_KEY`
- 填好后需要**重启程序**才能生效

### 模型返回 404

- 方舟要求填写**带版本号的完整模型 ID**（如 `doubao-seed-2-1-pro-260628`），光写系列名会 404
- 去方舟控制台「模型广场 → 视觉理解」复制完整 ID，更新 `config.toml` 的 `[model].name`
- 如果使用接入点 ID（`ep-xxx`），确认该接入点已启动（状态为 Running）

### 模型返回 401

- API Key 无效或已过期，去方舟控制台重新生成一个
- 确认复制时没有多余的空格或换行

### 识别准确率不高

- 提高采集分辨率：`[camera]` 中设置 `width = 1920`、`height = 1080`
- 确保开启图像增强：`enhance_contrast = true`、`enhance_sharpen = true`
- 拍摄时尽量让题目文字占满取景框，避免过远或倾斜

## 许可证

MIT License
