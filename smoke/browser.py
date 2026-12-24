"""Small WebKitGTK driver for the local YouTV admin fixture."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gio, GLib, Gtk, WebKit2


def wait(predicate, description):
    deadline = time.monotonic() + 12
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError(f"Timed out waiting for {description}")
        GLib.MainContext.default().iteration(False)
        time.sleep(.005)


class Browser:
    def __init__(self, width, deny_storage=False):
        self.width = width
        self.window = Gtk.Window()
        self.window.set_default_size(width, 800)
        context = WebKit2.WebContext.new_ephemeral()
        self.web = WebKit2.WebView(web_context=context)
        if deny_storage:
            script = WebKit2.UserScript.new("""
                for (const key of ["localStorage", "sessionStorage"]) {
                    Object.defineProperty(window, key, {get() { throw new DOMException("Denied", "SecurityError"); }});
                }""", WebKit2.UserContentInjectedFrames.TOP_FRAME, WebKit2.UserScriptInjectionTime.START, None, None)
            self.web.get_user_content_manager().add_script(script)
        self.window.add(self.web)
        self.window.show_all()

    def close(self):
        self.window.destroy()

    def js(self, expression):
        results = []
        self.web.evaluate_javascript(
            f"JSON.stringify(({expression}) ?? null)", -1, None, None, None,
            lambda web, result: results.append(result))
        wait(lambda: results, 'JavaScript evaluation')
        value = self.web.evaluate_javascript_finish(results[0])
        return json.loads(value.to_string())

    def until(self, condition):
        wait(lambda: self.js(condition), condition)

    @contextmanager
    def hold_response(self, method, path):
        """Pause one real response until the block exits, even if an assertion fails."""
        self.js(f"""(() => {{
            const original = window.fetch;
            const hold = window.heldResponse = {{original}};
            const released = new Promise(resolve => hold.release = resolve);
            window.fetch = async (url, options = {{}}) => {{
                if (url !== {json.dumps(path)} || (options.method || 'GET') !== {json.dumps(method)})
                    return original(url, options);
                window.fetch = original;
                const response = await original(url, options);
                hold.ready = true;
                await released;
                return response;
            }};
        }})()""")
        try:
            yield lambda: self.until("window.heldResponse.ready")
        finally:
            self.js("""(() => {
                window.fetch = window.heldResponse.original;
                window.heldResponse.release();
                delete window.heldResponse;
            })()""")

    def login(self, host, password, cert):
        certificate = Gio.TlsCertificate.new_from_file(str(cert))
        self.web.get_context().allow_tls_certificate_for_host(certificate, "127.0.0.1")
        self.web.load_uri('https://' + host + '/')
        wait(lambda: not self.web.is_loading(), "login page load")
        self.until("document.readyState === 'complete' && !!document.querySelector('#access input')")
        self.js(f"document.querySelector('#access input').value = {json.dumps(password)}")
        self.js("document.querySelector('#access').requestSubmit()")
        self.until("!!document.querySelector('#search') && document.readyState === 'complete'")
        self.until(f"innerWidth === {self.width}")

    def visit(self, path, text):
        # Adjacent pages may show the same Episode before hashchange runs.
        self.js("void (window.previousView = document.querySelector('#content').firstElementChild)")
        self.js(f"location.hash = {json.dumps(path)}")
        self.until(f"""document.querySelector('#content').firstElementChild !== window.previousView &&
            document.querySelector('#content').innerText.includes({json.dumps(text)})""")
        self.js("delete window.previousView")

    def fill(self, name, value):
        self.until(f"""!!document.querySelector('input[name="{name}"]')""")
        self.js(f"""document.querySelector('input[name="{name}"]').value = {json.dumps(value)}""")

    def content(self):
        return self.js("document.querySelector('#content').innerText")

    def click(self, label):
        self.until(f"""(() => {{
            const control = [...document.querySelectorAll('button, a')].find(el =>
                el.getClientRects().length && !el.disabled &&
                (el.innerText.trim() === {json.dumps(label)} || el.getAttribute('aria-label') === {json.dumps(label)}));
            if (!control) return false;
            control.click();
            return true;
        }})()""")

    def choose(self, label, text):
        self.js(f"""(() => {{
            const select = document.querySelector('select[aria-label="{label}"]');
            select.value = [...select.options].find(option => option.text === {json.dumps(text)}).value;
            select.dispatchEvent(new Event('change', {{bubbles: true}}));
        }})()""")

    def search(self, query):
        self.js(f"""(() => {{
            const field = document.querySelector('input[aria-label="Search Channels"]');
            field.value = {json.dumps(query)};
            field.dispatchEvent(new Event('input', {{bubbles: true}}));
        }})()""")

    def capture(self, name):
        self.js("window.painted = false")
        self.js("void requestAnimationFrame(() => requestAnimationFrame(() => window.painted = true))")
        self.until("window.painted")
        width, scroll = self.js("[innerWidth, document.documentElement.scrollWidth]")
        if width != self.width or scroll > width:
            raise AssertionError(f"{name}: expected {self.width}px, viewport {width}px, page {scroll}px")
        if folder := os.getenv('YOUTV_SCREENSHOTS'):
            path = Path(folder) / f'{width}-{name}.png'
            path.parent.mkdir(parents=True, exist_ok=True)
            # Capture the web process's visible content directly. The GTK window
            # can still show the previous route after WebKit has finished layout.
            results = []
            self.web.get_snapshot(WebKit2.SnapshotRegion.VISIBLE, WebKit2.SnapshotOptions.NONE,
                                  None, lambda web, result: results.append(result))
            wait(lambda: results, f"WebKit snapshot for {name}")
            self.web.get_snapshot_finish(results[0]).write_to_png(str(path))
            print(path)
