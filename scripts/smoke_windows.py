"""Smoke test with the same embedded Edge runtime as the desktop app."""

import sys
import tempfile
import threading
import time
import traceback
from dataclasses import replace
from pathlib import Path

import webview

from nodescope.core.controller import ScanController
from nodescope.core.models import Node, Profile, row
from nodescope.desktop.bridge import Bridge
from nodescope.desktop.web import LocalUI
from nodescope.reporting import page
from nodescope.wiring import default_services

tmp = tempfile.TemporaryDirectory()
folder = Path(tmp.name)
sample = Node(1, "Demo / A", "fixture", "DEMO", {"name": "demo"})


def fake_profile():
    return Profile(folder, folder / "unused", [sample], 0, [], False, {})


def fake_probe(profile, node, iface, opts, stop):
    return dict(
        row(node),
        state="done",
        stacks={
            "4": {
                "before": {},
                "after": {},
                "samples": [],
                "error": "",
                "strict": True,
                "contacted": 1,
                "dnsFailed": 0,
                "binding": "demo",
                "checks": [{"name": "ChatGPT", "status": "Yes", "kind": "Region", "region": "JP"}],
            }
        },
    )


def blocked(*args, **kwargs):
    raise AssertionError("Network and external tools disabled in UI smoke tests")


services = replace(
    default_services(),
    load_profile=fake_profile,
    ensure_component=lambda _: folder,
    physical_interface=blocked,
    probe_node=fake_probe,
    diagnose=blocked,
)
session = ScanController(services, folder)
offline = "--report" in sys.argv
if offline:
    assert not session.start("all", [], {"sites": ["OpenAI"]})
    assert session.wait(5)["phase"] == "done"
html = page(session.snapshot() if offline else None)
api = None if offline else Bridge(session)
server = None
if "--web" in sys.argv:
    server = LocalUI(session)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    html = None
    api = None
w = webview.create_window(
    "跨国平台 · 本地界面验证",
    url=server.url if server else None,
    html=html,
    js_api=api,
    hidden=True,
    width=1320,
    height=830,
    text_select=True,
)
errors = []


def check():
    js = w.evaluate_js
    try:
        for _ in range(60):
            count = js("document.querySelectorAll('#body tr').length")
            if count:
                break
            time.sleep(0.18)
        print(
            "count",
            count,
            js(
                "[document.getElementById('phase').textContent,innerWidth,innerHeight,document.body.scrollWidth,document.body.scrollHeight]"
            ),
        )
        assert count
        if server:
            assert js("location.hash==='' && !!localClient && !$('endSession').hidden")
        assert js("document.querySelectorAll('.stat').length===5")
        assert js("document.body.scrollWidth<=innerWidth+1")
        assert js(
            "document.querySelector('#body tr').click();document.getElementById('detail').open"
        )
        if offline:
            assert js("document.querySelectorAll('#detailbody tr').length>1")
            assert js("document.querySelectorAll('#detailbody table').length>=1")
            assert js("document.querySelector('#start').offsetWidth===0")
            js(
                "document.querySelector('#detail').close();document.querySelector('#family').value='4';draw()"
            )
            assert js("document.querySelectorAll('#body tr').length>=1")
        else:
            assert js("document.querySelector('#workers').offsetWidth>0 && getOpts().workers===4")
            assert js("document.querySelector('#workers').options.length===8")
            assert js("document.querySelector('#workers').value='6';getOpts().workers===6")
            js("document.querySelector('#workers').value='4'")
            assert js(
                "document.querySelector('.command').scrollWidth<=document.querySelector('.command').clientWidth+1"
            )
            js(
                "document.getElementById('detail').close(); document.getElementById('configure').click()"
            )
            print("default sites", js("getOpts().sites.length"))
            assert js("getOpts().sites.length===41 && four.every(s=>getOpts().sites.includes(s))")
            assert js(
                "document.querySelector('[data-preset=four]').click();getOpts().sites.length===4"
            )
            assert js(
                "document.querySelector('[data-preset=quick]').click();getOpts().sites.length===12"
            )
            assert js(
                "document.querySelector('[data-preset=all]').click();getOpts().sites.length===41"
            )
            assert js(
                "document.querySelector('[data-preset=none]').click();getOpts().sites.length===0"
            )
            js(
                "document.querySelector('#settings').close();document.querySelector('#checkall').click()"
            )
            assert js("chosen.size>0")
            js("document.querySelector('#subset').click()")
            for _ in range(50):
                if js("data.phase==='done'"):
                    break
                time.sleep(0.10)
            assert js(
                "data.phase==='done' && data.count===1 && data.rows[0].stacks['4'].checks[0].region==='JP'"
            )
        js("document.querySelector('[data-tab=ips]').click()")
        assert js("document.querySelector('#head').textContent.includes('采样')")
        js("document.querySelector('[data-tab=local]').click()")
        assert js("!document.querySelector('#localPanel').hidden")
        print("OK")
    except Exception:
        traceback.print_exc()
        errors.append(1)
    finally:
        w.destroy()


webview.start(check, gui="edgechromium", private_mode=True)
if server:
    server.shutdown()
    server.server_close()
tmp.cleanup()
sys.exit(bool(errors))
