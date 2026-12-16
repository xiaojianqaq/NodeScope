"""The only entry point that imports a GUI runtime."""

from ..core.models import Problem
from ..platforms import host
from ..reporting import page
from .bridge import Bridge


def run(controller):
    try:
        import webview
    except ImportError:
        raise Problem(
            "未安装桌面依赖。请在项目目录运行 python -m pip install '.[desktop]'。"
        ) from None
    bridge = Bridge(controller)
    window = webview.create_window(
        "NodeScope · 节点纯净度检测",
        html=page(),
        js_api=bridge,
        width=1400,
        height=875,
        min_size=(1040, 650),
        text_select=True,
        background_color="#F3F6FA",
    )
    window.events.closed += bridge.stop
    webview.start(gui=host.gui, private_mode=True)
    return 0
