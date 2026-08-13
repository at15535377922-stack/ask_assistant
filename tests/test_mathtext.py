"""LaTeX -> Unicode 兜底转换的用例。运行：python tests/test_mathtext.py"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.stdout.reconfigure(encoding="utf-8")

from ask_assistant.mathtext import demote_latex  # noqa: E402

CASES = [
    # (输入, 期望输出)
    (r"解得 $x = \frac{1}{2}$", "解得 x = ½"),
    (r"$x^2 + y^2 = r^2$", "x² + y² = r²"),
    (r"$\sqrt{2} \approx 1.414$", "√2 ≈ 1.414"),
    (r"$\sqrt{a+b}$", "√(a+b)"),
    (r"$\alpha \le \beta$", "α ≤ β"),
    (r"$H_2O$ 和 $CO_2$", "H₂O 和 CO₂"),
    (r"$\frac{a+b}{2}$", "(a+b)/2"),
    (r"$\frac{3}{4}$", "¾"),
    (r"$v_0 = 5\,\text{m/s}$", "v₀ = 5 m/s"),
    (r"$$\sum_{i=1}^{n} i$$", "∑ᵢ₌₁ⁿ i"),
    (r"$e^{-x}$", "e⁻ˣ"),
    (r"\(2 \times 3 = 6\)", "2 × 3 = 6"),
    (r"$\frac{1}{\frac{1}{2}}$", "1/½"),
    ("普通文本不受影响 A B C", "普通文本不受影响 A B C"),
    ("## 答案\n\n1. B\n2. C", "## 答案\n\n1. B\n2. C"),
    # 流式输出中途被截断，裸记号也应被清理而不是原样漏出
    (r"结果是 \times 3", "结果是 × 3"),
    ("", ""),
]


def main() -> int:
    failures = 0
    for source, expected in CASES:
        actual = demote_latex(source)
        ok = actual == expected
        if not ok:
            failures += 1
        print(f"{'PASS' if ok else 'FAIL'}  {source!r}")
        if not ok:
            print(f"      期望 {expected!r}")
            print(f"      实际 {actual!r}")

    print(f"\n{len(CASES) - failures}/{len(CASES)} 通过")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
