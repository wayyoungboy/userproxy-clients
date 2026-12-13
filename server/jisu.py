"""APK transport, exact node fields and regional grouping, independently maintained here."""
import copy
import datetime as dt
import json
import os
from pathlib import Path
import re
import tempfile
import time
import urllib.parse
import urllib.request
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.backends import default_backend

class Failure(Exception):
    pass


def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def atomic(path, raw, mode=0o600, gid=None):
    path = Path(path)
    fd, name = tempfile.mkstemp(prefix='.jisu-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            os.fchmod(f.fileno(), mode)
            if gid is not None:
                os.fchown(f.fileno(), 0, gid)
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
        fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def json_write(path, obj):
    atomic(path, json.dumps(obj, ensure_ascii=False, indent=2).encode())


class HTTPSOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme != 'https':
            raise Failure('insecure-redirect')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), HTTPSOnly())


def download(url, maximum=8*1024*1024):
    if urllib.parse.urlsplit(url).scheme != 'https':
        raise Failure('https-required')
    with opener().open(urllib.request.Request(url, headers={'User-Agent': 'clash.meta'}), timeout=25) as r:
        raw = r.read(maximum+1)
    if not raw or len(raw) > maximum:
        raise Failure('invalid-download-size')
    return raw


class Provider:
    def __init__(self, config):
        self.config = config
        self.key = bytes.fromhex('235d722c552552393452393a4d69696300000000000000000000000000000000')
        self.iv = bytes.fromhex('21424a687d6425254a4e3744693a377e')

    def encrypt(self, raw):
        p = padding.PKCS7(128).padder()
        raw = p.update(raw) + p.finalize()
        c = Cipher(algorithms.AES(self.key), modes.CBC(self.iv), backend=default_backend()).encryptor()
        return c.update(raw) + c.finalize()

    def decode(self, raw):
        try:
            return json.loads(raw)
        except (UnicodeDecodeError, ValueError):
            c = Cipher(algorithms.AES(self.key), modes.CBC(self.iv), backend=default_backend()).decryptor()
            raw = c.update(raw) + c.finalize()
            p = padding.PKCS7(128).unpadder()
            return json.loads(p.update(raw) + p.finalize())

    def request(self, host, path, data=None, token=None):
        scheme = urllib.parse.urlsplit(host).scheme
        if scheme != 'https' and not (scheme == 'http' and self.config.get('allowHttpApi')
                                      and host in getattr(self, 'discovered_hosts', set())):
            raise Failure('provider-https-required')
        c = self.config
        headers = {'User-Agent': 'jisu-android/2.1.5', 'terminal': 'Android',
                   'timestamp': str(int(time.time()*1000)), 'channelcode': '111111',
                   'versioncode': '29', 'platform': '49552daa7f67', 'lang': 'zh',
                   'bundleid': 'com.jsxzlive.nova.tool', 'osversion': 'Android 13', 'brand': 'Google', 'model': 'Pixel 7',
                   'screen': '1080*2400', 'machinecode': c['device']['machinecode']}
        if token:
            headers['authorization'] = token
        raw = self.encrypt(urllib.parse.urlencode(data).encode()) if data else b''
        if raw:
            headers['Content-Type'] = 'application/octet-stream'
        with opener().open(urllib.request.Request(host+path, data=raw, headers=headers, method='POST'), timeout=20) as r:
            raw = r.read(8*1024*1024+1)
        if len(raw) > 8*1024*1024:
            raise Failure('provider-response-too-large')
        return self.decode(raw)

    def fetch(self, account):
        hosts = None
        for endpoint in self.config['endpoints']:
            try:
                x = self.decode(download(endpoint))
                hosts = x['data']['apiServers2']
                if hosts:
                    break
            except Exception:
                pass
        if not hosts:
            raise Failure('provider-discovery-failed')
        self.discovered_hosts = set(hosts)
        host = None
        for candidate in hosts[:6]:
            try:
                x = self.request(candidate, '/api/v2/base/config')
                if x.get('ret') == 1:
                    host = candidate
                    break
            except Exception:
                pass
        if not host:
            raise Failure('provider-api-unavailable')
        # One authentication attempt per run: no retries with a rejected password.
        login = self.request(host, '/api/v2/user/passport/loginByAccount',
                             {'account': account['email'], 'password': account['password']})
        token = (login.get('data') or {}).get('token')
        if login.get('ret') != 1 or not isinstance(token, str) or not token:
            raise Failure('provider-login-rejected')
        try:
            x = self.request(host, '/api/v2/hall/servers', {'route': 0}, token)
            if x.get('ret') != 1 or not isinstance(x.get('data', {}).get('nodes'), list):
                raise Failure('provider-node-response-invalid')
            return x['data']['nodes']
        finally:
            try:
                self.request(host, '/api/v2/user/passport/logout', token=token)
            except Exception:
                pass  # Token stays memory-only, never journalled or persisted.


BUILTINS = {"DIRECT", "REJECT", "REJECT-DROP", "PASS", "COMPATIBLE", "GLOBAL"}

REGIONS = {'ae': '阿联酋',
 'ar': '阿根廷',
 'at': '奥地利',
 'au': '澳大利亚',
 'bd': '孟加拉国',
 'be': '比利时',
 'bg': '保加利亚',
 'br': '巴西',
 'ca': '加拿大',
 'ch': '瑞士',
 'ci': '科特迪瓦',
 'cl': '智利',
 'cn': '中国',
 'co': '哥伦比亚',
 'cz': '捷克',
 'de': '德国',
 'dk': '丹麦',
 'es': '西班牙',
 'fi': '芬兰',
 'fr': '法国',
 'gb': '英国',
 'gr': '希腊',
 'hk': '香港',
 'hu': '匈牙利',
 'id': '印度尼西亚',
 'ie': '爱尔兰',
 'il': '以色列',
 'in': '印度',
 'iq': '伊拉克',
 'it': '意大利',
 'jp': '日本',
 'kh': '柬埔寨',
 'kr': '韩国',
 'kz': '哈萨克斯坦',
 'lt': '立陶宛',
 'ma': '摩洛哥',
 'mo': '澳门',
 'mx': '墨西哥',
 'my': '马来西亚',
 'ng': '尼日利亚',
 'nl': '荷兰',
 'no': '挪威',
 'np': '尼泊尔',
 'nz': '新西兰',
 'pe': '秘鲁',
 'ph': '菲律宾',
 'pk': '巴基斯坦',
 'pl': '波兰',
 'pt': '葡萄牙',
 'qa': '卡塔尔',
 'ro': '罗马尼亚',
 'rs': '塞尔维亚',
 'ru': '俄罗斯',
 'sa': '沙特阿拉伯',
 'se': '瑞典',
 'sg': '新加坡',
 'th': '泰国',
 'tr': '土耳其',
 'tw': '台湾',
 'ua': '乌克兰',
 'us': '美国',
 'vn': '越南',
 'za': '南非'}



def node_name(raw):
    name = raw.get('name')
    if not isinstance(name, str) or not name.strip() or name in BUILTINS:
        raise Failure('invalid-node-name')
    if type(raw.get('node_class')) is int:
        name += '_' + str(raw['node_class'])
    return name


def normalize(nodes):
    def clean(value):
        if isinstance(value, str):
            return value.replace('\\/', '/')
        if isinstance(value, dict):
            return {k: clean(v) for k, v in value.items() if v is not None}
        if isinstance(value, list):
            return [clean(v) for v in value]
        return value
    result, seen = [], set()
    for raw in nodes:
        node = clean(copy.deepcopy(raw))
        for key in ('id','available','node_status','delay','name_en','nation','labels','filters','icon','node_class'):
            node.pop(key,None)
        node['name'] = node_name(raw)
        protocol = node.get('type')
        if (node['name'] in seen or not isinstance(protocol,str) or not protocol or
                not isinstance(node.get('server'), str) or not node['server'] or
                type(node.get('port')) is not int or not 1 <= node['port'] <= 65535 or
                (protocol in ('vless','anytls') and not node.get('uuid' if protocol=='vless' else 'password'))):
            raise Failure('invalid-or-duplicate-node')
        if 'version' in node and (type(node['version']) is not int or node['version'] not in (0, 255)):
            raise Failure('invalid-vless-version')
        if 'uid' in node and (type(node['uid']) is not int or not 0 <= node['uid'] <= 2**64-1):
            raise Failure('invalid-node-uid')
        if node.get('version') == 255 and not node.get('uid'):
            raise Failure('vless-255-uid-required')
        seen.add(node['name'])
        result.append(node)
    if not 1 <= len(result) <= 1500:
        raise Failure('invalid-node-count')
    return result


def region(raw):
    code = str(raw.get('nation', '')).lower()
    name = raw.get('name', '')
    for label in ('香港', '台湾', '澳门'):
        if name.startswith(label):
            return label
    if code in REGIONS:
        return REGIONS[code]
    for label in sorted(set(REGIONS.values()), key=len, reverse=True):
        if name.startswith(label):
            return label
    code = re.split(r'[-_ ]', name, maxsplit=1)[0].lower()
    return REGIONS.get(code, '其他地区')


def build(template, accepted, metadata):
    if not accepted:
        raise Failure('all-nodes-failed-keep-previous')
    groups = copy.deepcopy(template.get('proxy-groups', []))
    names = [n['name'] for n in accepted]
    pools = {}
    for name in names:
        pools.setdefault(metadata[name], []).append(name)
    by_name = {g['name']: g for g in groups}
    if len(by_name) != len(groups) or set(by_name) & set(names):
        raise Failure('duplicate-group-or-node-name')
    auto = '♻️自动选择'
    if auto not in by_name:
        group = {'name': auto, 'type': 'url-test', 'url': 'https://cp.cloudflare.com/generate_204',
                 'interval': 600, 'tolerance': 50, 'lazy': True, 'proxies': names[:]}
        groups.append(group); by_name[auto] = group
    for label in pools:
        if label not in by_name:
            group = {'name': label, 'type': 'select', 'proxies': pools[label]}
            groups.append(group); by_name[label] = group
    known = set(names) | set(by_name) | BUILTINS
    region_names = set(REGIONS.values()) | {'其他地区'}
    for group in groups:
        name = group['name']
        label = '美国' if name == 'US' else name
        if label in pools or label in region_names:
            group['type'] = 'select'
            group['proxies'] = pools.get(label, ['REJECT'])[:]
            for key in ('url', 'interval', 'tolerance', 'lazy'):
                group.pop(key, None)
        elif name == auto:
            group['proxies'] = names[:]
            group.update(type='url-test', url='https://cp.cloudflare.com/generate_204', interval=600, tolerance=50, lazy=True)
        elif name in ('新增节点自动选择', 'PROXY-url-test'):
            group['type'] = 'select'
            group['proxies'] = [auto] + names[:]
            for key in ('url', 'interval', 'tolerance', 'lazy'):
                group.pop(key, None)
        else:
            group['proxies'] = [n for n in group.get('proxies', []) if n in known and n != name]
            if not group['proxies']:
                group['proxies'] = [auto]
        if name in group['proxies']:
            raise Failure('self-referencing-group')
    for name in ('PROXY', '节点选择', '🔰 节点选择'):
        top = by_name.get(name)
        if top:
            for label in pools:
                if label not in top['proxies']:
                    top['proxies'].append(label)
    # The download contains subscription data only, never local API/proxy passwords.
    out = {'proxies': accepted, 'proxy-groups': groups, 'rules': copy.deepcopy(template['rules'])}
    if template.get('dns'):
        out['dns'] = copy.deepcopy(template['dns'])
        out['dns'].setdefault('proxy-server-nameserver', ['system'])
    return out


