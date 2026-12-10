#!/usr/bin/env python3
"""Self-contained initialization, node checks and hourly refresh for Docker."""
import argparse
import concurrent.futures
import copy
import fcntl
import getpass
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid

import apply_config as apply
import jisu

STOP = threading.Event()
ENDPOINTS = [
    'https://sojj98374920ps.oss-ap-northeast-1.aliyuncs.com/serverV2t',
    'https://sourcejs-1318001931.cos.ap-hongkong.myqcloud.com/serverV2t',
    'https://bucket-cjk06p.s3.ap-southeast-1.amazonaws.com/serverV2t',
]


class Probe:
    def __init__(self, root, nodes, dns=None):
        self.root = Path(root)
        self.nodes = nodes
        self.dns = copy.deepcopy(dns)
        self.process = None
        self.directory = None
        self.log = None
        self.ports = {}

    def __enter__(self):
        held = []
        try:
            self.directory = tempfile.TemporaryDirectory(prefix='.probe-', dir=self.root)
            folder = Path(self.directory.name)
            listeners = []
            for index, node in enumerate(self.nodes):
                sock = socket.socket(); sock.bind(('127.0.0.1', 0)); held.append(sock)
                port = sock.getsockname()[1]; self.ports[node['name']] = port
                listeners.append({'name':'probe-'+str(index), 'type':'mixed',
                                  'listen':'127.0.0.1', 'port':port, 'proxy':node['name']})
            config = {'proxies':self.nodes, 'listeners':listeners, 'rules':['MATCH,REJECT'],
                      'log-level':'warning', 'profile':{'store-selected':False}}
            if self.dns:
                config['dns'] = self.dns
                config['dns'].pop('listen', None)
                config['dns']['respect-rules'] = False
                config['dns'].setdefault('proxy-server-nameserver', ['system'])
            path = folder/'config.json'; jisu.json_write(path, config)
            version = subprocess.run(['/mihomo','-v'], capture_output=True, text=True, timeout=10)
            if version.returncode or 'jisu.' not in version.stdout+version.stderr:
                raise jisu.Failure('jisu-core-required')
            args = ['/mihomo','-d',str(folder/'core'),'-f',str(path)]
            checked = subprocess.run(args+['-t'], capture_output=True, timeout=45)
            if checked.returncode:
                jisu.atomic(self.root/'probe-validation.private.log', checked.stdout+checked.stderr)
                raise jisu.Failure('probe-configuration-invalid')
            for sock in held: sock.close()
            self.log = open(folder/'core.log','wb')
            self.process = subprocess.Popen(args, stdout=self.log, stderr=subprocess.STDOUT)
            for _ in range(40):
                if self.process.poll() is not None: break
                try:
                    with socket.create_connection(('127.0.0.1',next(iter(self.ports.values()))),timeout=.2):
                        return self
                except OSError: time.sleep(.2)
            raise jisu.Failure('probe-not-ready')
        except BaseException:
            self.__exit__(None,None,None)
            raise
        finally:
            for sock in held: sock.close()

    def test(self, node, round_):
        result = {'node':node['name'], 'round':round_, 'ok':False, 'checkedAt':jisu.utc()}
        for url in ('https://cp.cloudflare.com/generate_204','https://www.gstatic.com/generate_204'):
            if STOP.is_set(): break
            try:
                response = subprocess.run(['curl','-q','--proxy','http://127.0.0.1:'+str(self.ports[node['name']]),
                    '--noproxy','','--silent','--show-error','--fail','--proto','=https',
                    '--connect-timeout','4','--max-time','10','--output','/dev/null',
                    '--write-out','%{http_code}|%{time_total}',url],capture_output=True,text=True,timeout=13)
                parts = response.stdout.strip().split('|')
                if response.returncode == 0 and len(parts)==2 and parts[0]=='204':
                    result.update(ok=True,milliseconds=round(float(parts[1])*1000),endpoint=url)
                    break
            except subprocess.TimeoutExpired: pass
        return result

    def __exit__(self, *_):
        try:
            if self.process and self.process.poll() is None:
                self.process.terminate()
                try: self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.process.kill(); self.process.wait(timeout=5)
        finally:
            if self.log: self.log.close()
            if self.directory: self.directory.cleanup()


def seed_config():
    username = os.environ.get('PROXY_USERNAME','proxy')
    password = os.environ.get('PROXY_PASSWORD','')
    secret = os.environ.get('CONTROLLER_SECRET','')
    if not username or not password or not secret or ':' in username or any(c in username+password for c in '\r\n'):
        raise jisu.Failure('proxy-credentials-not-configured')
    rules = ['IP-CIDR,'+cidr+',DIRECT,no-resolve' for cidr in
             ['127.0.0.0/8','10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','169.254.0.0/16','100.64.0.0/10']]
    rules += ['IP-CIDR6,'+cidr+',DIRECT,no-resolve' for cidr in ['::1/128','fc00::/7','fe80::/10']]
    return {'mixed-port':14869,'allow-lan':True,'bind-address':'*',
            'external-controller':'0.0.0.0:14870','external-controller-cors':{'allow-origins':['*'],'allow-private-network':True},'secret':secret,'authentication':[username+':'+password],
            'mode':'rule','log-level':'info','profile':{'store-selected':True},
            'dns':{'enable':True,'nameserver':['https://doh.pub/dns-query','https://dns.alidns.com/dns-query'],
                   'proxy-server-nameserver':['system']},
            'proxies':[], 'proxy-groups':[{'name':'PROXY','type':'select','proxies':['♻️自动选择']}],
            'rules':rules+['MATCH,PROXY']}


def read_account(path):
    try:
        account = json.loads(path.read_bytes())
    except (OSError,ValueError):
        raise jisu.Failure('account-file-unavailable-or-invalid') from None
    if not isinstance(account,dict):raise jisu.Failure('account-file-unavailable-or-invalid')
    if any(not isinstance(account.get(k),str) or not account[k].strip() for k in ('account','password')):
        raise jisu.Failure('account-and-password-required')
    return account


def configure_account(path, from_stdin=False, prompt=False):
    if not from_stdin and not prompt:
        return
    try:
        value = json.load(sys.stdin) if from_stdin else {
            'account':input('极速账号（邮箱）: ').strip(), 'password':getpass.getpass('极速密码: ')}
        if any(not isinstance(value.get(k),str) or not value[k].strip() for k in ('account','password')):
            raise ValueError()
    except (ValueError,EOFError,AttributeError):
        raise jisu.Failure('invalid-account-input') from None
    value = {'account':value['account'],'password':value['password']}
    if path.exists():
        old = read_account(path)
        value['machinecode'] = old.get('machinecode',uuid.uuid4().hex)
    else: value['machinecode'] = uuid.uuid4().hex
    jisu.json_write(path,value)


def prepare_geodata(folder, template, probe, nodes, observations):
    if not any(rule.startswith('GEOIP,') for rule in template.get('rules', [])):
        return
    mode=bool(template.get('geodata-mode'))
    key='geoip' if mode else 'mmdb'
    filename='GeoIP.dat' if mode else 'geoip.metadb'
    default='https://github.com/MetaCubeX/meta-rules-dat/releases/download/latest/'+('geoip.dat' if mode else 'geoip.metadb')
    url=(template.get('geox-url') or {}).get(key,default)
    if not url.startswith('https://'):raise jisu.Failure('geodata-requires-https')
    speed={x['node']:x.get('milliseconds',999999) for x in observations if x['ok']}
    print(json.dumps({'stage':'geodata-download','route':'tested-node'}),flush=True)
    fd,name=tempfile.mkstemp(prefix='.geodata-',dir=folder);os.close(fd)
    path=Path(name)
    try:
        # Bootstrap through an already tested exit rather than the unconfigured live core.
        for node in sorted(nodes,key=lambda n:speed[n['name']])[:3]:
            if STOP.is_set():raise jisu.Failure('refresh-interrupted')
            try:
                result=subprocess.run(['curl','-q','--proxy','http://127.0.0.1:'+str(probe.ports[node['name']]),
                    '--noproxy','','--proto','=https','--proto-redir','=https','--location','--fail',
                    '--silent','--show-error','--connect-timeout','8','--max-time','180',
                    '--max-filesize','67108864','--output',str(path),url],capture_output=True,timeout=185)
                if result.returncode==0 and path.stat().st_size>0:
                    jisu.atomic(Path(folder)/filename,path.read_bytes(),0o644)
                    return
            except subprocess.TimeoutExpired:pass
        raise jisu.Failure('geodata-download-failed')
    finally:path.unlink(missing_ok=True)


def make_candidate(root, template, account=None, subscription_url=None, config_dir=None):
    bootstrap=not template.get('proxies')
    if subscription_url:
        document=apply.parse_config(jisu.download(subscription_url))
        if any(document.get(k) for k in ('proxy-providers','rule-providers','sub-rules')):
            raise jisu.Failure('static-clash-subscription-required')
        raw=document.get('proxies')
        if not isinstance(raw,list) or not raw:raise jisu.Failure('subscription-has-no-nodes')
        # Import subscription policy only on first installation; preserve local policy later.
        if not template.get('proxies'):
            template=apply.merge_subscription(template,document)
    else:
        provider = jisu.Provider({'endpoints':ENDPOINTS,'allowHttpApi':True,
                                  'device':{'machinecode':account['machinecode']}})
        raw = provider.fetch({'email':account['account'],'password':account['password']})
    nodes = jisu.normalize(raw)
    metadata = {jisu.node_name(n):jisu.region(n) for n in raw}
    if bootstrap and any(rule.startswith('GEOIP,') for rule in template.get('rules', [])):
        # These checks only choose a bootstrap download route; every node is retained.
        with Probe(root,nodes,template.get('dns')) as probe:
            with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
                observations=list(pool.map(lambda n:probe.test(n,1),nodes))
            ready={x['node'] for x in observations if x['ok']}
            if not ready:raise jisu.Failure('geodata-bootstrap-no-working-route')
            prepare_geodata(Path(config_dir) if config_dir else Path(root).parent,template,probe,
                            [n for n in nodes if n['name'] in ready],observations)
    if STOP.is_set():raise jisu.Failure('refresh-interrupted')
    subscription=jisu.build(template,nodes,metadata)
    counts={}
    for node in nodes:
        label=metadata[node['name']];counts[label]=counts.get(label,0)+1
    return subscription,{'nodes':len(nodes),'excluded':[], 'filtering':False,'regionCounts':counts,
                         'groupingBasis':'provider-labels','testMethod':'core-url-test',
                         'source':'subscription' if subscription_url else 'jisu-account'}


def refresh(config, state, initialize=False, dry_run=False):
    config = Path(config); state=Path(state);state.mkdir(mode=0o700,parents=True,exist_ok=True)
    with open(state/'refresh.lock','a') as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: return {'status':'busy'}
        subscription_url=os.environ.get('SUBSCRIPTION_URL','').strip()
        account=None
        if not subscription_url:
            account=read_account(config.parent/'account.private.json')
            if not account.get('machinecode'):
                account['machinecode']=uuid.uuid4().hex;jisu.json_write(config.parent/'account.private.json',account)
        updater=apply.Updater(config,state/'apply')
        fresh=not config.exists()
        if fresh and not initialize: raise jisu.Failure('configuration-not-initialized')
        if not fresh and initialize: return {'status':'existing-config-preserved'}
        if not fresh and updater.pending.exists():
            if dry_run: raise jisu.Failure('pending-recovery-required')
            updater.recover()
        original=config.read_bytes() if not fresh else None
        template=apply.parse_config(original) if original is not None else seed_config()
        subscription,summary=make_candidate(state,template,account,subscription_url,config.parent)
        if fresh:
            if not subscription_url and '美国' in summary['regionCounts']:
                template['rules'][-1:-1]=['DOMAIN-SUFFIX,'+domain+',美国' for domain in
                    ['googleapis.com','googleusercontent.com','accounts.google.com','antigravity.google','antigravity.google.com']]
                subscription['rules']=template['rules']
            candidate=apply.merge_subscription(template,subscription)
            stage=config.parent/'.initial-candidate.yaml'
            try:
                jisu.json_write(stage,candidate);updater.validate(stage)
                if not dry_run: jisu.atomic(config,stage.read_bytes())
            finally: stage.unlink(missing_ok=True)
            return {'status':'validated' if dry_run else 'initialized',**summary}
        if config.read_bytes()!=original: raise jisu.Failure('config-changed-during-node-tests')
        result=updater.run(subscription,dry_run)
        return {**result,**summary}


def execute(args):
    try:
        result=refresh(args.config,args.state,args.command=='init',args.dry_run)
    except Exception as error:
        result={'status':'failed','error':str(error) if isinstance(error,(jisu.Failure,apply.UpdateError))
                else 'internal-'+type(error).__name__}
    result['checkedAt']=jisu.utc()
    if result['status']!='busy': jisu.json_write(Path(args.state)/('dry-run-status.json' if args.dry_run else 'status.json'),result)
    print(json.dumps(result,ensure_ascii=False),flush=True)
    return result


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['init','refresh','watch','check','ports'])
    parser.add_argument('--config',default='/config/config.yaml');parser.add_argument('--state',default='/config/update-state')
    parser.add_argument('--account-stdin',action='store_true');parser.add_argument('--prompt-account',action='store_true')
    parser.add_argument('--dry-run',action='store_true');args=parser.parse_args()
    Path(args.state).mkdir(mode=0o700,parents=True,exist_ok=True)
    if args.command!='init' and (args.account_stdin or args.prompt_account):parser.error('account input requires init')
    if args.command=='init':configure_account(Path(args.config).parent/'account.private.json',args.account_stdin,args.prompt_account)
    if args.command=='ports':
        config=apply.parse_config(Path(args.config).read_bytes())
        api_port=int(apply.controller_url(config).rsplit(':',1)[1])
        print(str(int(config['mixed-port']))+' '+str(api_port));return 0
    if args.command=='check':
        config=apply.parse_config(Path(args.config).read_bytes());updater=apply.Updater(args.config,Path(args.state)/'apply')
        if not updater.healthy(config):raise jisu.Failure('proxy-https-check-failed')
        version=updater.api(config,'/version');print(json.dumps({'status':'healthy','core':version}));return 0
    if args.command!='watch':return 1 if execute(args)['status']=='failed' else 0
    signal.signal(signal.SIGTERM,lambda *_:STOP.set());signal.signal(signal.SIGINT,lambda *_:STOP.set())
    while not STOP.is_set():
        # Reuse the last successful check time across worker restarts.
        delay=0
        try:
            status=json.loads((Path(args.state)/'status.json').read_text())
            if status['status'] in ('initialized','updated','unchanged','validated'):
                import datetime
                checked=datetime.datetime.fromisoformat(status['checkedAt']).timestamp()
                delay=max(0,checked+3600-time.time())
        except (OSError,ValueError,KeyError): pass
        if STOP.wait(delay):break
        execute(args)
        if STOP.wait(3600):break
    return 0


if __name__=='__main__':
    try: raise SystemExit(main())
    except (jisu.Failure,apply.UpdateError) as error:
        print(json.dumps({'status':'failed','error':str(error)}),flush=True);raise SystemExit(1)
