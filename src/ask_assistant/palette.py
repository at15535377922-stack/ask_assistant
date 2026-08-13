"""全局配色与字体表：Win11 深色亚克力商务风。

关于「亚克力」的实现方式，先说结论：**不用 DWM 的系统背景**。
实测（Windows build 26200，全屏无边框窗口）：
    ACRYLIC  → 一片 (84,84,84) 灰白
    AUTO     → 平均亮度 206，更亮
    MICA     → (32,32,32) 中性灰，够暗但不是深蓝
道理很简单：亚克力模糊的是窗口**背后**的画面，而本应用全屏盖住整个桌面，
背后没有任何东西可模糊，只剩一层灰底，反而把深色主题冲垮了。

所以玻璃质感在应用内部自己做：画布铺一层上浅下深的渐变（顶部环境光）加细噪点，
卡片用半透明白叠在上面。这样分层是真的——卡片确实透出下面的渐变，而不是
拿一个实色去假装。

于是这里有两套色值，别混用：
    * 十六进制常量  —— QPainter 里画东西用（QColor 不认 rgba() 字符串）
    * GLASS_* / STROKE_*  —— 只给 Qt 样式表用，带 alpha，负责透出底层
"""

# ---------- 画布：上浅下深，模拟顶部环境光 ----------
CANVAS_TOP = "#111c33"      # 顶部稍亮
CANVAS_BOTTOM = "#060a12"   # 底部压暗
CANVAS = "#0b1220"          # 等效平均色，不画渐变的地方兜底

# ---------- 玻璃层（仅样式表）----------
# 都是叠在画布渐变之上的半透明白，浓度越高层级越靠前
GLASS_BAR = "rgba(255, 255, 255, 0.030)"        # 顶栏 / 底栏
GLASS_CARD = "rgba(255, 255, 255, 0.045)"       # 卡片
GLASS_CTRL = "rgba(255, 255, 255, 0.070)"       # 卡片内控件
GLASS_CTRL_HOVER = "rgba(255, 255, 255, 0.115)"
GLASS_CTRL_DOWN = "rgba(255, 255, 255, 0.030)"

# 描边：Win11 的卡片靠一圈极淡的白边跟背景分开，而不是靠阴影
STROKE = "rgba(255, 255, 255, 0.085)"
STROKE_STRONG = "rgba(255, 255, 255, 0.170)"
STROKE_TOP = "rgba(255, 255, 255, 0.130)"       # 顶边高光，玻璃的受光边

# ---------- 实色（QPainter 用）----------
SURFACE = "#161f30"         # 卡片的等效实色：画布 + 玻璃层叠出来的效果
SURFACE_ALT = "#1c2740"     # 卡片内控件的等效实色
LINE = "#28324a"            # 发丝线
LINE_STRONG = "#3c4a68"
CODE_BG = "#0e1626"         # 代码块底色，比卡片再深一点，自成一块

# ---------- 文字：Win11 深色模式讲究高对比 ----------
TEXT = "#f2f6fc"
TEXT_MUTED = "#a8b4c8"
TEXT_FAINT = "#71809a"

# ---------- 强调色：取 Win11 深色模式的系统蓝 ----------
ACCENT = "#4cc2ff"
ACCENT_SOFT = "#8ad8ff"
ACCENT_DIM = "rgba(76, 194, 255, 0.16)"

SUCCESS = "#5cd6a0"
WARNING = "#f5c451"
DANGER = "#ff7b83"
VIOLET = "#c3a6ff"

# 正文加粗强调。比状态色柔和：一屏出现十几处高饱和色会把版面搅花。
EMPHASIS = "#e8b878"

# ---------- 字体 ----------
# Segoe UI Variable 放最前：Win11 的系统字体，拉丁字母是这个味道；
# 中文自动回退到雅黑。字体名一律单引号——这两个串会进 HTML 的 style="..."，
# 里面出现双引号会把属性提前截断。
FONT_UI = ("'Segoe UI Variable Text', 'Segoe UI', 'Microsoft YaHei UI', "
           "'PingFang SC', sans-serif")
FONT_MONO = "'Cascadia Code', 'Consolas', 'JetBrains Mono', monospace"

# ---------- 几何：Win11 的圆角比例 ----------
RADIUS_CARD = 8    # 卡片 / 浮层
RADIUS_CTRL = 5    # 按钮 / 输入框
RADIUS_CHIP = 4    # 小标签
GUTTER = 12
