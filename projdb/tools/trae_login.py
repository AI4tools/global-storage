"""点 Trae 国际版登录按钮，探测登录面板形态。"""
import json, sys, time, urllib.request
from websockets.sync.client import connect as ws_connect

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 9225


def targets():
    with urllib.request.urlopen(f'http://127.0.0.1:{PORT}/json/list', timeout=5) as r:
        return json.load(r)


class CDP:
    def __init__(self, url):
        self.ws = ws_connect(url, max_size=64 * 1024 * 1024, open_timeout=30)
        self.i = 0

    def call(self, method, params=None):
        self.i += 1
        self.ws.send(json.dumps({'id': self.i, 'method': method, 'params': params or {}}))
        while True:
            m = json.loads(self.ws.recv(timeout=60))
            if m.get('id') == self.i:
                return m.get('result') if 'error' not in m else {'__error': m['error']}

    def eval(self, expr):
        r = self.call('Runtime.evaluate', {'expression': expr, 'returnByValue': True,
                                           'awaitPromise': True})
        if r.get('exceptionDetails'):
            return {'__js_error': str(r['exceptionDetails'])[:200]}
        return r.get('result', {}).get('value')

    def click(self, js_finder):
        r = self.eval("(() => { const e = (%s); if (!e) return null;"
                      " const b = e.getBoundingClientRect();"
                      " return JSON.stringify([b.x+b.width/2, b.y+b.height/2]); })()" % js_finder)
        if not r:
            return None
        x, y = json.loads(r)
        for t, btns in (('mouseMoved', 0), ('mousePressed', 1), ('mouseReleased', 0)):
            p = {'type': t, 'x': x, 'y': y}
            if t != 'mouseMoved':
                p.update({'button': 'left', 'buttons': btns, 'clickCount': 1})
            self.call('Input.dispatchMouseEvent', p)
        time.sleep(0.8)
        return (round(x), round(y))


c = CDP([t for t in targets() if t.get('type') == 'page'][0]['webSocketDebuggerUrl'])
c.call('Runtime.enable')

print('click 登录 ->', c.click(
    "document.querySelector('.no-login-welcome__button')"))
time.sleep(4)

JS = r"""(() => {
  const vis = e => e && e.offsetParent !== null;
  const out = {};
  out.pages = document.querySelectorAll('body').length;
  out.iframes = [...document.querySelectorAll('iframe,webview')].filter(vis)
      .map(e => ({tag:e.tagName, src:(e.src||'').slice(0,120)}));
  out.inputs = [...document.querySelectorAll('input,textarea,[contenteditable="true"]')].filter(vis)
      .map(e => ({tag:e.tagName, type:e.type||'', ph:e.placeholder||'',
                  aria:e.getAttribute('aria-label')||'', cls:(e.className||'').toString().slice(0,60)}));
  out.qr = [...document.querySelectorAll('img,canvas,svg')].filter(vis)
      .map(e => ({tag:e.tagName, cls:(e.className||'').toString().slice(0,50),
                  src:(e.src||'').slice(0,60), w:Math.round(e.getBoundingClientRect().width)}))
      .filter(o => o.w > 80).slice(0,8);
  out.text = (document.body.innerText||'').slice(-700);
  return JSON.stringify(out);
})()"""
print(json.dumps(json.loads(c.eval(JS)), ensure_ascii=False, indent=1))

print('\n=== 新出现的 targets ===')
for t in targets():
    print(' ', t.get('type'), '|', t.get('title', '')[:50], '|', (t.get('url') or '')[:100])
