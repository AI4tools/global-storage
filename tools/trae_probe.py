"""探测 Trae 国际版(9225) 的聊天界面 DOM，找出输入框/发送键/登录墙。"""
import json, sys, urllib.request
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
            return {'__js_error': str(r['exceptionDetails'])[:300]}
        return r.get('result', {}).get('value')


pg = [t for t in targets() if t.get('type') == 'page'][0]
c = CDP(pg['webSocketDebuggerUrl'])
c.call('Runtime.enable')

JS = r"""(() => {
  const vis = e => e && e.offsetParent !== null;
  const desc = e => ({
    tag: e.tagName,
    cls: (e.className || '').toString().slice(0, 90),
    id: e.id || '',
    tid: e.getAttribute('data-testid') || '',
    ph: e.getAttribute('placeholder') || '',
    aria: e.getAttribute('aria-label') || '',
    txt: (e.innerText || '').trim().slice(0, 40),
    ce: e.getAttribute('contenteditable') || ''
  });
  const out = {};
  out.title = document.title;
  out.url = location.href.slice(0, 120);
  out.editables = [...document.querySelectorAll('[contenteditable="true"], textarea')].filter(vis).map(desc).slice(0, 15);
  out.loginHints = [...document.querySelectorAll('button, a, div')]
      .filter(e => vis(e) && /登录|登入|Login|Sign in|Sign up|Log out|登录以/.test((e.innerText || '')))
      .map(desc).slice(0, 8);
  out.testids = [...document.querySelectorAll('[data-testid]')].filter(vis)
      .map(e => e.getAttribute('data-testid')).filter((v, i, a) => a.indexOf(v) === i).slice(0, 60);
  out.buttons = [...document.querySelectorAll('button, [role="button"]')].filter(vis)
      .map(e => ({ tid: e.getAttribute('data-testid') || '', aria: e.getAttribute('aria-label') || '',
                   txt: (e.innerText || '').trim().slice(0, 20) }))
      .filter(b => b.tid || b.aria || b.txt).slice(0, 40);
  out.bodyText = (document.body.innerText || '').slice(0, 600);
  return JSON.stringify(out);
})()"""

print(json.dumps(json.loads(c.eval(JS)), ensure_ascii=False, indent=1))
