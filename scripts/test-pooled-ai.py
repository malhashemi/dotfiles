#!/usr/bin/env python3
"""Isolated pooled migration and mocked native OAuth tests. No live config/network."""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1]


def load(name, path):
    module = types.ModuleType(name); module.__file__ = str(path)
    exec(compile(path.read_text(),str(path),'exec'),module.__dict__)
    return module


class PoolTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.home=Path(self.tmp.name);self.root=self.home/'.config/cli-proxy-api'
        self.pool=load('pool',SOURCE/'dot_local/bin/executable_cpapi');self.pool.ROOT=self.root
        self.setup=load('setup',SOURCE/'dot_local/bin/executable_ai-setup')
        self.setup.HOME_DIR=self.home;self.setup.ROOT=self.root;self.setup.INPUTS=self.home/'.config/ai-setup'
        self.setup.BIN=self.home/'.local/bin'
        shutil.copytree(SOURCE/'dot_config/private_ai-setup',self.setup.INPUTS)
        shutil.copyfile(self.setup.INPUTS/'t3/profiles.json.tmpl',self.setup.INPUTS/'t3/profiles.json')
        self.setup.pool_helper=lambda:self.pool.__dict__
        self.setup.t3_running=lambda:False;self.setup.t3_desktop_running=lambda:False
        self.write(self.root/'config.yaml',{'host':'127.0.0.1','port':8317,'api-keys':['fixture-client'],'routing':{'strategy':'round-robin'},'unrelated':42})
        (self.root/'client-key').write_text('fixture-client')
        self.write(self.root/'claude-accounts.json',{'a':{'auth_file':'a.json'},'b':{'auth_file':'b.json'}})
        self.write(self.root/'auth/a.json',self.auth('a'));self.write(self.root/'auth/b.json',self.auth('b'))
        self.patches=[]
        self.pool.require_proxy_stopped=lambda:None
        self.calls=self.home/'installer-calls';self.installer()

    def write(self,path,value): self.pool.save(path,value)
    def auth(self,name,provider='claude'):
        return {'type':provider,'account_uuid':name,'organization_uuid':'org', 'account_id':name,'sub':name,
                'access_token':'fixture-access-'+name,'refresh_token':'fixture-refresh-'+name,'expired':'2099-01-01T00:00:00+00:00'}
    def cli(self,*args):
        with patch.object(sys,'argv',['cpapi','--proxy-stopped',*args]),contextlib.redirect_stdout(io.StringIO()): self.pool.main()
    def migrate(self,apply=True):
        with contextlib.redirect_stdout(io.StringIO()): self.setup.migrate_pool({},apply)

    def test_seed_priorities_pending_backup(self):
        records=self.pool.inventory()['accounts'];self.assertEqual([records[n]['priority'] for n in ('personal','work','backup')],[100,100,100]);self.assertEqual(records['backup']['state'],'pending');self.assertFalse(records['backup']['required'])
    def test_add_defaults_claude_to_pool_tier(self):
        self.cli('add','extra-claude','claude');self.cli('add','extra-codex','openai')
        records=self.pool.inventory()['accounts'];self.assertEqual(records['extra-claude']['priority'],100);self.assertEqual(records['extra-codex']['priority'],0)
    def legacy_inventory(self):
        data=self.pool.inventory();data['accounts']['personal']['priority']=300;data['accounts']['work']['priority']=200
        self.write(self.root/'accounts.json',data)
        for name,p in (('a',300),('b',200)):
            auth=self.pool.read(self.root/'auth'/(name+'.json'));auth['priority']=p;self.write(self.root/'auth'/(name+'.json'),auth)
    def test_existing_priorities_equalized_only_in_stopped_account_phase(self):
        self.legacy_inventory();before=sorted((p,p.read_bytes()) for p in self.root.rglob('*') if p.is_file())
        out=io.StringIO()
        with contextlib.redirect_stdout(out): self.setup.migrate_pool({},False)
        self.assertIn('account priority personal: 300 -> 100',out.getvalue());self.assertIn('account priority work: 200 -> 100',out.getvalue())
        self.assertEqual(before,sorted((p,p.read_bytes()) for p in self.root.rglob('*') if p.is_file()))
        with self.assertRaisesRegex(ValueError,'account phase'): self.setup.migrate_pool({},True,phase='config')
        def refuse(): raise ValueError('Proxy must already be stopped')
        self.pool.require_proxy_stopped=refuse
        with self.assertRaisesRegex(ValueError,'stopped'): self.pool.migrate_accounts(True)
        self.assertEqual(self.pool.read(self.root/'auth/a.json')['priority'],300)
        self.pool.require_proxy_stopped=lambda:None
        original=self.pool.read(self.root/'auth/a.json');self.pool.migrate_accounts(True)
        records=self.pool.inventory()['accounts'];self.assertEqual({records[n]['priority'] for n in ('personal','work','backup')},{100})
        new=self.pool.read(self.root/'auth/a.json');self.assertEqual(new,{**original,'priority':100,'disabled':False})
        self.assertEqual(self.pool.read(self.root/'auth/b.json')['priority'],100)
        out=io.StringIO()
        with contextlib.redirect_stdout(out): self.setup.migrate_pool({},True,phase='config')
        self.assertNotIn('account priority',out.getvalue())
    def installer(self,body=None):
        """Argument-free fixture installer; default places a header-valid library."""
        library=self.setup.quota_router_library();magic='\\317\\372\\355\\376' if sys.platform=='darwin' else '\\177ELF'
        body=body or 'mkdir -p "%s"\nprintf \'%s-fixture\' > "%s"\n'%(library.parent,magic,library)
        path=self.setup.BIN/'install-quota-router';path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text('#!/bin/sh\n[ "$#" -eq 0 ] || exit 9\necho run >> "%s"\n%s'%(self.calls,body));path.chmod(0o755)
    def router(self):
        return self.pool.read(self.root/'config.yaml')['plugins']
    def test_config_phase_installs_and_merges_quota_router_idempotently(self):
        self.pool.migrate_accounts(True)
        config=self.pool.read(self.root/'config.yaml');config['plugins']={'store-sources':['https://example.invalid/registry.json'],
            'configs':{'other-plugin':{'enabled':True,'x':1},'quota-reset-router':{'poll_interval':'2m','mode':'shadow'}}}
        self.write(self.root/'config.yaml',config)
        out=io.StringIO()
        with contextlib.redirect_stdout(out): self.setup.migrate_pool({},False,phase='config')
        self.assertIn('Quota router library: missing',out.getvalue());self.assertFalse(self.calls.exists())
        with contextlib.redirect_stdout(io.StringIO()): self.setup.migrate_pool({},True,phase='config')
        plugins=self.router();plugin_dir=self.root/'plugins'
        self.assertEqual(plugins['dir'],str(plugin_dir));self.assertTrue(Path(plugins['dir']).is_absolute());self.assertTrue(plugins['enabled'])
        self.assertEqual(plugins['store-sources'],['https://example.invalid/registry.json']);self.assertEqual(plugins['configs']['other-plugin'],{'enabled':True,'x':1})
        self.assertEqual(plugins['configs']['quota-reset-router'],{'poll_interval':'2m','mode':'active','enabled':True,'priority':10})
        self.assertEqual(set(plugins['configs']),{'other-plugin','quota-reset-router'})
        self.assertEqual(self.calls.read_text(),'run\n');self.assertEqual(self.pool.read(self.root/'config.yaml')['unrelated'],42)
        self.assertEqual(self.router(),plugins);before=(self.root/'config.yaml').read_bytes()
        with contextlib.redirect_stdout(io.StringIO()): self.setup.migrate_pool({},True,phase='config')
        self.assertEqual(before,(self.root/'config.yaml').read_bytes());self.assertEqual(self.calls.read_text(),'run\nrun\n')
        self.assertEqual(self.pool.read(self.root/'config.yaml')['routing']['strategy'],'fill-first')
    def test_accounts_t3_phases_never_run_installer(self):
        self.pool.migrate_accounts(True)
        with contextlib.redirect_stdout(io.StringIO()):
            self.setup.migrate_pool({},True,phase='accounts');self.setup.migrate_pool({},True,phase='t3')
        self.assertFalse(self.calls.exists());self.assertNotIn('plugins',self.pool.read(self.root/'config.yaml'))
    def snapshot(self):
        return sorted((p,p.read_bytes()) for p in self.home.rglob('*') if p.is_file() and p!=self.calls and 'plugins' not in p.parts)
    def test_missing_installer_or_invalid_library_fails_before_config(self):
        self.pool.migrate_accounts(True);library=self.setup.quota_router_library()
        cases=[(None,'is missing; deploy it'),('exit 3\n','returned non-zero'),('true\n','missing after'),
               ('mkdir -p "%s"\n: > "%s"\n'%(library.parent,library),'non-empty regular file'),
               ('mkdir -p "%s"\nprintf MZxx > "%s"\n'%(library.parent,library),'not a native library'),
               ('mkdir -p "%s"\nprintf \'\\177ELF\' > "%s.real"\nln -sf "%s.real" "%s"\n'%(library.parent,library,library,library),'non-empty regular file')]
        for body,message in cases:
            shutil.rmtree(self.root/'plugins',ignore_errors=True)
            if body is None: (self.setup.BIN/'install-quota-router').unlink()
            else: self.installer(body)
            before=self.snapshot()
            for phase in ('config','all'):
                with self.subTest(message=message,phase=phase),self.assertRaisesRegex(Exception,message),contextlib.redirect_stdout(io.StringIO()):
                    self.setup.migrate_pool({},True,phase=phase)
                self.assertEqual(before,self.snapshot());self.assertFalse((self.root/'management-key').exists())
    def test_foreign_or_malformed_plugin_config_refused_before_writes(self):
        self.pool.migrate_accounts(True)
        for plugins,message in (({'dir':'/elsewhere/plugins'},'plugins.dir is /elsewhere'),({'dir':'plugins'},'plugins.dir is plugins'),
                                ([],'not a mapping'),({'configs':[]},'not a mapping'),({'configs':{'quota-reset-router':'on'}},'quota-reset-router is not a mapping')):
            config=self.pool.read(self.root/'config.yaml');config['plugins']=plugins;self.write(self.root/'config.yaml',config);before=(self.root/'config.yaml').read_bytes()
            with self.assertRaisesRegex(ValueError,message),contextlib.redirect_stdout(io.StringIO()): self.setup.migrate_pool({},True,phase='config')
            self.assertEqual(before,(self.root/'config.yaml').read_bytes());self.assertFalse((self.root/'management-key').exists());self.assertFalse(self.calls.exists())
    def test_fresh_runtime_seeds_quota_router(self):
        (self.root/'config.yaml').unlink();(self.root/'client-key').unlink();self.setup.configure_cli=lambda:None
        self.setup.ensure_runtime();plugins=self.router()
        self.assertEqual(plugins,{'enabled':True,'dir':str(self.root/'plugins'),
            'configs':{'quota-reset-router':{'enabled':True,'priority':10,'mode':'active'}}})
        config=self.pool.read(self.root/'config.yaml');self.assertEqual(config['routing']['strategy'],'fill-first');self.assertTrue(config['routing']['session-affinity'])
        self.assertEqual({r['priority'] for r in self.pool.inventory()['accounts'].values() if r['provider']=='claude'},{100})
    def test_fresh_install_runs_installer_before_writing_config(self):
        (self.root/'config.yaml').unlink();(self.root/'client-key').unlink()
        self.setup.machine_settings=lambda headless:{'role':'laptop'};self.setup.install_packages=lambda headless:False
        (self.setup.BIN/'install-quota-router').unlink()
        with patch.object(sys,'argv',['ai-setup','--install']),self.assertRaisesRegex(ValueError,'is missing'),contextlib.redirect_stdout(io.StringIO()):
            self.setup.main()
        self.assertFalse((self.root/'config.yaml').exists());self.assertFalse((self.root/'client-key').exists())
        order=[];self.installer();install=self.setup.install_quota_router
        self.setup.install_quota_router=lambda:(order.append('install'),install())
        def stop(): order.append('runtime');raise ValueError('stop after runtime')
        self.setup.ensure_runtime=stop
        with patch.object(sys,'argv',['ai-setup','--install']),self.assertRaisesRegex(ValueError,'stop after runtime'),contextlib.redirect_stdout(io.StringIO()):
            self.setup.main()
        self.assertEqual(order,['install','runtime']);self.assertEqual(self.calls.read_text(),'run\n')
    def test_lifecycle_persists_removal(self):
        self.cli('add','extra','openai','--priority','50');self.cli('priority','extra','250');self.cli('disable','extra');self.cli('enable','extra');self.cli('remove','extra')
        r=self.pool.inventory()['accounts']['extra'];self.assertEqual(r['state'],'removed');self.assertEqual(r['provider'],'codex');self.assertEqual(r['priority'],250)
        self.pool.migrate_accounts(True);self.assertEqual(self.pool.inventory()['accounts']['extra']['state'],'removed')
    def test_active_remove_retains_tokens(self):
        original=self.pool.read(self.root/'auth/a.json');self.cli('remove','personal');r=self.pool.inventory()['accounts']['personal'];new=self.pool.read(self.root/r['archived_auth_file']);self.assertTrue(new['disabled']);self.assertEqual(new['refresh_token'],original['refresh_token']);self.assertFalse((self.root/'auth/a.json').exists())
    def test_duplicate_disabled_without_token_replacement(self):
        original=self.pool.read(self.root/'auth/b.json');self.write(self.root/'auth/duplicate.json',original)
        self.pool.migrate_accounts(True);self.assertFalse((self.root/'auth/duplicate.json').exists());self.assertEqual(self.pool.read(self.root/'auth/b.json')['refresh_token'],original['refresh_token'])
        self.assertEqual(self.pool.migrate_accounts(False)[1],[])
    def test_separate_refresh_state_blocks_before_any_write(self):
        auth=self.auth('b');auth['refresh_token']='fixture-separate';self.write(self.root/'auth/duplicate.json',auth)
        with self.assertRaisesRegex(ValueError,'separate refresh state'):self.migrate()
        self.assertFalse((self.root/'management-key').exists());self.assertEqual(self.patches,[])
    def test_migration_preserves_preferences_and_is_idempotent(self):
        self.write(self.home/'.claude/settings.json',{'hooks':{'local':[]},'env':{'LOCAL':'keep','ANTHROPIC_DEFAULT_FABLE_MODEL':'stale'},'permissions':{'allow':['read']}})
        self.write(self.home/'.t3/userdata/settings.json',{'providerInstances':{'claude-mixed-a':{},'codex':{'config':{'binaryPath':'custom'}}},'other':1})
        self.migrate();paths=[self.root/'config.yaml',self.home/'.claude/settings.json',self.home/'.t3/userdata/settings.json'];before=[p.read_bytes() for p in paths];self.migrate();self.assertEqual(before,[p.read_bytes() for p in paths])
        claude=self.pool.read(paths[1]);self.assertEqual(claude['env']['LOCAL'],'keep');self.assertIn('hooks',claude);self.assertNotIn('ANTHROPIC_DEFAULT_FABLE_MODEL',claude['env'])
        t3=self.pool.read(paths[2]);self.assertEqual(t3['providerInstances']['codex']['config']['binaryPath'],'custom');self.assertEqual(t3['providerInstances']['claudeAgent']['environment'],[]);self.assertEqual(t3['providerInstances']['claudeAgent']['config']['homePath'],'')
        self.assertEqual((self.root/'management-key').stat().st_mode&0o777,0o600);self.assertEqual(t3['usageLimitSources']['local-cliproxy']['kind'],'cliproxy')
    def test_proxy_hash_and_t3_secret_redaction_remain_idempotent(self):
        self.migrate()
        config=self.pool.read(self.root/'config.yaml');config['remote-management']['secret-key']='$2a$fixture-hash';self.write(self.root/'config.yaml',config)
        path=self.home/'.t3/userdata/settings.json';t3=self.pool.read(path);t3['usageLimitSources']['local-cliproxy']['managementKey']='\u2022'*6;self.write(path,t3)
        self.migrate();self.assertEqual(self.pool.read(self.root/'config.yaml'),config);self.assertEqual(self.pool.read(path),t3)
    def test_dry_run_creates_nothing(self):
        before=sorted(str(p.relative_to(self.home)) for p in self.home.rglob('*'));self.migrate(False);self.assertEqual(before,sorted(str(p.relative_to(self.home)) for p in self.home.rglob('*')));self.assertEqual(self.patches,[])
    def test_running_t3_refuses_all_writes(self):
        self.setup.t3_running=lambda:True
        with self.assertRaisesRegex(ValueError,'Close T3'): self.migrate()
        self.assertFalse((self.root/'management-key').exists());self.assertEqual(self.patches,[])
    def test_metadata_refuses_running_proxy_before_write(self):
        before=(self.root/'auth/a.json').read_bytes()
        def refuse(): raise ValueError('Proxy must already be stopped')
        self.pool.require_proxy_stopped=refuse
        with self.assertRaisesRegex(ValueError,'stopped'):self.cli('priority','personal','9')
        self.assertEqual(before,(self.root/'auth/a.json').read_bytes())
    def test_metadata_reads_latest_and_preserves_all_token_fields(self):
        auth=self.auth('a');auth['refresh_token']='latest';auth['custom']={'keep':True};self.write(self.root/'auth/a.json',auth)
        self.cli('priority','personal','444');new=self.pool.read(self.root/'auth/a.json')
        self.assertEqual(new,{**auth,'priority':444,'disabled':False})
    def test_explicit_canonical_and_journal_resume(self):
        auth=self.auth('b');auth['refresh_token']='different';auth['disabled']=True;self.write(self.root/'auth/duplicate.json',auth)
        with self.assertRaisesRegex(ValueError,'separate refresh state'):self.pool.migrate_accounts(False)
        self.cli('reconcile','work','b.json')
        self.assertEqual(self.pool.inventory()['canonicalSelections']['work'],'b.json')
        self.assertFalse((self.root/'auth/duplicate.json').exists());self.assertEqual(len(self.pool.inventory()['quarantined']),1)
        self.pool.migrate_accounts(True);self.pool.migrate_accounts(True)
        data=self.pool.inventory();self.write(self.root/'auth/again.json',auth)
        moves=self.pool.archive_plan(data,['again.json']);data['quarantined'].extend(moves)
        self.write(self.root/'reconcile-journal.json',{'inventory':data,'moves':moves})
        (self.root/moves[0]['archive']).parent.mkdir(exist_ok=True)
        (self.root/'auth/again.json').rename(self.root/moves[0]['archive'])
        self.pool.migrate_accounts(True);self.assertFalse((self.root/'reconcile-journal.json').exists())
    def test_restore_readd_and_adoption_ignore_archived_identity(self):
        self.cli('remove','personal');self.cli('restore','personal');self.assertEqual(self.pool.inventory()['accounts']['personal']['state'],'active')
        self.cli('remove','personal');self.cli('add','replacement','claude')
        self.assertFalse(self.pool.inventory()['accounts']['replacement']['required'])
        with patch.object(self.pool.shutil,'which',return_value='/fixture/proxy'),patch.object(self.pool.subprocess,'run',side_effect=self.oauth('claude','a')):self.cli('login','replacement')
        with self.assertRaisesRegex(ValueError,'another active'):self.cli('restore','personal')
        self.cli('add','personal','claude');self.assertEqual(self.pool.inventory()['accounts']['personal']['state'],'pending')
    def test_nested_config_oauth_isolation_and_endpoint_keys(self):
        self.write(self.root/'config.yaml',{'server':{'host':'127.0.0.1','port':8317},'access':{'api-keys':['fixture-client']},'oauth':{'auth-dir':str(self.root/'auth')}})
        def oauth(args,check):
            cfg=self.pool.read(Path(args[args.index('-config')+1]));self.assertEqual(cfg['oauth']['auth-dir'],cfg['auth-dir']);self.assertNotEqual(cfg['auth-dir'],str(self.root/'auth'))
            self.write(Path(cfg['oauth']['auth-dir'])/'oauth.json',self.auth('backup'))
        with patch.object(self.pool.shutil,'which',return_value='/fixture/proxy'),patch.object(self.pool.subprocess,'run',side_effect=oauth):self.cli('login','backup')
        self.setup.configure_cli=lambda:None
        self.setup.ensure_runtime();self.migrate()

    def test_login_preserves_native_yaml_and_stages_both_auth_paths(self):
        path = self.root / 'config.yaml'
        original = (
            '# written by the proxy\n'
            'server: {server-id: fixture, port: 8317}\n'
            'auth-dir: /old/flat\n'
            'oauth:\n  auth-dir: /old/nested\n'
            'plugins:\n  enabled: true\n'
            'api-keys: ["{{ literal }}", "001"]\n'
        )
        path.write_text(original)
        # Run the actual YAML decoder and replace only the upstream OAuth CLI.
        proxy = self.home / 'cliproxyapi'
        proxy.write_text(
            '#!' + sys.executable + '\n'
            'import json, sys\nfrom pathlib import Path\n'
            'config = Path(sys.argv[sys.argv.index("-config") + 1])\n'
            'data = json.loads(config.read_text())\n'
            'stage = config.parent / "auth"\n'
            'assert data["auth-dir"] == data["oauth"]["auth-dir"] == str(stage)\n'
            'assert data["server"] == {"server-id": "fixture", "port": 8317}\n'
            'assert data["plugins"]["enabled"] is True\n'
            'assert data["api-keys"] == ["{{ literal }}", "001"]\n'
            'stage.mkdir()\n'
            '(stage / "new.json").write_text(' + repr(json.dumps(self.auth('backup'))) + ')\n'
        )
        proxy.chmod(0o700)
        with patch.dict(os.environ, PATH=str(self.home) + os.pathsep + os.environ['PATH']):
            self.cli('login', 'backup')
        self.assertEqual(path.read_text(), original)
        self.assertEqual(self.pool.inventory()['accounts']['backup']['state'], 'active')

    def test_yaml_guard_rejects_foreign_auth_dir_and_invalid_input(self):
        path = self.root / 'config.yaml'
        guard = load('guard', SOURCE / 'dot_local/bin/executable_cpapi')
        guard.ROOT = self.root
        path.write_text('oauth: {auth-dir: /elsewhere}\n')
        with self.assertRaisesRegex(ValueError, 'auth-dir differs'):
            guard.require_proxy_stopped()
        for contents in ('api-keys: [private-fixture\n', '- private-fixture\n'):
            path.write_text(contents)
            with self.subTest(contents=contents), self.assertRaises(ValueError) as failure:
                guard.require_proxy_stopped()
            self.assertIn('config.yaml', str(failure.exception))
            self.assertNotIn('private-fixture', str(failure.exception))
            self.assertEqual(path.read_text(), contents)

    def test_fresh_hooks_only_preferences_merge_connection(self):
        original={'hooks':{'local':[]},'permissions':{'allow':['read']},'env':{'KEEP':'yes'},'model':'user'}
        self.write(self.home/'.claude/settings.json',original);self.setup.configure_cli=lambda:None
        self.setup.ensure_runtime();after=self.pool.read(self.home/'.claude/settings.json')
        self.assertEqual(after['hooks'],original['hooks']);self.assertEqual(after['model'],'user');self.assertEqual(after['env']['KEEP'],'yes');self.assertEqual(after['env']['ANTHROPIC_AUTH_TOKEN'],'fixture-client')
    def test_separate_config_and_private_patch_with_t3_running(self):
        self.pool.migrate_accounts(True);self.setup.t3_running=lambda:True
        self.setup.migrate_pool({},True,phase='config')
        destination=self.home/'private-patch.json';self.setup.migrate_pool({},True,export_path=destination)
        self.assertEqual(destination.stat().st_mode&0o777,0o600)
        self.assertEqual(self.pool.read(destination)['serverSettingsPatch']['providerInstances']['claudeAgent']['environment'],[])
        self.assertFalse((self.home/'.t3/userdata/settings.json').exists())
    def test_settings_phase_refuses_unverified_accounts(self):
        with self.assertRaisesRegex(ValueError,'account phase'):self.setup.migrate_pool({},True,phase='config')
        self.assertFalse((self.root/'management-key').exists())
    def test_headless_pool_migration_does_not_create_desktop_preferences(self):
        self.setup.migrate_pool({'role':'headless'},True)
        self.assertFalse((self.home/'.t3/userdata/client-settings.json').exists())
        self.assertIn('claudeAgent',self.pool.read(self.home/'.t3/userdata/settings.json')['providerInstances'])
    def test_t3_plan_keeps_user_favorites_and_claude_menu(self):
        fable={'provider':'claudeAgent','model':'claude-fable-5-2'};menu={'hiddenModels':['claude-sonnet-5']}
        self.write(self.home/'.t3/userdata/settings.json',{'favorites':[fable,{'provider':'claude-mixed-a','model':'claude-opus-5-5'}],'providerModelPreferences':{'claudeAgent':menu}})
        self.write(self.home/'.t3/userdata/client-settings.json',{'favorites':[fable]})
        planned={str(path.name):after for path,_,after in self.setup.planned_t3({'role':'desktop'})}
        server=planned['settings.json'];self.assertIn(fable,server['favorites']);self.assertEqual(server['providerModelPreferences']['claudeAgent'],menu)
        self.assertNotIn('claude-mixed-a',[f['provider'] for f in server['favorites']])
        self.assertIn(fable,planned['client-settings.json']['favorites'])
    def test_builtin_opus_preferences_on_server_and_repeat_export(self):
        self.write(self.home/'.t3/userdata/settings.json',{'favorites':[{'provider':'claude-mixed-b','model':'fable'}], 'providerModelPreferences':{'claudeAgent':{'hidden':['claude-opus-5-5']},'codex':{'keep':True}}})
        self.migrate()
        server=self.pool.read(self.home/'.t3/userdata/settings.json')
        default=self.setup.model_defaults()['t3']['defaultModelSelection']['model']
        self.assertIn({'provider':'claudeAgent','model':default},server['favorites'])
        self.assertNotIn('claudeAgent',server['providerModelPreferences']);self.assertIn('codex',server['providerModelPreferences'])
        self.setup.migrate_pool({},True,export_path=self.home/'patch.json')
        self.assertEqual(self.pool.read(self.home/'patch.json')['serverSettingsPatch'],{})
        defaults=self.setup.model_defaults()
        self.assertFalse(defaults['catalog'][0].get('t3Custom',False))
        self.assertNotIn('contextWindow',[o['id'] for o in defaults['t3']['defaultModelSelection']['options']])
    def live_t3(self):
        instances={'claudeAgent':{'driver':'claudeAgent','enabled':True,'usageAccess':'allowed','environment':[],
                                  'config':{'binaryPath':'claude','homePath':'','customModels':[{'slug':'mine'}],'launchArgs':'','autoCompactWindow':''}},
                   'opencode':{'driver':'opencode','enabled':False,'config':{'binaryPath':'opencode','serverUrl':'','customModels':[]}},
                   'cursor':{'driver':'cursor','displayName':'Grok Build','enabled':True,'usageAccess':'allowed'}}
        settings={'providerInstances':instances,'favorites':[{'provider':'grok','model':'grok-4.7'},{'provider':'opencode','model':'x/y'}],
                  'providerModelPreferences':{'claudeAgent':{'hidden':['z']}},'guestSharingEnabled':True,'mcpGatewayEnabled':True,
                  'storageCleanup':{'worktreeKeepWhen':'any-local-files'}}
        self.write(self.home/'.t3/userdata/settings.json',settings);return settings
    def test_t3_plan_merges_owned_fields_only(self):
        live=self.live_t3()
        server={p.name:a for p,_,a in self.setup.planned_t3({'role':'headless'})}['settings.json']
        claude=server['providerInstances']['claudeAgent']
        self.assertEqual(claude['usageAccess'],'allowed');self.assertEqual(claude['config']['customModels'],[{'slug':'mine'}])
        self.assertFalse(server['providerInstances']['opencode']['enabled'])
        self.assertEqual(server['providerInstances']['cursor']['displayName'],'Grok Build')
        self.assertTrue(server['providerInstances']['antigravity']['enabled'])
        self.assertEqual(server['favorites'][:2],live['favorites'])
        self.assertIn({'provider':'codex','model':'gpt-6.3-astra'},server['favorites'])
        self.assertEqual(server['providerModelPreferences']['claudeAgent'],{'hidden':['z']})
        self.assertTrue(server['guestSharingEnabled']);self.assertTrue(server['mcpGatewayEnabled'])
        self.assertEqual(server['storageCleanup'],{'worktreeKeepWhen':'any-local-files','worktreeOnMerge':True,'worktreeOnDelete':True})
        self.assertEqual(server['sourceControlWriterModelSelection'],{'instanceId':'cursor','model':'grok-4.7'})
        self.assertFalse({p.name:a for p,_,a in self.setup.planned_t3({'role':'headless','t3_mcp_gateway':False})}['settings.json']['mcpGatewayEnabled'])
    def test_pool_plan_keeps_claude_usage_access_and_menu(self):
        self.live_t3();self.pool.migrate_accounts(True)
        with contextlib.redirect_stdout(io.StringIO()):self.setup.migrate_pool({'role':'headless'},True,phase='t3')
        server=self.pool.read(self.home/'.t3/userdata/settings.json')
        self.assertEqual(server['providerInstances']['claudeAgent']['usageAccess'],'allowed')
        self.assertEqual(server['providerModelPreferences']['claudeAgent'],{'hidden':['z']})
    def test_retired_keybinding_removed_and_user_bindings_kept(self):
        mine={'key':'ctrl+w','command':'script.custom.run'};stale={'key':'mod+shift+b','command':'rightPanel.toggle'}
        panel={'key':'mod+shift+b','command':'threadPanel.toggle','when':'!terminalFocus'}
        jump={'key':'mod+2','command':'thread.jump.2','when':'editorFocus'};other={'key':'mod+3','command':'thread.jump.3'}
        scoped={'key':'mod+shift+b','command':'rightPanel.toggle','when':'previewFocus'}
        self.write(self.home/'.t3/userdata/keybindings.json',[mine,stale,panel,jump,other,scoped])
        bindings={p.name:a for p,_,a in self.setup.planned_t3({'role':'headless'})}['keybindings.json']
        for kept in (mine,panel,jump,other,scoped): self.assertIn(kept,bindings)
        self.assertNotIn(stale,bindings)
    def test_shared_binding_goes_before_user_rule_for_same_key(self):
        modifier='ctrl' if sys.platform=='darwin' else 'mod'
        override={'key':modifier+'+2','command':'custom.second','when':'editorFocus'}
        self.write(self.home/'.t3/userdata/keybindings.json',[{'key':'x','command':'y'},override])
        bindings={p.name:a for p,_,a in self.setup.planned_t3({'role':'headless'})}['keybindings.json']
        shared={'key':modifier+'+2','command':'thread.jump.2'}
        self.assertLess(bindings.index(shared),bindings.index(override))
    def marketplaces(self):
        return json.loads((self.setup.INPUTS/'cli-preferences.json').read_text())['claudePlugins']['marketplaces']
    def registry(self,name,default):
        path=self.home/'.claude/plugins'/name
        return self.pool.read(path) if path.exists() else default
    def fake_claude(self,fail=None,register=True):
        """A stand-in for `claude plugin ...` that updates the plugin registry like the CLI."""
        calls=[];repos={s['repo']:n for n,s in self.marketplaces().items()}
        def run(args,**kw):
            args=[str(a) for a in args][1:];calls.append(args)
            if fail and fail in args:raise subprocess.CalledProcessError(1,['claude',*args])
            settings=self.registry('../settings.json',{})
            if args[:3]==['plugin','marketplace','add']:
                known=self.registry('known_marketplaces.json',{});known[repos[args[3]]]={'source':{'source':'github','repo':args[3]}}
                self.write(self.home/'.claude/plugins/known_marketplaces.json',known)
            elif args[:2]==['plugin','install'] and register:
                data=self.registry('installed_plugins.json',{'plugins':{}});data['plugins'][args[2]]=[{'scope':'user'}]
                self.write(self.home/'.claude/plugins/installed_plugins.json',data)
                settings.setdefault('enabledPlugins',{})[args[2]]=True;self.write(self.home/'.claude/settings.json',settings)
            elif args[:2]==['plugin','uninstall']:
                data=self.registry('installed_plugins.json',{'plugins':{}});data['plugins'].pop(args[2],None)
                self.write(self.home/'.claude/plugins/installed_plugins.json',data)
                settings.get('enabledPlugins',{}).pop(args[2],None);self.write(self.home/'.claude/settings.json',settings)
        self.setup.run=run;self.setup.ensure_hook_runtime=lambda:None
        fake=self.home/'bin/claude';fake.parent.mkdir(exist_ok=True);fake.write_text('')
        return calls,patch.object(self.setup.shutil,'which',lambda name,**kw:str(fake) if name=='claude' else None)
    def arch_like_plugins(self):
        self.write(self.home/'.claude/settings.json',{'enabledPlugins':{'expo@anthropic-plugin-directory':True,'onlay@onlay':True}})
        self.write(self.home/'.claude/plugins/installed_plugins.json',{'plugins':{'expo@anthropic-plugin-directory':[{'scope':'user'}],'onlay@onlay':[{'scope':'user'}]}})
        self.write(self.home/'.claude/plugins/known_marketplaces.json',{'onlay':{'source':self.marketplaces()['onlay']}})
    def test_cli_plan_plugins_and_preferences(self):
        self.write(self.home/'.claude/settings.json',{'model':'opus[1m]','enabledPlugins':{'expo@anthropic-plugin-directory':True,'example-skills@anthropic-agent-skills':False,'typescript-lsp@claude-plugins-official':True},
                   'modelSettings':{'claude-fable-5-1':{'effortLevel':'high'}},'env':{'KEEP':'yes'}})
        (self.home/'.codex').mkdir();(self.home/'.codex/config.toml').write_text('model = "old"\n[tui]\ntheme = "x"\n')
        (self.home/'.grok').mkdir();(self.home/'.grok/config.toml').write_text('[models]\ndefault_reasoning_effort = "medium"\n')
        self.write(self.home/'.claude/plugins/installed_plugins.json',{'plugins':{'expo@anthropic-plugin-directory':[{'scope':'user'}],
            'onlay@onlay':[{'scope':'user'}],'playground@claude-plugins-official':[{'scope':'project'}],'example-skills@anthropic-agent-skills':[{'scope':'user'}]}})
        self.write(self.home/'.claude/plugins/known_marketplaces.json',{'onlay':{'source':self.marketplaces()['onlay']}})
        plan={p.name:b for p,_,b in self.setup.planned_cli()}
        claude=json.loads(plan['settings.json'])
        self.assertEqual(claude['model'],'opus');self.assertFalse(claude['idleCompaction'])
        self.assertEqual(claude['modelSettings']['claude-opus-5-5']['autoCompactWindow'],1000000);self.assertIn('claude-fable-5-1',claude['modelSettings'])
        self.assertEqual(claude['env']['CLAUDE_CODE_AUTO_COMPACT_WINDOW'],'1000000');self.assertEqual(claude['env']['KEEP'],'yes')
        plugins=claude['enabledPlugins']
        # Settings never drop the old expo nor enable plugins that are not installed yet.
        self.assertTrue(plugins['expo@anthropic-plugin-directory']);self.assertNotIn('expo@claude-plugins-official',plugins)
        self.assertNotIn('playground@claude-plugins-official',plugins);self.assertTrue(plugins['onlay@onlay'])
        self.assertFalse(plugins['example-skills@anthropic-agent-skills']);self.assertTrue(plugins['typescript-lsp@claude-plugins-official'])
        import tomllib
        codex=tomllib.loads([b for p,_,b in self.setup.planned_cli() if p.parent.name=='.codex'][0])
        self.assertEqual(codex['model'],'gpt-6.3-astra');self.assertEqual(codex['features'],{'hooks':True,'realtime_conversation':True});self.assertEqual(codex['tui'],{'theme':'x'})
        grok=tomllib.loads([b for p,_,b in self.setup.planned_cli() if p.parent.name=='.grok'][0])
        self.assertEqual(grok['models']['default_reasoning_effort'],'high');self.assertTrue(grok['subagents']['toggle']['grok-build'])
        problems,steps=self.setup.claude_plugin_plan();self.assertEqual(problems,[])
        joined='\n'.join(steps)
        self.assertIn('claude plugin marketplace add anthropics/skills',joined);self.assertNotIn('install onlay@onlay',joined)
        self.assertIn('claude plugin install playground@claude-plugins-official --scope user',joined)
        replace=[s for s in steps if s.startswith('replace ')];self.assertEqual(len(replace),1)
        self.assertIn('expo@anthropic-plugin-directory -> expo@claude-plugins-official',replace[0])
        self.assertLess(joined.index('install expo@claude-plugins-official'),joined.index('replace '))
        self.assertNotIn('example-skills',joined);self.assertNotIn('typescript-lsp',joined)
    def test_plugin_replacement_runs_last_after_verification(self):
        self.arch_like_plugins();calls,which=self.fake_claude()
        with which:self.setup.reconcile_claude_plugins()
        installs=[c for c in calls if c[:2]==['plugin','install']];uninstalls=[c for c in calls if c[:2]==['plugin','uninstall']]
        self.assertEqual(uninstalls,[['plugin','uninstall','expo@anthropic-plugin-directory','--scope','user']])
        self.assertEqual(calls[-1],uninstalls[0]);self.assertIn(['plugin','install','expo@claude-plugins-official','--scope','user'],installs)
        enabled=self.registry('../settings.json',{})['enabledPlugins']
        self.assertNotIn('expo@anthropic-plugin-directory',enabled);self.assertTrue(enabled['expo@claude-plugins-official'])
    def test_failed_or_unregistered_install_keeps_old_plugin(self):
        for kwargs in ({'fail':'expo@claude-plugins-official'},{'register':False}):
            self.arch_like_plugins();calls,which=self.fake_claude(**kwargs)
            with which,self.assertRaises(ValueError):self.setup.reconcile_claude_plugins()
            self.assertFalse([c for c in calls if c[:2]==['plugin','uninstall']])
            self.assertTrue(self.registry('../settings.json',{})['enabledPlugins']['expo@anthropic-plugin-directory'])
            shutil.rmtree(self.home/'bin')
    def test_marketplace_source_mismatch_stops_before_installing(self):
        self.arch_like_plugins()
        self.write(self.home/'.claude/plugins/known_marketplaces.json',{'onlay':{'source':{'source':'github','repo':'someone-else/onlay'}}})
        calls,which=self.fake_claude()
        with which,self.assertRaisesRegex(ValueError,'marketplace onlay'):self.setup.reconcile_claude_plugins()
        self.assertEqual(calls,[]);self.assertTrue(self.setup.claude_plugin_plan()[0])
    def test_fresh_install_writes_shared_claude_settings_and_plugins(self):
        calls,which=self.fake_claude()
        for name in ('install_packages','configure_proxy_headers','configure_t3','setup_service','show_t3_remote_access','install_quota_router'):
            setattr(self.setup,name,lambda *a,**k:False)
        self.setup.service_host=lambda machine:None
        with which,patch.object(sys,'argv',['ai-setup','--install']),contextlib.redirect_stdout(io.StringIO()):self.setup.main()
        settings=self.registry('../settings.json',{})
        self.assertEqual(settings['model'],'opus');self.assertFalse(settings['idleCompaction'])
        self.assertEqual(settings['modelSettings']['claude-opus-5-5']['autoCompactWindow'],1000000)
        self.assertEqual(settings['env']['ANTHROPIC_AUTH_TOKEN'],'fixture-client');self.assertTrue(settings['enabledPlugins']['onlay@onlay'])
        self.assertIn(['plugin','install','onlay@onlay','--scope','user'],calls)
    def test_toml_merge_skips_matching_values_and_keeps_comments(self):
        text='model = "gpt-6.3-astra"  # pinned\nmodel_reasoning_effort = "high" # mine # still\nurl = "a#b"\n'
        out=self.setup.merge_toml(text,{'model':'gpt-6.3-astra','model_reasoning_effort':'xhigh','url':'a#b'})
        self.assertEqual(out,'model = "gpt-6.3-astra"  # pinned\nmodel_reasoning_effort = "xhigh" # mine # still\nurl = "a#b"\n')
        self.assertEqual(self.setup.merge_toml(text,{'model':'gpt-6.3-astra'}),text)
        bare='model = "a"'
        self.assertEqual(self.setup.merge_toml(bare,{'model':'a'}),bare)
        quoted='[ "features" ] # flags\nhooks = false\n\n[tui]\nx = 1\n'
        self.assertEqual(self.setup.merge_toml(quoted,{'features':{'hooks':True,'realtime_conversation':True}}),
                         '[ "features" ] # flags\nhooks = true\nrealtime_conversation = true\n\n[tui]\nx = 1\n')
        inline='[ui]\ntheme = "auto"\nsubagents = { toggle = { other = true } } # keep\n'
        import tomllib
        out=self.setup.merge_toml(inline,{'ui':{'subagents':{'toggle':{'grok-build':True}}}})
        self.assertEqual(tomllib.loads(out)['ui']['subagents']['toggle'],{'other':True,'grok-build':True});self.assertIn('# keep',out)
        root_inline='subagents = { toggle = { grok-build = false } }\n'
        self.assertEqual(tomllib.loads(self.setup.merge_toml(root_inline,{'subagents':{'toggle':{'grok-build':True}}})),{'subagents':{'toggle':{'grok-build':True}}})
    def test_client_plan_removes_retired_keys_only(self):
        self.write(self.home/'.t3/userdata/client-settings.json',{'planModeEnabled':False,'legacySidebarEnabled':False,'boringSidebarEnabled':True,'custom':1})
        client={p.name:a for p,_,a in self.setup.planned_t3({'role':'desktop'})}['client-settings.json']
        self.assertNotIn('planModeEnabled',client);self.assertNotIn('legacySidebarEnabled',client)
        self.assertTrue(client['boringSidebarEnabled']);self.assertEqual(client['custom'],1)
    def test_only_exact_legacy_provider_ids_are_cleaned(self):
        keep={'provider':'claude-mixed-extra','model':'m'}
        self.write(self.home/'.t3/userdata/settings.json',{'favorites':[keep],'providerModelPreferences':{'claudeAgent':{'hidden':['x']},'claude-mixed-extra':{'a':1}}})
        self.pool.migrate_accounts(True)
        with contextlib.redirect_stdout(io.StringIO()):self.setup.migrate_pool({'role':'headless'},True,phase='t3')
        server=self.pool.read(self.home/'.t3/userdata/settings.json')
        self.assertIn(keep,server['favorites']);self.assertEqual(server['providerModelPreferences']['claudeAgent'],{'hidden':['x']})
        self.assertIn('claude-mixed-extra',server['providerModelPreferences'])
    def test_marketplace_mismatch_on_apply_changes_nothing(self):
        self.write(self.home/'.claude/settings.json',{'enabledPlugins':{'onlay@onlay':False},'model':'old'})
        self.write(self.home/'.claude/plugins/installed_plugins.json',{'plugins':{'onlay@onlay':[{'scope':'user'}]}})
        self.write(self.home/'.claude/plugins/known_marketplaces.json',{'onlay':{'source':{'source':'github','repo':'someone-else/onlay'}}})
        before=(self.home/'.claude/settings.json').read_bytes();calls,which=self.fake_claude()
        with which,self.assertRaisesRegex(ValueError,'marketplace onlay'):self.setup.configure_cli(allow_existing=True)
        self.assertEqual((self.home/'.claude/settings.json').read_bytes(),before);self.assertEqual(calls,[])
        planned=json.loads([b for p,_,b in self.setup.planned_cli() if p.name=='settings.json'][0])
        self.assertFalse(planned['enabledPlugins']['onlay@onlay'])
    def test_claude_launch_failures(self):
        self.setup.ensure_hook_runtime=lambda:None
        def broken(args,**kw):raise OSError(8,'Exec format error')
        self.setup.run=broken
        fake=self.home/'bin/claude';fake.parent.mkdir();fake.write_text('')
        with patch.object(self.setup.shutil,'which',lambda name,**kw:str(fake) if name=='claude' else None):
            out=io.StringIO()
            with contextlib.redirect_stdout(out):self.setup.configure_cli()
            self.assertIn('could not be launched',out.getvalue())
            with self.assertRaisesRegex(ValueError,'could not be launched'),contextlib.redirect_stdout(io.StringIO()):
                self.setup.configure_cli(allow_existing=True)
        with patch.object(self.setup.shutil,'which',lambda name,**kw:None),self.assertRaisesRegex(ValueError,'not installed'),contextlib.redirect_stdout(io.StringIO()):
            self.setup.configure_cli(allow_existing=True)
    def test_t3_key_aliases_count_as_the_same_shortcut(self):
        modifier='ctrl' if sys.platform=='darwin' else 'mod'
        alias={'key':'Control+2','command':'thread.jump.2'}
        override={'key':'2+CONTROL','command':'custom.second','when':'editorFocus'}
        scoped={'key':'control + 3','command':'custom.third','when':'editorFocus'}
        self.write(self.home/'.t3/userdata/keybindings.json',[alias,override,scoped])
        bindings={p.name:a for p,_,a in self.setup.planned_t3({'role':'headless'})}['keybindings.json']
        self.assertNotIn({'key':modifier+'+2','command':'thread.jump.2'},bindings)
        self.assertLess(bindings.index({'key':modifier+'+3','command':'thread.jump.3'}),bindings.index(scoped))
        self.assertEqual(self.setup.t3_chord('Shift+Option+K'),self.setup.t3_chord('alt+shift+k'))
        self.assertEqual(self.setup.t3_chord('mod+k'),self.setup.t3_chord('cmd+k' if sys.platform=='darwin' else 'ctrl+k'))
    def test_toml_dotted_keys_get_dotted_siblings(self):
        import tomllib
        text='model = "a"\nfeatures . "hooks" = false\n\n[tui]\nx = 1\n'
        out=self.setup.merge_toml(text,{'features':{'hooks':True,'realtime_conversation':True}})
        self.assertNotIn('[features]',out);self.assertEqual(out.count('['),1)
        self.assertEqual(tomllib.loads(out),{'model':'a','features':{'hooks':True,'realtime_conversation':True},'tui':{'x':1}})
        self.assertIn('features.realtime_conversation = true',out)
    def test_legacy_mixed_setup_t3_commands_are_retired(self):
        legacy=load('legacy',SOURCE/'dot_local/bin/executable_claude-mixed-setup')
        with self.assertRaisesRegex(ValueError,'no longer manages T3'):legacy.planned_t3({})
        def forbidden(*a,**k):raise AssertionError('retired route must not install or write')
        legacy.install_packages=legacy.ensure_runtime=legacy.machine_settings=forbidden
        for route in ('--install','--t3-diff','--apply-t3-changes'):
            with patch.object(sys,'argv',['claude-mixed-setup',route]),self.assertRaises(SystemExit),contextlib.redirect_stderr(io.StringIO()):legacy.main()
    def test_proxy_guard_detects_process_and_endpoint(self):
        guard=load('guard',SOURCE/'dot_local/bin/executable_cpapi');guard.ROOT=self.root
        with patch.object(guard.subprocess,'run',return_value=types.SimpleNamespace(stdout='/usr/bin/CLIProxyAPI\n')):
            with self.assertRaisesRegex(ValueError,'stopped'):guard.require_proxy_stopped()
        with patch.object(guard.subprocess,'run',return_value=types.SimpleNamespace(stdout='')),patch.object(guard.socket,'create_connection',side_effect=ConnectionRefusedError):guard.require_proxy_stopped()
        with patch.object(guard.subprocess,'run',return_value=types.SimpleNamespace(stdout='')),patch.object(guard.socket,'create_connection'):
            with self.assertRaisesRegex(ValueError,'listening'):guard.require_proxy_stopped()
    def test_legacy_launchers_retained_before_migration(self):
        removals=(SOURCE/'.chezmoiremove').read_text().splitlines()
        for name in ('claude-t3-mixed','claude-mixed-a','claude-mixed-b','claude-personal','claude-work','claude-mixed-setup'):
            self.assertNotIn('.local/bin/'+name,removals)
            self.assertTrue(any((SOURCE/'dot_local/bin'/prefix).exists() for prefix in ('executable_'+name,'symlink_'+name)))
    def test_oauth_config_override_rejected(self):
        with self.assertRaisesRegex(ValueError,'staged configuration'):self.cli('login','backup','-config','unsafe')
    def oauth(self,provider,name):
        def run(args,check):
            config=self.pool.read(Path(args[args.index('-config')+1]));self.write(Path(config['auth-dir'])/'oauth.json',self.auth(name,provider))
        return run
    def test_new_login_needs_no_proxy_stop_and_never_replaces_a_file(self):
        def refuse(): raise AssertionError('New account must not stop the proxy')
        self.pool.require_proxy_stopped = refuse
        with patch.object(self.pool.shutil, 'which', return_value='/fixture/proxy'), patch.object(self.pool.subprocess, 'run', side_effect=self.oauth('claude', 'backup')), patch.object(sys, 'argv', ['cpapi', 'login', 'backup']):
            with contextlib.redirect_stdout(io.StringIO()): self.pool.main()
        account = self.pool.inventory()['accounts']['backup']
        path = self.root/'auth'/account['auth_file']
        original = path.read_bytes()
        with self.assertRaises(FileExistsError): self.pool.save(path, {'replace':True}, exclusive=True)
        self.assertEqual(path.read_bytes(), original)
        with patch.object(sys, 'argv', ['cpapi', 'login', 'backup']):
            with self.assertRaisesRegex(ValueError, 'Changing existing credentials'): self.pool.main()

    def test_staged_oauth_for_each_provider_and_refresh_filename(self):
        for provider in ('claude','codex','xai'):
            name='new-'+provider;self.cli('add',name,provider)
            with patch.object(self.pool.shutil,'which',return_value='/fixture/proxy'),patch.object(self.pool.subprocess,'run',side_effect=self.oauth(provider,name)):
                self.cli('login',name);filename=self.pool.inventory()['accounts'][name]['auth_file'];self.cli('login',name)
            self.assertEqual(filename,self.pool.inventory()['accounts'][name]['auth_file'])
            self.assertFalse((self.home/'.t3').exists())
    def test_backup_login_and_duplicate_identity_rejection(self):
        with patch.object(self.pool.shutil,'which',return_value='/fixture/proxy'),patch.object(self.pool.subprocess,'run',side_effect=self.oauth('claude','backup')):self.cli('login','backup')
        self.assertEqual(self.pool.inventory()['accounts']['backup']['state'],'active')
        with patch.object(self.pool.shutil,'which',return_value='/fixture/proxy'),patch.object(self.pool.subprocess,'run',side_effect=self.oauth('claude','a')):
            with self.assertRaisesRegex(ValueError,'already exists'):self.cli('login','backup')
    def test_native_provider_login_aliases_work_on_fresh_inventory(self):
        for alias,provider in [('openai','codex'),('grok','xai')]:
            with patch.object(self.pool.shutil,'which',return_value='/fixture/proxy'),patch.object(self.pool.subprocess,'run',side_effect=self.oauth(provider,provider)):
                self.cli('login',alias)
            self.assertEqual(self.pool.inventory()['accounts'][provider]['state'],'active')
    def test_failed_oauth_changes_nothing(self):
        import subprocess
        with patch.object(self.pool.shutil,'which',return_value='/fixture/proxy'),patch.object(self.pool.subprocess,'run',side_effect=subprocess.CalledProcessError(1,[])):
            with self.assertRaises(subprocess.CalledProcessError):self.cli('login','backup')
        self.assertFalse((self.root/'accounts.json').exists())
    def test_native_providers_adopted_without_metadata_loss(self):
        auth=self.auth('c','codex');auth['custom']='preserve';self.write(self.root/'auth/codex-original.json',auth);self.pool.migrate_accounts(True)
        self.assertEqual(self.pool.inventory()['accounts']['codex']['auth_file'],'codex-original.json');self.assertEqual(self.pool.read(self.root/'auth/codex-original.json')['custom'],'preserve')


if __name__=='__main__':unittest.main()
