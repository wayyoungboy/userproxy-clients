import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import jisu as p
import manage
import apply_config as u


def node(name='美国-D01', **changes):
    value = {'name': name, 'type': 'vless', 'server': 'example.test', 'port': 443,
             'uuid': '00000000-0000-4000-8000-000000000001', 'version': 255,
             'uid': 2**64-1, 'reality-opts': {'short-id': '0123456789123e45'}, 'node_class': 1, 'nation': 'us'}
    value.update(changes)
    return value


def config():
    return {'mixed-port': 12345, 'secret': 'private-api-key', 'authentication': ['user:private-password'],
            'proxies': [{'name':'old', 'type':'direct'}],
            'proxy-groups': [{'name':'🔰 节点选择','type':'select','proxies':['美国','香港','ChatGPT']},
                             {'name':'美国','type':'select','proxies':['old']},
                             {'name':'香港','type':'select','proxies':['old']},
                             {'name':'ChatGPT','type':'select','proxies':['美国']}],
            'rules':['DOMAIN-SUFFIX,example.com,ChatGPT', 'MATCH,🔰 节点选择']}


class SubscriptionTests(unittest.TestCase):
    def test_wire_fields_keep_uint64_precision_and_disabled_nodes_are_tested(self):
        result = p.normalize([node(available=False, **{'reality-opts': {'short-id': 'ab\\/cd'}})])
        self.assertEqual(result[0]['uid'], 2**64-1)
        self.assertEqual(result[0]['version'], 255)
        self.assertEqual(result[0]['name'], '美国-D01_1')
        self.assertEqual(result[0]['reality-opts']['short-id'], 'ab/cd')
        self.assertEqual(json.loads(json.dumps(result))[0]['uid'], 2**64-1)
        standard = node(name='US-custom', version=0, uid=0)
        self.assertEqual(p.normalize([standard])[0]['version'], 0)
        anytls = node(name='香港', type='anytls', password='test', uid=123)
        anytls.pop('version')
        self.assertEqual(p.normalize([anytls])[0]['uid'], 123)

    def test_bad_uid_or_version_is_rejected(self):
        for value in [True, 1.25, -1, 2**64, '123']:
            with self.subTest(uid=value), self.assertRaises(p.Failure):
                p.normalize([node(uid=value)])
        with self.assertRaises(p.Failure): p.normalize([node(uid=0)])
        with self.assertRaises(p.Failure): p.normalize([node(version=1)])
        with self.assertRaises(p.Failure): p.normalize([node(), node()])

    def test_empty_source_is_rejected_without_erasing_configuration(self):
        with self.assertRaises(p.Failure):p.normalize([])
        with self.assertRaises(p.Failure):p.build(config(),[],{})

    def test_region_groups_keep_business_rules_and_exclude_host_secrets(self):
        before = config(); original = copy.deepcopy(before)
        nodes = p.normalize([node(), node(name='日本-A01', nation='jp')])
        out = p.build(before, nodes, {nodes[0]['name']:'美国', nodes[1]['name']:'日本'})
        groups = {g['name']:g for g in out['proxy-groups']}
        self.assertEqual(groups['美国']['proxies'], [nodes[0]['name']])
        self.assertEqual(groups['日本']['proxies'], [nodes[1]['name']])
        self.assertEqual(groups['香港']['proxies'], ['REJECT'])
        self.assertEqual(groups['ChatGPT'], original['proxy-groups'][-1])
        self.assertEqual(out['rules'], original['rules'])
        self.assertNotIn('secret', out); self.assertNotIn('authentication', out)
        self.assertEqual(before, original)
        legacy=copy.deepcopy(before);legacy['proxy-groups'].append({'name':'US','type':'select','proxies':['old']})
        legacy_out=p.build(legacy,nodes,{nodes[0]['name']:'美国',nodes[1]['name']:'日本'})
        self.assertEqual(next(g for g in legacy_out['proxy-groups'] if g['name']=='US')['proxies'],[nodes[0]['name']])
        merged = u.merge_subscription(before, out)
        self.assertEqual(merged['secret'], before['secret'])
        self.assertEqual(merged['mixed-port'], before['mixed-port'])
        self.assertEqual(merged['authentication'], before['authentication'])
        self.assertEqual(json.loads(json.dumps(merged))['proxies'][0]['reality-opts']['short-id'], '0123456789123e45')
        self.assertEqual(p.region({'name':'US-Reality-Proxy'}), '美国')
        self.assertEqual(p.region({'name':'台湾-A01', 'nation':'cn'}), '台湾')
        self.assertEqual(p.region({'name':'香港-A01', 'nation':'cn'}), '香港')

    def test_empty_region_selection_does_not_block_healthy_updates(self):
        current=config();current['proxy-groups'][2]['proxies']=['REJECT']
        updater=u.Updater('/unused/config','/unused/state');updater.allow_selected_route_fallback=True
        runtime={'selections':{'香港':'old','美国':'old'},'mode':'rule'}
        target=updater.target_runtime(current,runtime)
        self.assertEqual(target['selections']['香港'],'REJECT')
        self.assertEqual(target['selections']['美国'],'old')
        self.assertEqual(runtime['selections']['香港'],'old')

    def test_auto_groups_are_not_restored_as_fixed_selections(self):
        current=config();current['proxy-groups'][1]['type']='url-test'
        updater=u.Updater('/unused/config','/unused/state')
        runtime={'selections':{'美国':'old','🔰 节点选择':'美国'},'mode':'rule'}
        target=updater.target_runtime(current,runtime)
        self.assertNotIn('美国',target['selections'])
        proxies={'美国':{'now':'old','all':['old'],'fixed':'old'},'🔰 节点选择':{'now':'美国','all':['美国']}}
        deleted=[]
        def api(config,path,method='GET',body=None):
            if path=='/proxies':return {'proxies':proxies}
            if method=='DELETE':deleted.append(path);proxies['美国']['fixed']=''
            return {}
        with patch.object(updater,'api',side_effect=api):updater.restore_runtime(current,target)
        self.assertEqual(len(deleted),1);self.assertFalse(proxies['美国']['fixed'])

    def test_nodes_are_retained_without_connectivity_filtering(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);config_file=root/'config.yaml';original=json.dumps(config()).encode();config_file.write_bytes(original)
            p.json_write(root/'account.private.json',{'account':'test@example.test','password':'test','machinecode':'test-device'})
            raw=[node(available=False),node(name='日本-A01',nation='jp')]
            with patch.object(p.Provider,'fetch',return_value=raw), patch.object(manage,'Probe',side_effect=AssertionError('must not prefilter')), patch.object(u.Updater,'run',return_value={'status':'updated'}) as apply:
                result=manage.refresh(config_file,root/'state')
            self.assertEqual(result['nodes'],2);self.assertFalse(result['filtering']);self.assertEqual(result['excluded'],[])
            subscription=apply.call_args.args[0]
            self.assertEqual(len(subscription['proxies']),2)
            for region_name in ['美国', '日本', '香港']:
                g = next(item for item in subscription['proxy-groups'] if item['name'] == region_name)
                self.assertEqual(g['type'], 'select')
                self.assertTrue(all(k not in g for k in ('url', 'interval', 'tolerance', 'lazy')))
            self.assertEqual(config_file.read_bytes(),original)

    def test_subscription_source_needs_no_account_and_keeps_standard_protocol_fields(self):
        class GoodProbe:
            def __init__(self,*args):pass
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def test(self,node,round_):return {'node':node['name'],'ok':True,'round':round_}
        with tempfile.TemporaryDirectory() as directory:
            core=p.normalize([node()])[0]
            ordinary={'name':'香港-普通节点','type':'ss','server':'example.test','port':443,
                      'cipher':'aes-128-gcm','password':'test','udp':True,'plugin-opts':{'mode':'websocket'}}
            doc={'proxies':[core,ordinary],'proxy-groups':[{'name':'订阅业务','type':'select','proxies':[core['name'],ordinary['name']]}],
                 'rules':['MATCH,订阅业务'],'mixed-port':9,'secret':'foreign-secret','authentication':['foreign:password']}
            with patch.dict('os.environ',{'PROXY_PASSWORD':'local-password','CONTROLLER_SECRET':'local-secret'}), patch.object(p,'download',return_value=json.dumps(doc).encode()), patch.object(p.Provider,'fetch',side_effect=AssertionError('should not log in')), patch.object(manage,'Probe',GoodProbe):
                template=manage.seed_config()
                subscription,summary=manage.make_candidate(Path(directory),template,None,'https://example.test/private-feed')
                merged=u.merge_subscription(template,subscription)
            self.assertEqual(summary['source'],'subscription')
            self.assertEqual(summary['nodes'],2)
            self.assertEqual(merged['secret'],'local-secret')
            self.assertEqual(merged['mixed-port'],14869)
            self.assertIn('MATCH,订阅业务',merged['rules'])
            self.assertEqual(next(n for n in merged['proxies'] if n['type']=='ss'),ordinary)
            self.assertEqual(next(n for n in merged['proxies'] if n['type']=='vless')['uid'],2**64-1)

    def test_geoip_bootstrap_uses_tested_exit_and_preserves_file_on_download_failure(self):
        import subprocess
        class ReadyProbe:ports={'美国-D01_1':12345}
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);path=root/'geoip.metadb';path.write_bytes(b'previous-db')
            template={'rules':['GEOIP,CN,DIRECT']};nodes=p.normalize([node()]);observations=[{'node':nodes[0]['name'],'ok':True,'milliseconds':20}]
            def download(args,**kwargs):
                self.assertEqual(args[args.index('--proxy')+1],'http://127.0.0.1:12345')
                Path(args[args.index('--output')+1]).write_bytes(b'completed-download')
                return subprocess.CompletedProcess(args,0,b'',b'')
            with patch.object(manage.subprocess,'run',side_effect=download):manage.prepare_geodata(root,template,ReadyProbe(),nodes,observations)
            self.assertEqual(path.read_bytes(),b'completed-download')
            with patch.object(manage.subprocess,'run',return_value=subprocess.CompletedProcess([],22,b'',b'')):
                with self.assertRaisesRegex(p.Failure,'geodata-download-failed'):manage.prepare_geodata(root,template,ReadyProbe(),nodes,observations)
            self.assertEqual(path.read_bytes(),b'completed-download')
            self.assertFalse(list(root.glob('.geodata-*')))

    def test_watch_honors_persisted_schedule_and_stops_cleanly(self):
        import datetime
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);checked=datetime.datetime.now(datetime.timezone.utc)-datetime.timedelta(seconds=1800)
            p.json_write(root/'status.json',{'status':'initialized','checkedAt':checked.isoformat()})
            with patch('sys.argv',['manage.py','watch','--state',str(root)]), patch.object(manage,'execute') as run, patch.object(manage.STOP,'is_set',return_value=False), patch.object(manage.STOP,'wait',side_effect=[False,True]) as wait, patch.object(manage.signal,'signal'):
                self.assertEqual(manage.main(),0)
                run.assert_called_once()
                self.assertGreater(wait.call_args_list[0].args[0],1700)
                self.assertLess(wait.call_args_list[0].args[0],1900)
                self.assertEqual(wait.call_args_list[-1].args[0],3600)

    def test_fresh_initialization_and_existing_config_guard(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);path=root/'config.yaml'
            p.json_write(root/'account.private.json',{'account':'test@example.test','password':'test','machinecode':'test-device'})
            nodes=p.normalize([node()]);subscription={'proxies':nodes,'proxy-groups':[{'name':'美国','type':'select','proxies':[nodes[0]['name']]},{'name':'PROXY','type':'select','proxies':['美国']}],'rules':['MATCH,PROXY']}
            with patch.dict('os.environ',{'PROXY_PASSWORD':'test-password','CONTROLLER_SECRET':'test-secret'}), patch.object(manage,'make_candidate',return_value=(subscription,{'regionCounts':{'美国':1}})), patch.object(u.Updater,'validate'):
                result=manage.refresh(path,root/'state',initialize=True)
                self.assertEqual(result['status'],'initialized')
                saved=json.loads(path.read_bytes());self.assertEqual(saved['proxies'][0]['uid'],2**64-1)
                self.assertEqual(path.stat().st_mode & 0o777,0o600)
                original=path.read_bytes()
                with patch.object(manage,'make_candidate',side_effect=AssertionError('should not fetch')):
                    self.assertEqual(manage.refresh(path,root/'state',initialize=True)['status'],'existing-config-preserved')
                self.assertEqual(original,path.read_bytes())

    def test_repair_unhealthy_current_and_rollback_failed_new_exit(self):
        for new_works in (True, False):
            with self.subTest(new_works=new_works), tempfile.TemporaryDirectory() as directory:
                root=Path(directory);path=root/'config.yaml';original=json.dumps(config()).encode();path.write_bytes(original)
                new=config();new['proxies']=[{'name':'new','type':'direct'}]
                for g in new['proxy-groups']:
                    g['proxies']=['new' if x=='old' else x for x in g['proxies']]
                updater=u.Updater(path,root/'state');updater.allow_selected_route_fallback=True
                runtime={'selections':{'美国':'old'},'mode':'rule'}
                with patch.object(updater,'snapshot',return_value=runtime), patch.object(updater,'validate'), patch.object(updater,'reload'), patch.object(updater,'restore_runtime'), patch.object(updater,'healthy',return_value=new_works) as health:
                    if new_works:
                        self.assertEqual(updater.run(new)['status'],'updated')
                        self.assertEqual(u.parse_config(path.read_bytes())['proxies'][0]['name'],'new')
                    else:
                        with self.assertRaisesRegex(u.UpdateError,'rolled-back'): updater.run(new)
                        self.assertEqual(path.read_bytes(),original)
                    self.assertEqual(health.call_count,1)
                    self.assertFalse(updater.pending.exists())


    def test_build_limits_url_test_groups_to_single_lazy_auto_group(self):
        template = config()
        template['proxy-groups'] = [
            {'name': 'PROXY', 'type': 'select', 'proxies': ['♻️自动选择', '新增节点自动选择', 'PROXY-url-test', '美国', '香港']},
            {'name': '♻️自动选择', 'type': 'url-test', 'url': 'http://example.com', 'interval': 300, 'proxies': ['old']},
            {'name': '新增节点自动选择', 'type': 'url-test', 'url': 'http://example.com', 'interval': 300, 'proxies': ['old']},
            {'name': 'PROXY-url-test', 'type': 'url-test', 'url': 'http://example.com', 'interval': 300, 'proxies': ['old']},
            {'name': '美国', 'type': 'url-test', 'url': 'http://example.com', 'interval': 300, 'tolerance': 50, 'lazy': True, 'proxies': ['old']},
            {'name': '香港', 'type': 'select', 'proxies': ['old']},
        ]
        nodes = p.normalize([node(), node(name='日本-A01', nation='jp')])
        out = p.build(template, nodes, {nodes[0]['name']: '美国', nodes[1]['name']: '日本'})
        groups = {g['name']: g for g in out['proxy-groups']}
        url_test_groups = [g for g in out['proxy-groups'] if g['type'] == 'url-test']
        self.assertEqual([g['name'] for g in url_test_groups], ['♻️自动选择'])
        auto = groups['♻️自动选择']
        self.assertTrue(auto['lazy'])
        self.assertEqual(auto['interval'], 600)
        self.assertEqual(auto['proxies'], [n['name'] for n in nodes])
        for name in ('新增节点自动选择', 'PROXY-url-test'):
            self.assertEqual(groups[name]['type'], 'select')
            self.assertEqual(groups[name]['proxies'], ['♻️自动选择'] + [n['name'] for n in nodes])
            self.assertTrue(all(k not in groups[name] for k in ('url', 'interval', 'tolerance', 'lazy')))
        for name in ('美国', '日本', '香港'):
            self.assertEqual(groups[name]['type'], 'select')
            self.assertTrue(all(k not in groups[name] for k in ('url', 'interval', 'tolerance', 'lazy')))


if __name__ == '__main__': unittest.main()
