"""把模型偶尔漏出来的 LaTeX 记号退化成 Unicode，避免答案区出现 \\frac{1}{2} 这种噪声。

提示词里已经要求模型直接输出 Unicode，这里只是兜底，因此只处理最常见的几种写法，
不做完整的 LaTeX 解析。
"""

from __future__ import annotations

import re

# Unicode 只提供部分字母的上/下标形式（下标缺 b/c/d/f/g 等，上标缺 q），
# 表中没有的字符会原样保留。
_SUP = str.maketrans(
    "0123456789+-=()" "abcdefghijklmnoprstuvwxyz",
    "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾" "ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ",
)
_SUB = str.maketrans(
    "0123456789+-=()" "aehijklmnoprstuvx",
    "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎" "ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ",
)

_VULGAR = {
    ("1", "2"): "½", ("1", "3"): "⅓", ("2", "3"): "⅔", ("1", "4"): "¼",
    ("3", "4"): "¾", ("1", "5"): "⅕", ("1", "6"): "⅙", ("1", "8"): "⅛",
}

_SYMBOLS = {
    r"\times": "×", r"\div": "÷", r"\pm": "±", r"\mp": "∓",
    r"\cdot": "·", r"\le": "≤", r"\leq": "≤", r"\ge": "≥", r"\geq": "≥",
    r"\ne": "≠", r"\neq": "≠", r"\approx": "≈", r"\equiv": "≡",
    r"\infty": "∞", r"\rightarrow": "→", r"\to": "→", r"\leftarrow": "←",
    r"\Rightarrow": "⇒", r"\Leftrightarrow": "⇔", r"\therefore": "∴",
    r"\because": "∵", r"\angle": "∠", r"\degree": "°", r"\circ": "°",
    r"\sum": "∑", r"\prod": "∏", r"\int": "∫", r"\partial": "∂",
    r"\in": "∈", r"\notin": "∉", r"\subset": "⊂", r"\cup": "∪", r"\cap": "∩",
    r"\alpha": "α", r"\beta": "β", r"\gamma": "γ", r"\delta": "δ",
    r"\Delta": "Δ", r"\epsilon": "ε", r"\theta": "θ", r"\lambda": "λ",
    r"\mu": "μ", r"\pi": "π", r"\rho": "ρ", r"\sigma": "σ", r"\Sigma": "Σ",
    r"\tau": "τ", r"\phi": "φ", r"\omega": "ω", r"\Omega": "Ω",
    r"\quad": "  ", r"\qquad": "    ", r"\,": " ", r"\;": " ", r"\!": "",
    r"\left": "", r"\right": "", r"\displaystyle": "",
}

_MATH_SPAN = re.compile(r"\$\$(.+?)\$\$|\$(.+?)\$|\\\((.+?)\\\)|\\\[(.+?)\\\]", re.DOTALL)
_FRAC = re.compile(r"\\(?:d|t)?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}")
_SQRT = re.compile(r"\\sqrt\s*(?:\[([^\]]*)\])?\s*\{([^{}]*)\}")
_SUPER_BRACE = re.compile(r"\^\{([^{}]*)\}")
_SUB_BRACE = re.compile(r"_\{([^{}]*)\}")
_SUPER_CHAR = re.compile(r"\^(\w)")
_SUB_CHAR = re.compile(r"_(\w)")
_TEXT_WRAP = re.compile(r"\\(?:text|mathrm|mathbf|mathit|operatorname)\s*\{([^{}]*)\}")


def _translate(text: str, table: dict) -> str | None:
    """整段都能映射到上/下标字符才替换，否则退回原样避免出现半吊子结果。"""
    try:
        return text.translate(table)
    except Exception:  # pragma: no cover - translate 对合法 str 不会抛错
        return None


def _fraction(match: re.Match) -> str:
    num, den = match.group(1).strip(), match.group(2).strip()
    if (num, den) in _VULGAR:
        return _VULGAR[(num, den)]
    wrap = lambda s: f"({s})" if len(s) > 1 else s
    return f"{wrap(num)}/{wrap(den)}"


def _sqrt(match: re.Match) -> str:
    index, body = match.group(1), match.group(2).strip()
    root = {"3": "∛", "4": "∜"}.get((index or "").strip(), "√")
    return f"{root}({body})" if len(body) > 1 else f"{root}{body}"


def _script(match: re.Match, table: dict) -> str:
    body = match.group(1)
    mapped = _translate(body, table)
    if mapped and mapped != body and all(ch not in body for ch in "\\{}"):
        return mapped
    prefix = "^" if table is _SUP else "_"
    return f"{prefix}({body})" if len(body) > 1 else f"{prefix}{body}"


def _convert_math(expr: str) -> str:
    out = _TEXT_WRAP.sub(lambda m: m.group(1), expr)
    for _ in range(3):  # 嵌套分数需要多轮，由内向外收敛
        new = _FRAC.sub(_fraction, out)
        new = _SQRT.sub(_sqrt, new)
        if new == out:
            break
        out = new
    for token, replacement in _SYMBOLS.items():
        out = out.replace(token, replacement)
    out = _SUPER_BRACE.sub(lambda m: _script(m, _SUP), out)
    out = _SUB_BRACE.sub(lambda m: _script(m, _SUB), out)
    out = _SUPER_CHAR.sub(lambda m: _script(m, _SUP), out)
    out = _SUB_CHAR.sub(lambda m: _script(m, _SUB), out)
    out = out.replace("{", "").replace("}", "")
    return re.sub(r"[ \t]{2,}", " ", out).strip()


def demote_latex(text: str) -> str:
    """把 $...$、\\(...\\)、$$...$$ 等数学段落转成 Unicode 纯文本。"""
    if not text:
        return text

    def repl(match: re.Match) -> str:
        expr = next((g for g in match.groups() if g is not None), "")
        return _convert_math(expr)

    result = _MATH_SPAN.sub(repl, text)
    # 流式输出时公式可能被截断在半个 $ 上，这些裸记号也顺手清掉。
    if "\\" in result:
        result = _FRAC.sub(_fraction, result)
        result = _SQRT.sub(_sqrt, result)
        for token, replacement in _SYMBOLS.items():
            if token in result:
                result = result.replace(token, replacement)
    return result
