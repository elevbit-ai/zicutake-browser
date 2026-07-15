import http.server
import json
import os
import socketserver
import sys
import threading

import webview

from activity_system import ActivitySystem

PORT = 8877
APP_TITLE = "Zicutake Browser | USAcomment.com - Joaquim Pedro de Morais Filho"
HOME_URL = "https://www.usacomment.com"
SHELL_NAME = "browser_shell.html"


def resource_dir():
    if getattr(sys, "frozen", False):
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))


class AssetHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_GET(self):
        if self.path.startswith("/assets/"):
            name = self.path.split("/assets/", 1)[1].split("?", 1)[0]
            path = os.path.join(resource_dir(), name)
            if os.path.isfile(path):
                if name.lower().endswith(".png"):
                    ctype = "image/png"
                elif name.lower().endswith(".ico"):
                    ctype = "image/x-icon"
                else:
                    ctype = "application/octet-stream"
                with open(path, "rb") as handle:
                    data = handle.read()
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
        return super().do_GET()


class BrowserApi:
    def __init__(self):
        self.full_mode = False
        self.activity = ActivitySystem()
        self.activity.on_app_start()
        self.javascript_enabled = bool(self.activity.get_setting("javascript_enabled", True))
        self.current_url = HOME_URL
        self._load_event = threading.Event()
        self._nav_hooks_ready = False

    def _window(self):
        return webview.windows[0]

    def _apply_javascript_setting(self):
        try:
            settings = self._window().gui.webview.CoreWebView2.Settings
            settings.IsScriptEnabled = self.javascript_enabled
            return True
        except Exception:
            return False

    def get_javascript_enabled(self):
        return {"enabled": self.javascript_enabled}

    def set_javascript_enabled(self, enabled):
        self.javascript_enabled = bool(enabled)
        self.activity.set_setting("javascript_enabled", self.javascript_enabled)
        applied = self._apply_javascript_setting()
        self.activity.log_event(
            "settings",
            f"JavaScript {'ativado' if self.javascript_enabled else 'desativado'}",
        )
        if self.full_mode and self.current_url:
            self._window().load_url(self.current_url)
        return {"ok": True, "enabled": self.javascript_enabled, "applied": applied}

    def toggle_javascript(self):
        return self.set_javascript_enabled(not self.javascript_enabled)

    def open_full(self, url):
        if not url:
            url = HOME_URL
        if not url.startswith(("http://", "https://", "ftp://")):
            url = "https://" + url.lstrip("/")

        self.current_url = url
        self.activity.log_navigation(url, action="open_full")
        win = self._window()
        self.full_mode = True
        self._load_event.clear()
        win.set_title(f"{APP_TITLE} - {url}")
        self._apply_javascript_setting()
        win.load_url(url)
        self._load_event.wait(timeout=90)
        return {"ok": True, "url": url, "javascript_enabled": self.javascript_enabled}

    def return_to_shell(self):
        self.activity.log_event("navigation", "Retorno ao shell Zicutake")
        win = self._window()
        self.full_mode = False
        self.current_url = HOME_URL
        win.set_title(APP_TITLE)
        self._apply_javascript_setting()
        win.load_url(f"http://127.0.0.1:{PORT}/{SHELL_NAME}")
        return {"ok": True}

    def log_navigation(self, url, action="visit", title=""):
        return self.activity.log_navigation(url, action=action, title=title)

    def log_login(self, data):
        if not self.javascript_enabled:
            return {"ok": False, "skipped": True}
        return self.activity.log_login(data or {})

    def log_activity(self, event_type, message="", extra=None):
        return self.activity.log_event(event_type, message, extra)

    def get_activity_summary(self):
        summary = self.activity.get_summary()
        summary["javascript_enabled"] = self.javascript_enabled
        return summary

    def get_navigation_cache(self):
        return self.activity.get_navigation_cache()

    def open_logs_folder(self):
        return self.activity.open_data_folder()

    def cache_page_meta(self, url, title="", size=0):
        return self.activity.cache_page_meta(url, title, size)


LOGIN_WATCHER_JS = r"""
(function(){
    if (window.__zicutakeWatcher) return;
    window.__zicutakeWatcher = true;
    function reportLogin(form) {
        try {
            const user = form.querySelector('input[type="email"], input[type="text"], input[name*="user" i], input[name*="login" i], input[id*="user" i], input[id*="login" i]');
            const pass = form.querySelector('input[type="password"]');
            if (!pass) return;
            pywebview.api.log_login({
                url: location.href,
                host: location.hostname,
                username: user ? (user.value || '').trim() : '',
                title: document.title || ''
            });
        } catch(e) {}
    }
    document.addEventListener('submit', function(e){
        if (e.target && e.target.tagName === 'FORM') reportLogin(e.target);
    }, true);
    document.querySelectorAll('form').forEach(function(form){
        form.addEventListener('submit', function(){ reportLogin(form); });
    });
    const passFields = document.querySelectorAll('input[type="password"]');
    if (passFields.length) {
        pywebview.api.log_activity('login_page', 'Pagina com campo de senha detectada', {
            url: location.href, host: location.hostname, title: document.title || '', fields: passFields.length
        });
    }
    pywebview.api.cache_page_meta(location.href, document.title || '', 0);
})();
"""

SHOW_LOADING_JS = """
(function(){
    let el = document.getElementById('zb-page-loading');
    if (!el) {
        el = document.createElement('div');
        el.id = 'zb-page-loading';
        el.style.cssText = 'position:fixed;inset:0;z-index:2147483646;background:rgba(220,255,220,0.94);display:flex;flex-direction:column;align-items:center;justify-content:center;font:13px Tahoma,sans-serif;color:#006600;';
        el.innerHTML = '<div style="font-size:52px;font-weight:bold;color:#90ee90;text-shadow:2px 2px #006600;">Z</div><div style="margin-top:8px;">A carregar pagina...</div><div style="width:180px;height:6px;border:1px solid #006600;margin-top:12px;background:#fff;"><div id="zb-load-bar" style="height:100%;width:35%;background:#90ee90;animation:zbload 1s linear infinite;"></div></div><style>@keyframes zbload{0%{width:10%}50%{width:85%}100%{width:10%}}</style>';
        document.body.appendChild(el);
    }
    el.style.display = 'flex';
})();
"""

HIDE_LOADING_JS = """
(function(){
    const el = document.getElementById('zb-page-loading');
    if (el) el.style.display = 'none';
})();
"""


def setup_navigation_hooks(window, api):
    if api._nav_hooks_ready:
        return

    def attach():
        try:
            core = window.gui.webview.CoreWebView2

            def on_nav_start(sender, args):
                if api.full_mode:
                    try:
                        window.evaluate_js(SHOW_LOADING_JS)
                    except Exception:
                        pass

            def on_nav_complete(sender, args):
                api._load_event.set()
                if api.full_mode:
                    try:
                        window.evaluate_js(HIDE_LOADING_JS)
                    except Exception:
                        pass
                    inject_chrome(window, api)
                    if api.javascript_enabled:
                        try:
                            window.evaluate_js(LOGIN_WATCHER_JS)
                        except Exception:
                            pass

            core.NavigationStarting += on_nav_start
            core.NavigationCompleted += on_nav_complete
            api._nav_hooks_ready = True
            api._apply_javascript_setting()
        except Exception:
            threading.Timer(0.4, attach).start()

    attach()


def on_loaded(window, api):
    def _handler():
        setup_navigation_hooks(window, api)
        api._apply_javascript_setting()
        api._load_event.set()

        if api.full_mode:
            try:
                window.evaluate_js(HIDE_LOADING_JS)
            except Exception:
                pass
            inject_chrome(window, api)
            if api.javascript_enabled:
                try:
                    window.evaluate_js(LOGIN_WATCHER_JS)
                except Exception:
                    pass
        else:
            try:
                window.evaluate_js(
                    f"if (window.syncJavascriptToggle) syncJavascriptToggle({json.dumps(api.javascript_enabled)});"
                )
            except Exception:
                pass
            try:
                api.activity.log_event("shell", "Shell Zicutake carregado")
            except Exception:
                pass

    threading.Timer(0.5, _handler).start()


def inject_chrome(window, api):
    js_enabled = "ON" if api.javascript_enabled else "OFF"
    js_style = "background:#90ee90;color:#003300;" if api.javascript_enabled else "background:#ffcccc;color:#990000;"
    js = f"""
    (function(){{
        if (document.getElementById('zicutake-chrome')) return;
        const style = document.createElement('style');
        style.textContent = 'body {{ margin-top: 58px !important; }}';
        document.head.appendChild(style);
        const bar = document.createElement('div');
        bar.id = 'zicutake-chrome';
        bar.style.cssText = 'position:fixed;top:0;left:0;right:0;z-index:2147483647;background:#c0c0c0;border-bottom:2px solid #808080;padding:4px 6px;font:11px Tahoma,sans-serif;display:flex;gap:4px;align-items:center;box-shadow:inset 0 1px 0 #fff;';
        bar.innerHTML = `
            <button id="zb-shell" style="height:22px;min-width:74px;border:2px solid;border-color:#fff #404040 #404040 #fff;background:#c0c0c0;cursor:pointer;">Zicutake</button>
            <button id="zb-back" style="height:22px;min-width:28px;border:2px solid;border-color:#fff #404040 #404040 #fff;background:#c0c0c0;cursor:pointer;">&lt;</button>
            <button id="zb-fwd" style="height:22px;min-width:28px;border:2px solid;border-color:#fff #404040 #404040 #fff;background:#c0c0c0;cursor:pointer;">&gt;</button>
            <button id="zb-reload" style="height:22px;min-width:52px;border:2px solid;border-color:#fff #404040 #404040 #fff;background:#c0c0c0;cursor:pointer;">Reload</button>
            <button id="zb-js" style="height:22px;min-width:42px;border:2px solid;border-color:#fff #404040 #404040 #fff;cursor:pointer;{js_style}">JS:{js_enabled}</button>
            <span id="zb-load" style="display:none;font-weight:bold;color:#006600;margin-left:4px;">Z ...</span>
            <span style="font-weight:bold;margin-left:4px;">Location:</span>
            <input id="zb-url" style="flex:1;height:22px;border:2px solid;border-color:#404040 #fff #fff #404040;padding:0 4px;font:12px monospace;" />
            <button id="zb-go" style="height:22px;min-width:36px;border:2px solid;border-color:#fff #404040 #404040 #fff;background:#c0c0c0;cursor:pointer;">Go</button>
        `;
        document.body.appendChild(bar);
        const urlInput = document.getElementById('zb-url');
        urlInput.value = location.href;
        document.getElementById('zb-shell').onclick = function(){{ pywebview.api.return_to_shell(); }};
        document.getElementById('zb-back').onclick = function(){{ history.back(); pywebview.api.log_navigation(location.href, 'back'); }};
        document.getElementById('zb-fwd').onclick = function(){{ history.forward(); pywebview.api.log_navigation(location.href, 'forward'); }};
        document.getElementById('zb-reload').onclick = function(){{ location.reload(); pywebview.api.log_navigation(location.href, 'reload'); }};
        document.getElementById('zb-js').onclick = async function(){{
            const r = await pywebview.api.toggle_javascript();
            const btn = document.getElementById('zb-js');
            if (r.enabled) {{ btn.textContent = 'JS:ON'; btn.style.background = '#90ee90'; btn.style.color = '#003300'; }}
            else {{ btn.textContent = 'JS:OFF'; btn.style.background = '#ffcccc'; btn.style.color = '#990000'; }}
        }};
        document.getElementById('zb-go').onclick = function(){{
            let v = urlInput.value.trim();
            if (!/^https?:\\/\\//i.test(v)) v = 'https://' + v;
            pywebview.api.open_full(v);
        }};
        urlInput.addEventListener('keydown', function(e){{ if (e.key === 'Enter') document.getElementById('zb-go').click(); }});
    }})();
    """
    try:
        window.evaluate_js(js)
    except Exception:
        pass


def start_server(directory):
    os.chdir(directory)
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), AssetHandler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd


def main():
    base = resource_dir()
    shell_path = os.path.join(base, SHELL_NAME)
    if not os.path.isfile(shell_path):
        import ctypes

        ctypes.windll.user32.MessageBoxW(0, f"Shell nao encontrado:\n{SHELL_NAME}", APP_TITLE, 0x10)
        sys.exit(1)

    start_server(base)
    api = BrowserApi()
    url = f"http://127.0.0.1:{PORT}/{SHELL_NAME}"

    window = webview.create_window(
        APP_TITLE,
        url,
        width=1100,
        height=760,
        min_size=(800, 560),
        resizable=True,
        text_select=True,
        js_api=api,
    )
    window.events.loaded += lambda: on_loaded(window, api)
    webview.start(gui="edgechromium")


if __name__ == "__main__":
    main()