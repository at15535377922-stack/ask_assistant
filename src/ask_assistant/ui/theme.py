"""Qt 样式表：Win11 深色亚克力商务风。

要点：
  * 所有面板都是**半透明白**叠在画布渐变上（见 backdrop.py），不是实色方块。
    层级靠不透明度递进，不靠颜色跳变，这样才有玻璃的通透感。
  * 分界靠一圈极淡的白描边，不靠阴影，也不靠明显的色差。
  * 圆角按 Win11 的比例：卡片 8、控件 5、小标签 4。
  * 控件干净规整，没有渐变按钮、没有发光、没有多余装饰。

颜色一律从 palette 取，别在这里写死。
"""

from .. import palette as p


def stylesheet(ui_pt: int = 11) -> str:
    """ui_pt 是界面外壳（顶栏 / 底栏 / 按钮）的字号。

    刻意和答案区字号解耦：答案字号是内容的可读性设置，用户会频繁调整；
    外壳字号是布局的一部分，跟着变会让顶栏忽大忽小、按钮不断重排。
    """
    ui = ui_pt
    tiny = max(8, ui_pt - 2)

    return f"""
    /* 不给 QWidget 设 background：一旦全局铺底色，卡片里的每个 QLabel 都会
       自己糊一块方块，把下面的渐变画布和卡片的半透明全盖掉。
       底色只由 Backdrop 画，其余控件默认透明。 */
    QWidget {{
        color: {p.TEXT};
        font-family: {p.FONT_UI};
        font-size: {ui}pt;
    }}
    QToolTip {{
        background: {p.SURFACE_ALT};
        color: {p.TEXT};
        border: 1px solid {p.STROKE_STRONG};
        border-radius: {p.RADIUS_CTRL}px;
        padding: 6px 10px;
    }}

    /* ===== 顶栏 / 底栏：最薄的一层玻璃 ===== */
    #topBar {{
        background: {p.GLASS_BAR};
        border-bottom: 1px solid {p.STROKE};
    }}
    #bottomBar {{
        background: {p.GLASS_BAR};
        border-top: 1px solid {p.STROKE};
    }}
    #vSep {{ background: {p.STROKE}; border: none; }}

    #brand {{
        color: {p.TEXT};
        font-size: {ui}pt;
        font-weight: 600;
        letter-spacing: 3px;
    }}
    #topInfo {{ color: {p.TEXT_MUTED}; }}
    #topInfoStrong {{ color: {p.TEXT}; font-weight: 600; }}

    /* 顶栏右侧只留一个「有颜色的点」当状态指示，其余降到灰阶，
       避免蓝/白/灰/绿/红五种颜色一起抢眼球。 */
    #modelChip {{
        color: {p.ACCENT_SOFT};
        background: {p.GLASS_CTRL};
        border: 1px solid {p.STROKE};
        border-radius: {p.RADIUS_CHIP}px;
        padding: 3px 10px;
    }}
    #statusChip {{
        color: {p.TEXT_MUTED};
        background: transparent;
        border: none;
        padding: 3px 2px;
    }}
    #statusChip[state="busy"]  {{ color: {p.TEXT}; }}
    #statusChip[state="error"] {{ color: {p.DANGER}; }}

    /* ===== 控件 ===== */
    QComboBox, QPushButton {{
        background: {p.GLASS_CTRL};
        color: {p.TEXT};
        border: 1px solid {p.STROKE};
        border-top-color: {p.STROKE_TOP};
        border-radius: {p.RADIUS_CTRL}px;
        padding: 5px 12px;
        min-height: 18px;
    }}
    QComboBox:hover, QPushButton:hover {{
        background: {p.GLASS_CTRL_HOVER};
        border-color: {p.STROKE_STRONG};
    }}
    QPushButton:pressed {{ background: {p.GLASS_CTRL_DOWN}; }}
    QPushButton:disabled, QComboBox:disabled {{
        color: {p.TEXT_FAINT};
        background: {p.GLASS_BAR};
        border-color: {p.STROKE};
    }}
    QComboBox::drop-down {{ border: none; width: 18px; }}
    QComboBox QAbstractItemView {{
        background: {p.SURFACE_ALT};
        color: {p.TEXT};
        border: 1px solid {p.STROKE_STRONG};
        border-radius: {p.RADIUS_CTRL}px;
        padding: 4px;
        outline: none;
        selection-background-color: {p.ACCENT};
        selection-color: #06121c;
    }}

    /* 主按钮：整个界面只有「发送」用实心强调色 */
    #primaryBtn {{
        background: {p.ACCENT};
        color: #06121c;
        border: 1px solid {p.ACCENT};
        font-weight: 600;
        padding: 5px 16px;
    }}
    #primaryBtn:hover  {{ background: {p.ACCENT_SOFT}; border-color: {p.ACCENT_SOFT}; }}
    #primaryBtn:pressed {{ background: #3aa8e0; border-color: #3aa8e0; }}
    #primaryBtn:disabled {{
        background: {p.GLASS_BAR};
        border-color: {p.STROKE};
        color: {p.TEXT_FAINT};
    }}

    /* 描边强调按钮：比主按钮轻一级，用在「拍照」这种高频但非终结的动作上 */
    #accentBtn {{
        background: transparent;
        color: {p.ACCENT_SOFT};
        border: 1px solid {p.ACCENT};
        font-weight: 600;
        padding: 5px 16px;
    }}
    #accentBtn:hover {{ background: {p.ACCENT_DIM}; color: {p.TEXT}; }}
    #accentBtn:disabled {{
        background: transparent;
        border-color: {p.STROKE};
        color: {p.TEXT_FAINT};
    }}

    /* 危险操作：平时和普通按钮无异，悬停才亮出红色 */
    #dangerBtn {{
        background: transparent;
        color: {p.TEXT_MUTED};
        border: 1px solid {p.STROKE};
    }}
    #dangerBtn:hover {{
        background: {p.DANGER}; color: #2a0a0d; border-color: {p.DANGER};
    }}

    /* 卡片内的次要按钮 */
    #ghostBtn {{
        background: transparent;
        color: {p.TEXT_MUTED};
        border: 1px solid {p.STROKE};
        padding: 4px 12px;
    }}
    #ghostBtn:hover {{
        background: {p.GLASS_CTRL}; color: {p.TEXT}; border-color: {p.STROKE_STRONG};
    }}
    #ghostBtn:disabled {{
        color: {p.TEXT_FAINT}; border-color: {p.STROKE}; background: transparent;
    }}

    /* 底栏按钮：默认几乎隐形，只在悬停时浮现 */
    #barBtn {{
        background: transparent;
        color: {p.TEXT_MUTED};
        border: 1px solid transparent;
        border-radius: {p.RADIUS_CHIP}px;
        padding: 4px 12px;
        font-size: {tiny}pt;
    }}
    #barBtn:hover {{
        background: {p.GLASS_CTRL}; color: {p.TEXT}; border-color: {p.STROKE};
    }}

    /* ===== 卡片：主体的玻璃层 ===== */
    #card {{
        background: {p.GLASS_CARD};
        border: 1px solid {p.STROKE};
        border-top-color: {p.STROKE_TOP};   /* 顶边高光，玻璃的受光边 */
        border-radius: {p.RADIUS_CARD}px;
    }}
    #card[focused="true"] {{
        border: 1px solid {p.ACCENT};
        border-top-color: {p.ACCENT};
    }}
    #cardTitle {{
        color: {p.TEXT_MUTED};
        font-size: {tiny}pt;
        font-weight: 600;
        letter-spacing: 2px;
        background: transparent;
    }}
    #card[focused="true"] #cardTitle {{ color: {p.ACCENT_SOFT}; }}
    #cardMeta {{
        color: {p.TEXT_FAINT};
        font-size: {tiny}pt;
        background: transparent;
    }}
    #cardNav {{
        color: {p.TEXT_MUTED};
        font-size: {tiny}pt;
        background: {p.GLASS_CTRL};
        border: 1px solid {p.STROKE};
        border-radius: {p.RADIUS_CHIP}px;
        padding: 1px 8px;
    }}

    /* 卡片里的文本区：背景交给卡片，自己完全透明 */
    QTextBrowser {{
        background: transparent;
        border: none;
        selection-background-color: {p.ACCENT};
        selection-color: #06121c;
    }}

    /* ===== 滚动条：全隐藏，位置由 ReaderView 自己画的细条指示 ===== */
    QScrollBar:vertical, QScrollBar:horizontal {{
        background: transparent; width: 0px; height: 0px; margin: 0;
    }}
    QScrollBar::handle {{ background: transparent; min-height: 0; min-width: 0; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}

    #toast {{
        color: {p.ACCENT_SOFT};
        background: transparent;
        font-size: {tiny}pt;
    }}
    """
