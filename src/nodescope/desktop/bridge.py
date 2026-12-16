"""Small allowlist for the embedded UI. Never expose a profile or raw configuration."""

from datetime import datetime
from pathlib import Path

from ..components.registry import install, names
from ..core.controller import ScanController
from ..core.models import Problem
from ..platforms import host
from ..reporting import report


class Bridge:
    def __init__(self, controller: ScanController):
        self._controller = controller

    def refresh(self):
        return self._controller.refresh()

    def state(self, version=-1):
        return self._controller.state(version)

    def start(self, scope, ids, raw):
        return self._controller.start(scope, ids, raw)

    def stop(self):
        self._controller.stop()

    def install_selected(self, selected):
        if (
            not isinstance(selected, list)
            or not selected
            or any(item not in names() for item in selected)
        ):
            return "请选择有效的检测组件。"
        try:
            for item in dict.fromkeys(selected):
                install(item)
        except Problem as exc:
            return str(exc)
        return "已校验所选组件，可以开始检测。"

    def reports(self):
        try:
            self._controller.report_folder.mkdir(parents=True, exist_ok=True)
            host.open_folder(self._controller.report_folder)
            return ""
        except OSError:
            return "无法打开报告目录。"

    def export(self, fmt):
        import webview

        if fmt not in ("csv", "html", "json", "txt"):
            return "无效格式"
        data = self._controller.snapshot()
        if not data["rows"] and not data["local"]:
            return "尚无本次检测数据。"
        dest = webview.windows[0].create_file_dialog(
            webview.FileDialog.SAVE,
            save_filename="平台地区-" + datetime.now().strftime("%Y%m%d-%H%M%S") + "." + fmt,
            file_types=(fmt.upper() + " (*." + fmt + ")",),
        )
        if not dest:
            return ""
        path = Path(dest[0] if isinstance(dest, (tuple, list)) else dest)
        if not path.suffix:
            path = path.with_suffix("." + fmt)
        if path.suffix.lower() != "." + fmt:
            return "文件扩展名错误"
        try:
            path.write_bytes(report(data, fmt))
            return "导出完成"
        except OSError:
            return "保存失败，请检查目录权限。"
