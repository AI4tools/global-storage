"""点开 Trae 国际版的 Cue 面板并探测输入框/登录墙。"""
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
        time.sleep(0.6)
        return (x, y)


c = CDP([t for t in targets() if t.get('type') == 'page'][0]['webSocketDebuggerUrl'])
c.call('Runtime.enable')

# 1. 打开 Cue 面板
print('click CUE ->', c.click(
    """[...document.querySelectorAll('button,[role=button],li,a')]
   .find(e => e.offsetParent && ((e.getAttribute('aria-label')||'')==='CUE'
       || (e.innerText||'').trim()==='CUE'))"""))
time.sleep(3)

JS = r"""(() => {
  const vis = e => e && e.offsetParent !== null;
  const desc = e => ({tag: e.tagName, cls: (e.className||'').toString().slice(0,80),
    tid: e.getAttribute('data-testid')||'', ph: e.getAttribute('placeholder')||'',
    aria: e.getAttribute('aria-label')||'', txt: (e.innerText||'').trim().slice(0,50),
    ce: e.getAttribute('contenteditable')||''});
  const out = {};
  out.editables = [...document.querySelectorAll('[contenteditable="true"], textarea')]
      .filter(vis).map(desc).slice(0,20);
  out.iframes = [...document.querySelectorAll('iframe, webview')]
      .filter(vis).map(e => ({tag:e.tagName, src:(e.src||'').slice(0,100), cls:(e.className||'').toString().slice(0,60)}));
  out.login = [...document.querySelectorAll('button,a,div')]
      .filter(e => vis(e) && /^(登录|登入|Login|Sign in|Sign up)$/.test((e.innerText||'').trim()))
      .map(desc).slice(0,5);
  out.rightText = (document.body.innerText||'').slice(-900);
  return JSON.stringify(out);
})()"""
print(json.dumps(json.loads(c.eval(JS)), ensure_ascii=False, indent=1))

print('\n=== 所有 page targets ===')
for t in targets():
    print(' ', t.get('type'), '|', t.get('title','')[:40], '|', t.get('url','')[:80])
