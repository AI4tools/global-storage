"""按文本点 Trae 元素（选最内层匹配），可多次。用法: python trae_click.py 9225 个人用户 [更多文本...]"""
import json, sys, time, urllib.request
from websockets.sync.client import connect as ws_connect

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
PORT = int(sys.argv[1])
TEXTS = sys.argv[2:]


def targets():
    with urllib.request.urlopen(f'http://127.0.0.1:{PORT}/json/list', timeout=5) as r:
        return json.load(r)


class CDP:
    def __init__(self, url):
        self.ws = ws_connect(url, max_size=64 * 1024 * 1024, open_timeout=30)
        self.i = 0

    def call(self, m, p=None):
        self.i += 1
        self.ws.send(json.dumps({'id': self.i, 'method': m, 'params': p or {}}))
        while True:
            r = json.loads(self.ws.recv(timeout=60))
            if r.get('id') == self.i:
                return r.get('result') if 'error' not in r else {'__error': r['error']}

    def eval(self, expr):
        r = self.call('Runtime.evaluate', {'expression': expr, 'returnByValue': True,
                                           'awaitPromise': True})
        if r.get('exceptionDetails'):
            return {'__js_error': str(r['exceptionDetails'])[:200]}
        return r.get('result', {}).get('value')

    def click_text(self, text):
        finder = json.dumps(text)
        js = """(() => {
          const want = %s;
          const cands = [...document.querySelectorAll('button,a,div,span,li,[role=button],[role=menuitem]')]
            .filter(e => e.offsetParent && (e.innerText||'').trim() === want);
          if (!cands.length) return null;
          cands.sort((a,b) => a.querySelectorAll('*').length - b.querySelectorAll('*').length);
          const b = cands[0].getBoundingClientRect();
          if (b.width < 1 || b.height < 1) return null;
          return JSON.stringify([b.x+b.width/2, b.y+b.height/2]);
        })()""" % finder
        r = self.eval(js)
        if not r:
            return None
        x, y = json.loads(r)
        for t, btns in (('mouseMoved', 0), ('mousePressed', 1), ('mouseReleased', 0)):
            p = {'type': t, 'x': x, 'y': y}
            if t != 'mouseMoved':
                p.update({'button': 'left', 'buttons': btns, 'clickCount': 1})
            self.call('Input.dispatchMouseEvent', p)
        time.sleep(1.2)
        return (round(x), round(y))


c = CDP([t for t in targets() if t.get('type') == 'page'][0]['webSocketDebuggerUrl'])
c.call('Runtime.enable')

for t in TEXTS:
    print(f'click {t!r} ->', c.click_text(t))
    time.sleep(2.5)

print('\n=== targets ===')
for t in targets():
    print(' ', t.get('type'), '|', (t.get('title') or '')[:50], '|', (t.get('url') or '')[:110])

print('\n=== body 尾部 ===')
print(c.eval("(document.body.innerText||'').slice(-500)"))
