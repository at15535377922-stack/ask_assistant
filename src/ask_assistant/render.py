"""Markdown → HTML 渲染：代码语法高亮 + 答案/解析分离 + 关键词加粗。"""

from __future__ import annotations

import re

from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name, TextLexer

from . import palette as p

# ---------- 答案 / 解析分离 ----------

_SPLIT_RE = re.compile(
    r"^##\s*(?:解析|分析|考点|解题过程|思路)\b.*$",
    re.MULTILINE,
)


def split_answer_analysis(text: str) -> tuple[str, str]:
    """在第一个 ## 解析/分析/考点 处拆分，返回 (答案, 解析)。"""
    m = _SPLIT_RE.search(text)
    if not m:
        return text, ""
    return text[: m.start()].rstrip(), text[m.start() :].strip()


# 卡片上已经写了「答案」「解析」，正文再来一个同名大标题就是重复。
_LEAD_HEADING_RE = re.compile(
    r"^\s*#{1,6}\s*(?:答案|解析|分析|考点|解题过程|思路)[^\n]*\n+"
)


def strip_leading_heading(text: str) -> str:
    """去掉正文开头那个和卡片标题重复的小标题，只去第一个。"""
    return _LEAD_HEADING_RE.sub("", text, count=1)


# ---------- 关键词加粗 ----------

_BOLD_TERMS = re.compile(
    r"(?<!\*|<)"  # 避免重复加粗或在标签内
    r"("
    r"动态规划|贪心算法|分治|回溯|递归|二分查找|二分搜索|深度优先|广度优先"
    r"|快速排序|归并排序|冒泡排序|堆排序|拓扑排序"
    r"|双指针|滑动窗口|前缀和|差分数组|并查集|单调栈|单调队列"
    r"|链表|栈|队列|二叉树|平衡树|红黑树|哈希表|堆|优先队列"
    r"|图|树|字典树|线段树|树状数组"
    r"|BFS|DFS|DP|KMP|Rabin-Karp|Floyd|Dijkstra|Bellman|Kruskal|Prim"
    r"|勾股定理|二次方程|韦达定理|判别式|求根公式"
    r"|导数|积分|极限|微分|泰勒展开|洛必达|链式法则"
    r"|向量|矩阵|行列式|特征值|特征向量"
    r"|等差数列|等比数列|排列组合|概率|期望|方差"
    r"|正弦|余弦|正切|三角函数|对数|指数"
    r"|氧化还原|酸碱|电解|化学平衡|摩尔"
    r"|牛顿定律|动量守恒|能量守恒|动能定理|万有引力"
    r"|欧姆定律|基尔霍夫|电磁感应|法拉第"
    r"|时间复杂度|空间复杂度|O\(n\)|O\(log n\)|O\(n²\)|O\(n log n\)"
    r")"
    r"(?!\*|>)"
)


def bold_keywords(text: str) -> str:
    """给解析文本中的重点术语加粗。"""
    return _BOLD_TERMS.sub(r"<b>\1</b>", text)


# ---------- 代码语法高亮 ----------

# one-dark 是蓝调的，和界面的强调色同一个色系；monokai 偏棕会打架。
_CODE_STYLE = "one-dark"

_PRE_INNER_RE = re.compile(r"<pre[^>]*>(.*)</pre>", re.S)

_LANG_ALIASES = {
    "py": "python",
    "js": "javascript",
    "ts": "typescript",
    "cpp": "c++",
    "c++": "c++",
    "c#": "csharp",
    "sh": "bash",
    "yml": "yaml",
}


def _highlight_code(code: str, lang: str) -> str:
    """用 Pygments 给代码块加语法高亮，返回带 class 的 HTML。"""
    lang = (lang or "").strip().lower()
    lang = _LANG_ALIASES.get(lang, lang)
    try:
        lexer = get_lexer_by_name(lang, stripall=True) if lang else TextLexer()
    except Exception:
        lexer = TextLexer()
    formatter = HtmlFormatter(
        style=_CODE_STYLE,
        cssclass="codehilite",
        noclasses=True,  # 内联样式，不依赖外部 CSS
        wrapcode=True,
    )
    html = highlight(code, lexer, formatter)
    inner = m.group(1) if (m := _PRE_INNER_RE.search(html)) else html
    return _code_table(inner.strip("\n"))


def _code_table(inner: str) -> str:
    """把高亮好的代码装进单元格表格里。

    不能直接用 <div> 加背景：Qt 的富文本引擎按「行盒」刷底色，line-height 撑出
    来的行间距不上色，整块代码会变成一条条横向斑马纹。表格单元格的 bgcolor 是
    实心矩形，怎么排都不会露底，cellpadding 顺便给出内边距。
    """
    return (
        f'<table width="100%" cellpadding="12" cellspacing="0" border="0">'
        f'<tr><td bgcolor="{p.CODE_BG}">'
        f'<pre style="margin:0; font-family:{p.FONT_MONO};'
        f' white-space:pre-wrap; word-wrap:break-word;">{inner}</pre>'
        f"</td></tr></table>"
    )


# ---------- 简易 Markdown → HTML ----------

_TABLE_SEP_RE = re.compile(r"^\|?\s*[-:]+[-| :\s]*$")


def _md_to_html(text: str) -> str:
    """把不含代码块的 Markdown 文本转为 HTML 片段。"""
    lines = text.split("\n")
    html: list[str] = []
    list_tag: str | None = None  # 当前打开的列表标签："ul" / "ol" / None
    in_table = False

    def close_list() -> None:
        """列表必须用打开时的那个标签闭合。

        原来 <ol> 一律拿 </ul> 收尾，标签对不上，Qt 的解析器就认为列表还没结束，
        后面的标题和段落全都跟着缩进——「考点」比「解析」往右挪一截就是这么来的。
        """
        nonlocal list_tag
        if list_tag:
            html.append(f"</{list_tag}>")
            list_tag = None

    def close_table() -> None:
        nonlocal in_table
        if in_table:
            html.append("</tbody></table>")
            in_table = False

    def open_list(tag: str) -> None:
        """切换列表类型时先收掉上一个，不然会嵌套错。"""
        nonlocal list_tag
        if list_tag != tag:
            close_list()
            html.append(f"<{tag}>")
            list_tag = tag

    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # 空行：结束列表/表格
        if not stripped:
            close_list()
            close_table()
            i += 1
            continue

        # 标题
        hm = re.match(r"^(#{1,6})\s+(.*)", stripped)
        if hm:
            close_list()
            close_table()
            level = len(hm.group(1))
            html.append(f"<h{level}>{_inline(hm.group(2))}</h{level}>")
            i += 1
            continue

        # 表格
        if "|" in stripped:
            # 检测是否是表格分隔行
            if _TABLE_SEP_RE.match(stripped):
                i += 1
                continue
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if not in_table:
                # 检查下一行是否是分隔行
                if i + 1 < len(lines) and _TABLE_SEP_RE.match(lines[i + 1].strip()):
                    tag = "thead"
                    in_table = True
                    html.append("<table>")
                    html.append(f"<{tag}><tr>")
                    for c in cells:
                        html.append(f"<th>{_inline(c)}</th>")
                    html.append(f"</tr></{tag}>")
                    html.append("<tbody>")
                    i += 2  # 跳过分隔行
                    continue
            if in_table:
                html.append("<tr>")
                for c in cells:
                    html.append(f"<td>{_inline(c)}</td>")
                html.append("</tr>")
                i += 1
                continue

        # 无序列表
        lm = re.match(r"^[-*+]\s+(.*)", stripped)
        if lm:
            open_list("ul")
            html.append(f"<li>{_inline(lm.group(1))}</li>")
            i += 1
            continue

        # 有序列表
        om = re.match(r"^\d+\.\s+(.*)", stripped)
        if om:
            open_list("ol")
            html.append(f"<li>{_inline(om.group(1))}</li>")
            i += 1
            continue

        # 普通段落
        close_list()
        html.append(f"<p>{_inline(stripped)}</p>")
        i += 1

    close_list()
    close_table()

    return "\n".join(html)


def _inline(text: str) -> str:
    """处理行内 Markdown 语法。"""
    # 行内代码（先处理，避免被 bold/italic 干扰）
    text = re.sub(r"`([^`]+)`", r"<code class='ic'>\1</code>", text)
    # 粗体
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    # 斜体
    text = re.sub(r"\*(.+?)\*", r"<i>\1</i>", text)
    # kbd
    text = re.sub(r"<kbd>(.+?)</kbd>", r'<span class="kbd">\1</span>', text)
    return text


# ---------- 主渲染函数 ----------

def size_wrap(body: str, font_size: int) -> str:
    """把正文套进一个带 font-size 的 div 里。

    Qt 的富文本引擎**不认** <style> 里 body 选择器的 font-size（实测无论填多少，
    渲染高度一模一样）。document().setDefaultFont() 倒是有效，但控件样式表里的
    QWidget{font-size} 会把它覆盖回去。只有元素上的内联 font-size 两者都躲得开，
    而且下层用 em 的规则（标题、代码）还能跟着一起缩放。
    """
    return f'<div style="font-size:{font_size}pt">{body}</div>'


# 背景一律透明：外面的卡片已经画好了圆角底色，这里再铺一层会盖掉圆角。
# 字号不在这里给，由 size_wrap() 用内联样式套在外面；这里的相对单位跟着它走。
_CSS = f"""
body {{
    margin: 0;
    /* 右边给滚动指示条让位，底部留白让最后一行不被渐隐盖住 */
    padding: 2px 14px 44px 2px;
    font-family: {p.FONT_UI};
    color: {p.TEXT};
    background: transparent;
    line-height: 1.8;
}}
h1 {{ font-size: 1.3em; color: {p.TEXT}; margin: 14px 0 8px; font-weight: 600; }}
h2 {{
    font-size: 1.08em; color: {p.ACCENT_SOFT}; margin: 20px 0 10px;
    font-weight: 600; letter-spacing: 0.5px;
}}
h3 {{ font-size: 1.02em; color: {p.ACCENT_SOFT}; margin: 14px 0 6px; font-weight: 600; }}
h4, h5, h6 {{ font-size: 1em; color: {p.TEXT_MUTED}; margin: 10px 0 4px; }}
p {{ margin: 8px 0; }}
ul, ol {{ margin: 8px 0; padding-left: 24px; }}
li {{ margin: 5px 0; }}
table {{ border-collapse: collapse; margin: 14px 0; width: 100%; }}
th, td {{
    border: 1px solid {p.LINE};
    padding: 7px 12px;
    text-align: left;
}}
th {{ background: {p.SURFACE_ALT}; color: {p.TEXT_MUTED}; font-weight: 600; }}
b {{ color: {p.EMPHASIS}; font-weight: 600; }}
i {{ color: {p.VIOLET}; font-style: normal; }}
a {{ color: {p.ACCENT}; }}
code.ic {{
    background: {p.CODE_BG}; color: {p.ACCENT_SOFT};
    padding: 1px 6px; border-radius: 4px;
    font-family: {p.FONT_MONO}; font-size: 0.9em;
}}
.kbd {{
    background: {p.SURFACE_ALT}; border: 1px solid {p.LINE_STRONG};
    border-radius: 5px; padding: 1px 7px;
    font-family: {p.FONT_MONO}; font-size: 0.88em; color: {p.TEXT};
}}
/* 代码块的底色和内边距由 _code_table() 用表格属性给出，这里只管字号。
   Qt 富文本对 div 的 padding / border-radius 支持很差，用表格更稳。 */
pre {{ font-family: {p.FONT_MONO}; font-size: 0.86em; }}
"""


def render_full(markdown: str, font_size: int = 16) -> str:
    """把完整 Markdown（含代码块）渲染成带语法高亮的 HTML。"""
    code_blocks: list[str] = []

    def _extract(m: re.Match) -> str:
        lang = m.group(1) or ""
        code = m.group(2)
        code_blocks.append(_highlight_code(code, lang))
        return f"\n%%CB{len(code_blocks) - 1}%%\n"

    text = re.sub(r"```(\w*)\n(.*?)```", _extract, markdown, flags=re.DOTALL)

    parts = re.split(r"(%%CB\d+%%)", text)
    html_parts: list[str] = []
    for part in parts:
        cm = re.match(r"%%CB(\d+)%%", part.strip())
        if cm:
            html_parts.append(code_blocks[int(cm.group(1))])
        elif part.strip():
            html_parts.append(_md_to_html(part))

    return f"<style>{_CSS}</style>\n" + size_wrap("\n".join(html_parts), font_size)


def render_answer(answer: str, font_size: int = 16) -> str:
    """渲染答案区 HTML。"""
    return render_full(strip_leading_heading(answer), font_size)


def render_analysis(analysis: str, font_size: int = 13) -> str:
    """渲染解析区 HTML（关键词加粗）。

    这里**不**去掉开头的「## 解析」：解析区通常有 解析 / 考点 / 代码示例 好几段，
    只砍掉第一个标题会让它降级成无名段落，跟后面几段不再并列。卡片标题另取名字
    来避开重复。
    """
    if not analysis:
        return ""
    return render_full(bold_keywords(analysis), font_size)
