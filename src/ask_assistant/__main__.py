"""程序入口。"""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from .config import ConfigError, ensure_config_file, load_config
from .ui.main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("搜题助手")

    created = ensure_config_file()

    try:
        config = load_config()
    except ConfigError as exc:
        QMessageBox.critical(None, "配置错误", str(exc))
        return 1

    window = MainWindow(config)
    window.show()

    if created:
        QMessageBox.information(
            window, "已生成 config.toml",
            "已在项目根目录创建 config.toml。\n\n"
            "请填入 [model].api_key（或设置环境变量 ARK_API_KEY）后重启程序。",
        )
    elif not config.model.api_key:
        QMessageBox.warning(
            window, "缺少 API Key",
            "尚未配置 API Key，拍照后会请求失败。\n\n"
            "请在 config.toml 的 [model].api_key 中填写，或设置环境变量 ARK_API_KEY。",
        )

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
