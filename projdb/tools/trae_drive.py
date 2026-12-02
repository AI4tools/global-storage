"""Trae 国际版(CDP) 驱动：发送 + 等回复 + 抓最后一条。

用法:
  python tools/trae_drive.py status
  python tools/trae_drive.py send "文本"
  python tools/trae_drive.py wait [秒]
  python tools/trae_drive.py say "文本" [秒]
  python tools/trae_drive.py probe        # 探测回复所在 DOM
"""
import json
import sys
import time
import urllib.request

from websockets.sync.client import connect as ws_connect

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
PORT = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 9225
ARGS = sys.argv[1:]
if ARGS and ARGS[0].isdigit():
    ARGS = ARGS[1:]

SEL_IN = '.chat-input-v2-input-box-editable'
SEL_SEND = '.chat-input-v2-send-button'
SEL_STOP = '[class*="chat-input-v2"] [class*="stop"]'
SEL_MSG = ('[class*="chat-message"], [class*="message-item"], [class*="chat-turn"], '
           '[class*="markdown-body"]')


def targets():
    with urllib.request.urlopen(f'http://127.0.0.1:{PORT}/json/list', timeout=5) as r:
        return json.load(r)


class CDP:
    def __init__(self, url):
        self.ws = ws_connect(url, max_size=256 * 1024 * 1024, open_timeout=30)
        self.i = 0

    def call(self, m, p=None):
        self.i += 1
        self.ws.send(json.dumps({'id': self.i, 'method': m, 'params': p or {}}))
        while True:
            r = json.loads(self.ws.recv(timeout=300))
            if r.get('id') == self.i:
                if 'error' in r:
                    raise RuntimeError(r['error'])
                return r.get('result')

    def ev(self, e):
        r = self.call('Runtime.evaluate', {'expression': e, 'returnByValue': True,
                                           'awaitPromise': True})
        if r.get('exceptionDetails'):
            return {'__js_error': str(r['exceptionDetails'])[:200]}
        return r.get('result', {}).get('value')

    def click(self, sel):
        r = self.ev("(() => { const e = document.querySelector(%s); if (!e) return null;"
                    " const b = e.getBoundingClientRect();"
                    " return JSON.stringify([b.x+b.width/2, b.y+b.height/2]); })()" % json.dumps(sel))
        if not r:
            return False
        x, y = json.loads(r)
        for t, btns in (('mouseMoved', 0), ('mousePressed', 1), ('mouseReleased', 0)):
            p = {'type': t, 'x': x, 'y': y}
            if t != 'mouseMoved':
                p.update({'button': 'left', 'buttons': btns, 'clickCount': 1})
            self.call('Input.dispatchMouseEvent', p)
        time.sleep(0.5)
        return True


def connect():
    c = CDP([t for t in targets() if t.get('type') == 'page'][0]['webSocketDebuggerUrl'])
    c.call('Runtime.enable')
    return c


def draft(c):
    return (c.ev("(document.querySelector('%s')||{}).innerText||''" % SEL_IN) or '').strip()


def busy(c):
    return bool(c.ev("!!document.querySelector('%s')" % SEL_STOP))


def fill(c, text):
    """聚焦 + Ctrl+A + Backspace + insertText。"""
    obj = c.call('Runtime.evaluate', {'expression': "document.querySelector('%s')" % SEL_IN})['result'].get('objectId')
    if not obj:
        raise SystemExit('找不到 chat 输入框（是否未登录？）')
    c.call('DOM.enable')
    c.call('DOM.focus', {'objectId': obj})
    for t in ('keyDown', 'keyUp'):
        c.call('Input.dispatchKeyEvent', {'type': t, 'key': 'a', 'code': 'KeyA',
                                          'windowsVirtualKeyCode': 65, 'nativeVirtualKeyCode': 65,
                                          'modifiers': 2})
    c.call('Input.dispatchKeyEvent', {'type': 'keyDown', 'key': 'Backspace', 'code': 'Backspace',
                                      'windowsVirtualKeyCode': 8, 'nativeVirtualKeyCode': 8})
    c.call('Input.dispatchKeyEvent', {'type': 'keyUp', 'key': 'Backspace', 'code': 'Backspace',
                                      'windowsVirtualKeyCode': 8, 'nativeVirtualKeyCode': 8})
    time.sleep(0.3)
    c.call('Input.insertText', {'text': text})
    time.sleep(0.6)
    return draft(c)


def send(c, text):
    got = fill(c, text)
    if not got:
        raise SystemExit('文本没进输入框')
    for _ in range(6):          # 等发送键从 disabled 变可点
        if c.ev("(() => { const b=document.querySelector('%s'); return !!(b && !b.disabled); })()" % SEL_SEND):
            break
        time.sleep(0.3)
    if not c.click(SEL_SEND):
        raise SystemExit('发送键不存在')
    t0 = time.time()
    while time.time() - t0 < 20:
        if not draft(c):
            return True
        time.sleep(0.4)
    return False


def last_reply(c):
    """Trae 国际版的回复渲染在 .markdown-renderer（外层 .core-finish-card）。"""
    return c.ev(r"""(() => {
      const els = [...document.querySelectorAll('.markdown-renderer')].filter(e => e.offsetParent !== null);
      if (!els.length) return null;
      const t = (els[els.length - 1].innerText || '').trim();
      return t ? JSON.stringify({n: els.length, text: t}) : null;
    })()""")


def new_task(c):
    """Ctrl+Shift+P → 「新建任务 New Task」→ Enter。返回是否成功。"""
    # 先关掉可能开着的命令面板/菜单
    for t in ('keyDown', 'keyUp'):
        c.call('Input.dispatchKeyEvent', {'type': t, 'key': 'Escape', 'code': 'Escape',
                                          'windowsVirtualKeyCode': 27, 'nativeVirtualKeyCode': 27})
    time.sleep(0.4)
    for t in ('keyDown', 'keyUp'):
        c.call('Input.dispatchKeyEvent', {'type': t, 'key': 'P', 'code': 'KeyP',
                                          'windowsVirtualKeyCode': 80, 'nativeVirtualKeyCode': 80,
                                          'modifiers': 2 | 8})
    time.sleep(1.4)
    if not c.ev("!!document.querySelector('.quick-input-widget')"):
        return False
    c.call('Input.insertText', {'text': '新建任务'})
    time.sleep(1.2)
    first = c.ev("""(() => {
      const r = [...document.querySelectorAll('.quick-input-list .monaco-list-row')]
        .map(e => (e.innerText || '').trim()).filter(Boolean);
      return r.length ? r[0] : null;
    })()""")
    if not first or '新建任务' not in first:
        for t in ('keyDown', 'keyUp'):
            c.call('Input.dispatchKeyEvent', {'type': t, 'key': 'Escape', 'code': 'Escape',
                                              'windowsVirtualKeyCode': 27, 'nativeVirtualKeyCode': 27})
        return False
    for t in ('keyDown', 'keyUp'):
        c.call('Input.dispatchKeyEvent', {'type': t, 'key': 'Enter', 'code': 'Enter',
                                          'windowsVirtualKeyCode': 13, 'nativeVirtualKeyCode': 13})
    time.sleep(2.5)
    return True


def wait_done(c, timeout=300, quiet=5.0, baseline_n=0):
    """文本连续 quiet 秒不变即认为完成。

    baseline_n: 发送前的 .markdown-renderer 数量。必须等数量超过它（出现新回复）
    才开始稳定判定，否则会立刻返回上一轮的旧回复。
    """
    t0 = time.time()
    last = None
    stable = None
    while time.time() - t0 < timeout:
        cur = last_reply(c)
        if cur is None:
            time.sleep(1.0)
            continue
        n = json.loads(cur)['n']
        if n <= baseline_n:          # 新回复还没出现
            last = None
            stable = None
            time.sleep(1.0)
            continue
        if cur == last:
            if stable is None:
                stable = time.time()
        else:
            last = cur
            stable = None
        if stable and time.time() - stable >= quiet:
            break
        time.sleep(1.0)
    return last


def main():
    if not ARGS:
        ARGS.append('status')
    cmd = ARGS[0]
    c = connect()
    if cmd == 'status':
        print(json.dumps({
            'draft': draft(c),
            'busy': busy(c),
            'send_disabled': bool(c.ev("(() => { const b=document.querySelector('%s'); return b ? b.disabled : null; })()" % SEL_SEND)),
            'logged_in': bool(c.ev("!!document.querySelector('%s')" % SEL_IN)),
        }, ensure_ascii=False, indent=1))
    elif cmd == 'send':
        ok = send(c, ARGS[1])
        print('sent' if ok else 'NOT SENT (输入框残留)')
    elif cmd == 'wait':
        r = wait_done(c, float(ARGS[1]) if len(ARGS) > 1 else 300)
        print(r)
    elif cmd == 'say':
        base = last_reply(c)
        base_n = json.loads(base)['n'] if base else 0
        print('send ->', send(c, ARGS[1]), f'(baseline n={base_n})')
        r = wait_done(c, float(ARGS[2]) if len(ARGS) > 2 else 300, baseline_n=base_n)
        print('--- reply ---')
        print(r)
    elif cmd == 'newtask':
        print('newtask ->', new_task(c))
    elif cmd == 'probe':
        print(c.ev(r"""(() => {
          const out = [];
          for (const s of ['[class*="chat-message"]','[class*="message-item"]','[class*="chat-turn"]','[class*="markdown-body"]','[class*="chat-list"]']) {
            const els = [...document.querySelectorAll(s)].filter(e => e.offsetParent !== null);
            if (els.length) out.push({sel:s, n:els.length, sample:(els[els.length-1].innerText||'').trim().slice(0,120)});
          }
          return JSON.stringify(out, null, 1);
        })()"""))
    else:
        raise SystemExit(__doc__)
    c.ws.close()


if __name__ == '__main__':
    main()
