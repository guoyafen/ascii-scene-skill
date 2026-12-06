#!/usr/bin/env python3
"""把字符网格动画"定格"到某一帧并截图，用于没有摄像头/手势的 headless 验收。

用法:
    python3 snapshot.py page.html out.png --s 6 --p 0.8 --t 12.2
    python3 snapshot.py page.html out.png --s 3 --p 0.5 --t 7 --size 720x1280 --split 1

参数约定（页面需暴露这些全局名，参考 assets/ 里的实现）:
    autoPlay / paused / seg / segStart[] / CFG.TIMELINE / prog() / render() / clock

原理: 在 </body> 前注入一段脚本，锁死时钟并强制 timeline 进度，
再让 Chrome 用 --virtual-time-budget 跑几帧后截图。
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

INJECT = """
<script>
(function(){
  try {
    const q = new URLSearchParams(location.search);
    const S = parseInt(q.get('s') || '0', 10);
    const P = parseFloat(q.get('p') || '1');
    const T = parseFloat(q.get('t') || '0');
    autoPlay = false; paused = false;
    if (q.get('split') === '1') splitMode = true;
    seg = S;
    for (let k = 1; k <= 6; k++) segStart[k] = T - CFG.TIMELINE[k - 1] * P;
    prog = function (n) { return n < S ? 1 : (n === S ? P : 0); };
    const _render = render;
    render = function (dt, now) { clock = T; _render(dt, T); };
    const intro = document.getElementById('intro');
    if (intro) intro.style.display = 'none';   // headless 下 CSS transition 不推进，直接隐藏
  } catch (e) { document.title = 'INJECT_ERROR: ' + e.message; }
})();
</script>
"""

CHROME_CANDIDATES = [
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/Applications/Chromium.app/Contents/MacOS/Chromium',
    shutil.which('google-chrome') or '',
    shutil.which('chromium') or '',
    r'C:\Program Files\Google\Chrome\Application\chrome.exe',
]


def find_chrome(explicit=None):
    if explicit:
        return explicit
    for c in CHROME_CANDIDATES:
        if c and os.path.exists(c):
            return c
    sys.exit('找不到 Chrome，请用 --chrome 指定可执行文件路径')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('src')
    ap.add_argument('out')
    ap.add_argument('--s', default='0', help='当前段号 0-6')
    ap.add_argument('--p', default='1', help='该段进度 0-1')
    ap.add_argument('--t', default='0', help='动画时钟（秒）')
    ap.add_argument('--split', default='0', help='1 = 上下分屏模式')
    ap.add_argument('--size', default='720x1280')
    ap.add_argument('--budget', default='3000', help='virtual-time-budget，毫秒')
    ap.add_argument('--chrome', default=None)
    a = ap.parse_args()

    html = open(a.src, encoding='utf-8').read()
    if '</body>' not in html:
        sys.exit('源文件里没有 </body>')
    html = html.replace('</body>', INJECT + '</body>')

    tmpdir = tempfile.mkdtemp(prefix='cgs-')
    page = os.path.join(tmpdir, 'page.html')
    open(page, 'w', encoding='utf-8').write(html)
    url = 'file://%s?s=%s&p=%s&t=%s&split=%s' % (page, a.s, a.p, a.t, a.split)

    cmd = [
        find_chrome(a.chrome), '--headless=new', '--disable-gpu', '--hide-scrollbars',
        '--window-size=' + a.size, '--screenshot=' + os.path.abspath(a.out),
        '--virtual-time-budget=' + a.budget, url,
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    shutil.rmtree(tmpdir, ignore_errors=True)
    if not os.path.exists(a.out):
        sys.exit('截图失败，检查 Chrome 路径与页面是否有 JS 报错')
    print(a.out)


if __name__ == '__main__':
    main()