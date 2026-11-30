#!/usr/bin/env python3
"""把 CFNext 部署到 Cloudflare Worker。

直接用 Cloudflare REST API，不依赖 npm / wrangler（wrangler 在 CI 里装不上时这条路更稳）。

必需环境变量：
  CLOUDFLARE_API_TOKEN   或 CF_API_TOKEN
  CLOUDFLARE_ACCOUNT_ID 或 CF_ACCOUNT_ID
可选：
  U          面板 / 订阅路径（UUID）。留空则沿用备份值。
  KV_ID      KV 命名空间 ID，默认沿用 cfe 的命名空间。
  EDITION    部署形态："明文版"（默认）/ "小说混淆版"。
             注：仓库内不存在 "CFNext-混淆版.js"，沿用旧 EDITION 会部署失败。
  LOGIN_PATH 面板固定入口，默认 admin（绑定名 L），入口为 /<LOGIN_PATH>。

⚠️ 关键点：ES module 必须用 Content-Type: application/javascript+module，
   否则 Cloudflare 会报 "Cannot use import statement outside a module"。
"""
import json, os, sys, uuid, urllib.request, urllib.error

TOKEN = os.environ.get('CLOUDFLARE_API_TOKEN') or os.environ.get('CF_API_TOKEN')
AID = os.environ.get('CLOUDFLARE_ACCOUNT_ID') or os.environ.get('CF_ACCOUNT_ID')
if not TOKEN or not AID:
    sys.exit('缺少 CLOUDFLARE_API_TOKEN / CLOUDFLARE_ACCOUNT_ID')

SCRIPT = os.environ.get('WORKER_NAME', 'cfe')
KV_ID = os.environ.get('KV_ID', '43c7b97bffcc4e50b33a9f5904783426')
U_VAL = (os.environ.get('U') or 'e4eb2fe7-a883-4aa7-8d71-396c337495ab').strip()
PATH_VAL = (os.environ.get('PATH_VAL') or '/ecaefgzhti').strip()
UUID_VAL = (os.environ.get('UUID_VAL') or U_VAL).strip()
LOGIN_VAL = (os.environ.get('LOGIN_PATH') or 'admin').strip()

EDITION = (os.environ.get('EDITION') or '明文版').strip() or '明文版'
here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src = os.path.join(here, 'CFNext-%s.js' % EDITION)
if not os.path.exists(src):
    sys.exit('找不到源文件: %s' % src)
print('edition: %s' % EDITION)

js = open(src, 'rb').read()
print('source : %s (%d bytes)' % (src, len(js)))
print('worker : %s | account: %s' % (SCRIPT, AID))

# 与原 cfe Worker 保持一致的全部绑定（K + KV + U + UUID + PATH + WS_PATH + 开关）
bindings = [
    {'type': 'kv_namespace', 'name': 'K', 'namespace_id': KV_ID},
    {'type': 'kv_namespace', 'name': 'KV', 'namespace_id': KV_ID},
    {'type': 'plain_text', 'name': 'U', 'text': U_VAL},
    {'type': 'plain_text', 'name': 'UUID', 'text': UUID_VAL},
    {'type': 'plain_text', 'name': 'PATH', 'text': PATH_VAL},
    {'type': 'plain_text', 'name': 'WS_PATH', 'text': PATH_VAL},
    {'type': 'plain_text', 'name': 'ENABLE_TROJAN', 'text': 'true'},
    {'type': 'plain_text', 'name': 'ENABLE_XHTTP', 'text': 'true'},
    {'type': 'plain_text', 'name': 'L', 'text': LOGIN_VAL},
]
print('bindings: %s' % ', '.join(b['name'] for b in bindings))
print('login path: /%s' % LOGIN_VAL)

meta = {
    'main_module': 'worker.js',
    'bindings': bindings,
    'compatibility_date': '2024-09-01',
    'workers_dev': True,
}

boundary = '----cfnext' + uuid.uuid4().hex


def field(name, value, ctype=None, filename=None):
    head = 'Content-Disposition: form-data; name="%s"' % name
    if filename:
        head += '; filename="%s"' % filename
    part = b'--' + boundary.encode() + b'\r\n' + head.encode()
    if ctype:
        part += b'\r\nContent-Type: ' + ctype.encode()
    return part + b'\r\n\r\n' + value + b'\r\n'


payload = b''
payload += field('metadata', json.dumps(meta).encode(), 'application/json')
payload += field('worker.js', js, 'application/javascript+module', 'worker.js')
payload += b'--' + boundary.encode() + b'--\r\n'

url = ('https://api.cloudflare.com/client/v4/accounts/%s/workers/scripts/%s'
       % (AID, SCRIPT))
req = urllib.request.Request(url, data=payload, method='PUT', headers={
    'Authorization': 'Bearer ' + TOKEN,
    'Content-Type': 'multipart/form-data; boundary=' + boundary,
})
try:
    with urllib.request.urlopen(req, timeout=180) as r:
        d = json.loads(r.read().decode())
except urllib.error.HTTPError as e:
    sys.exit('部署失败 HTTP %s\n%s' % (e.code, e.read().decode()[:1200]))

if not d.get('success'):
    sys.exit('部署失败: %s' % json.dumps(d.get('errors'), ensure_ascii=False))

res = d.get('result') or {}
print('部署成功: id=%s modified=%s' % (res.get('id'), res.get('modified_on')))
