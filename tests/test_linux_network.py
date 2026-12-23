import os,subprocess,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import Mock,patch
import linux_network
from linux_network import (
    LOCAL_V4,
    _iptables_bin,
    _iptables_chains,
    install_iptables,
    iptables,
    nft_supported,
    remove_iptables,
    remove_rules,
    rules,
    status_iptables,
    validate,
)

class LinuxNetworkTests(unittest.TestCase):
    def config(self):
        return {'interface':'ens18','local_ip':'192.168.50.56','mini_ip':'192.168.50.53',
            'mini_mac':'02:00:00:00:00:10','router_ip':'192.168.50.1','router_mac':'02:00:00:00:00:01'}

    def test_nat_and_drop_are_scoped_to_mini_and_interface(self):
        text=rules(self.config())
        self.assertEqual(text.count('ip saddr 192.168.50.53'),2)
        self.assertEqual(text.count('iifname "ens18"'),2)
        self.assertIn('tcp dport { 80, 443 }',text)
        self.assertIn('ip daddr != @local_v4',text)
        self.assertNotIn('flush ruleset',text)

    def test_invalid_interface_or_address_never_enters_nft_script(self):
        for key,value in [('interface','ens18"; flush ruleset'),('mini_ip','8.8.8.8'),
                          ('router_mac','bad'),('local_ip','192.168.50.53')]:
            config=self.config();config[key]=value
            with self.assertRaises(ValueError):validate(config)

    def test_iptables_bin_prefers_iptables_legacy(self):
        def fake_is_file(path):
            return str(path) in ('/usr/sbin/iptables-legacy','/usr/sbin/iptables')
        with patch.object(Path,'is_file',autospec=True,side_effect=fake_is_file):
            self.assertEqual(_iptables_bin(),'/usr/sbin/iptables-legacy')

        def sbin_legacy_only(path):
            return str(path)=='/sbin/iptables-legacy'
        with patch.object(Path,'is_file',autospec=True,side_effect=sbin_legacy_only):
            self.assertEqual(_iptables_bin(),'/sbin/iptables-legacy')

        with patch.object(Path,'is_file',autospec=True,return_value=False), \
             patch('linux_network.shutil.which',side_effect=lambda name:'/opt/bin/iptables-legacy' if name=='iptables-legacy' else None):
            self.assertEqual(_iptables_bin(),'/opt/bin/iptables-legacy')

        with patch.object(Path,'is_file',autospec=True,return_value=False), \
             patch('linux_network.shutil.which',side_effect=lambda name:'/opt/bin/iptables' if name=='iptables' else None):
            self.assertEqual(_iptables_bin(),'/opt/bin/iptables')

    def test_nft_supported_handles_available_unavailable_and_missing_binary(self):
        with patch('linux_network.nft',return_value=subprocess.CompletedProcess(['nft'],0,'','')):
            self.assertTrue(nft_supported())
        with patch('linux_network.nft',return_value=subprocess.CompletedProcess(['nft'],1,'','Operation not supported')):
            self.assertFalse(nft_supported())
        with patch('linux_network.nft',side_effect=FileNotFoundError('nft not found')):
            self.assertFalse(nft_supported())

    def test_iptables_sets_xtables_lockfile_for_non_root_and_preserves_existing(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_root=Path(tmp)/'app'
            fake_root.mkdir()
            expected_lock=str(Path(tmp)/'runtime/xtables.lock')
            clean_env={k:v for k,v in os.environ.items() if k!='XTABLES_LOCKFILE'}
            with patch.object(linux_network,'ROOT',fake_root), \
                 patch('linux_network._iptables_bin',return_value='/usr/sbin/iptables-legacy'), \
                 patch.dict(os.environ,clean_env,clear=True), \
                 patch('linux_network.os.geteuid',return_value=1000,create=True), \
                 patch('linux_network.subprocess.run',return_value=subprocess.CompletedProcess(['iptables'],0,'','')) as run_mock:
                iptables(['-t','nat','-L'])
            args,kwargs=run_mock.call_args
            self.assertEqual(args[0],['/usr/sbin/iptables-legacy','-w','5','-t','nat','-L'])
            self.assertEqual(kwargs['env']['XTABLES_LOCKFILE'],expected_lock)
            self.assertTrue((Path(tmp)/'runtime').is_dir())

            # Existing XTABLES_LOCKFILE is preserved untouched
            with patch.object(linux_network,'ROOT',fake_root), \
                 patch('linux_network._iptables_bin',return_value='/usr/sbin/iptables-legacy'), \
                 patch.dict(os.environ,{**clean_env,'XTABLES_LOCKFILE':'/custom/xtables.lock'},clear=True), \
                 patch('linux_network.os.geteuid',return_value=1000,create=True), \
                 patch('linux_network.subprocess.run',return_value=subprocess.CompletedProcess(['iptables'],0,'','')) as run_mock:
                iptables(['-L'])
            self.assertEqual(run_mock.call_args.kwargs['env']['XTABLES_LOCKFILE'],'/custom/xtables.lock')

            # Root user does not override XTABLES_LOCKFILE
            with patch.object(linux_network,'ROOT',fake_root), \
                 patch('linux_network._iptables_bin',return_value='/usr/sbin/iptables-legacy'), \
                 patch.dict(os.environ,clean_env,clear=True), \
                 patch('linux_network.os.geteuid',return_value=0,create=True), \
                 patch('linux_network.subprocess.run',return_value=subprocess.CompletedProcess(['iptables'],0,'','')) as run_mock:
                iptables(['-L'])
            self.assertNotIn('XTABLES_LOCKFILE',run_mock.call_args.kwargs['env'])

    def test_install_iptables_creates_scoped_nat_and_filter_chains_in_order(self):
        table='mini_device_0123456789abcdef'
        nat_chain,fwd_chain=_iptables_chains(table)
        self.assertLessEqual(len(nat_chain),28)
        self.assertLessEqual(len(fwd_chain),28)
        calls=[]
        def fake_ipt(arguments,check=True):
            calls.append(list(arguments))
            return subprocess.CompletedProcess(['iptables'],0,'','')
        with patch('linux_network.iptables',side_effect=fake_ipt):
            install_iptables(table,'ens18','192.168.50.53','192.168.50.56',9453,10453)

        nat_new_idx=calls.index(['-t','nat','-N',nat_chain])
        host_443_idx=calls.index(['-t','nat','-A',nat_chain,'-d','192.168.50.56','-p','tcp','--dport','443','-j','REDIRECT','--to-ports','9453'])
        host_80_idx=calls.index(['-t','nat','-A',nat_chain,'-d','192.168.50.56','-p','tcp','--dport','80','-j','REDIRECT','--to-ports','10453'])
        first_local_nat_idx=calls.index(['-t','nat','-A',nat_chain,'-d',LOCAL_V4[0],'-j','RETURN'])
        wan_443_idx=calls.index(['-t','nat','-A',nat_chain,'-p','tcp','--dport','443','-j','REDIRECT','--to-ports','9453'])
        wan_80_idx=calls.index(['-t','nat','-A',nat_chain,'-p','tcp','--dport','80','-j','REDIRECT','--to-ports','10453'])
        self.assertLess(nat_new_idx,host_443_idx)
        self.assertLess(host_443_idx,host_80_idx)
        self.assertLess(host_80_idx,first_local_nat_idx)
        self.assertLess(first_local_nat_idx,wan_443_idx)
        self.assertLess(wan_443_idx,wan_80_idx)
        self.assertIn(['-t','nat','-I','PREROUTING','1','-i','ens18','-s','192.168.50.53','-j',nat_chain],calls)

        self.assertIn(['-t','filter','-N',fwd_chain],calls)
        for cidr in LOCAL_V4:
            self.assertIn(['-t','filter','-A',fwd_chain,'-d',cidr,'-j','RETURN'],calls)
        self.assertIn(['-t','filter','-A',fwd_chain,'-j','DROP'],calls)
        self.assertIn(['-t','filter','-I','FORWARD','1','-i','ens18','-s','192.168.50.53','-j',fwd_chain],calls)

    def test_install_iptables_rolls_back_on_error(self):
        table='mini_test_53'
        nat_chain,fwd_chain=_iptables_chains(table)
        calls=[]
        def flaky_ipt(arguments,check=True):
            calls.append(list(arguments))
            if arguments[:3]==['-t','filter','-N']:
                raise subprocess.CalledProcessError(1,['iptables'])
            return subprocess.CompletedProcess(['iptables'],0,'','')
        with patch('linux_network.iptables',side_effect=flaky_ipt):
            with self.assertRaises(subprocess.CalledProcessError):
                install_iptables(table,'ens18','192.168.50.53','192.168.50.56',9453,10453)
        # Cleanup runs after failure (second flush/delete of nat_chain)
        self.assertGreaterEqual(calls.count(['-t','nat','-F',nat_chain]),2)
        self.assertGreaterEqual(calls.count(['-t','nat','-X',nat_chain]),2)

    def test_remove_iptables_deletes_matching_jumps_and_chains(self):
        table='mini_test_53'
        nat_chain,fwd_chain=_iptables_chains(table)
        calls=[]
        def fake_ipt(arguments,check=True):
            calls.append(list(arguments))
            if arguments==['-t','nat','-S','PREROUTING']:
                stdout=(
                    '-P PREROUTING ACCEPT\n'
                    f'-A PREROUTING -s 192.168.50.53/32 -i ens18 -j {nat_chain}\n'
                    '-A PREROUTING -s 192.168.50.99/32 -i ens18 -j OTHER_CHAIN\n'
                )
                return subprocess.CompletedProcess(['iptables'],0,stdout,'')
            if arguments==['-t','filter','-S','FORWARD']:
                stdout=f'-P FORWARD ACCEPT\n-A FORWARD -s 192.168.50.53/32 -i ens18 -j {fwd_chain}\n'
                return subprocess.CompletedProcess(['iptables'],0,stdout,'')
            return subprocess.CompletedProcess(['iptables'],0,'','')
        with patch('linux_network.iptables',side_effect=fake_ipt):
            remove_iptables(table)
        self.assertIn(['-t','nat','-D','PREROUTING','-s','192.168.50.53/32','-i','ens18','-j',nat_chain],calls)
        self.assertNotIn(['-t','nat','-D','PREROUTING','-s','192.168.50.99/32','-i','ens18','-j','OTHER_CHAIN'],calls)
        self.assertIn(['-t','nat','-F',nat_chain],calls)
        self.assertIn(['-t','nat','-X',nat_chain],calls)
        self.assertIn(['-t','filter','-D','FORWARD','-s','192.168.50.53/32','-i','ens18','-j',fwd_chain],calls)
        self.assertIn(['-t','filter','-F',fwd_chain],calls)
        self.assertIn(['-t','filter','-X',fwd_chain],calls)

    def test_remove_rules_and_iptables_tolerate_missing_binaries(self):
        with patch('linux_network.nft',side_effect=FileNotFoundError('no nft')), \
             patch('linux_network.iptables',side_effect=FileNotFoundError('no iptables')):
            remove_rules()

    def test_status_iptables_parses_redirect_and_drop_counters(self):
        table='mini_test_53'
        nat_chain,fwd_chain=_iptables_chains(table)
        nat_out=(
            f'Chain {nat_chain} (1 references)\n'
            '    pkts      bytes target     prot opt in     out     source               destination\n'
            '      12        720 REDIRECT   tcp  --  *      *       0.0.0.0/0            192.168.50.56        tcp dpt:443 redir ports 9453\n'
            '       5        300 RETURN     all  --  *      *       0.0.0.0/0            192.168.0.0/16\n'
            '      34       2040 REDIRECT   tcp  --  *      *       0.0.0.0/0            0.0.0.0/0            tcp dpt:443 redir ports 9453\n'
        )
        fwd_out=(
            f'Chain {fwd_chain} (1 references)\n'
            '    pkts      bytes target     prot opt in     out     source               destination\n'
            '       2        120 RETURN     all  --  *      *       0.0.0.0/0            192.168.0.0/16\n'
            '      99       5940 DROP       all  --  *      *       0.0.0.0/0            0.0.0.0/0\n'
        )
        def fake_ipt(arguments,check=True):
            if arguments[1]=='nat':return subprocess.CompletedProcess(['iptables'],0,nat_out,'')
            return subprocess.CompletedProcess(['iptables'],0,fwd_out,'')
        with patch('linux_network.iptables',side_effect=fake_ipt):
            present,summary=status_iptables(table)
        self.assertTrue(present)
        self.assertEqual(summary,[
            {'chain':'prerouting','packets':12},
            {'chain':'prerouting','packets':34},
            {'chain':'forward','packets':99},
        ])

        with patch('linux_network.iptables',return_value=subprocess.CompletedProcess(['iptables'],1,'','No chain')):
            present,summary=status_iptables(table)
        self.assertFalse(present)
        self.assertEqual(summary,[])

    def test_restore_network_cleans_up_iptables_even_without_nft(self):
        import device_test_worker
        profile={'ip':'192.168.50.54','mac':'02:00:00:00:00:11','model':'Google Nest Mini','network_table':'mini_test_54'}
        network={**self.config(),'subnet':'192.168.50.0/24'}
        fake_link=Mock()
        fake_packet=Mock()
        fake_ether=Mock(return_value=Mock(__truediv__=Mock(return_value=fake_packet)))
        fake_scapy_all=types.SimpleNamespace(
            Ether=fake_ether,
            ARP=Mock(return_value=Mock()),
            conf=types.SimpleNamespace(L2socket=Mock(return_value=fake_link)),
            get_if_hwaddr=Mock(return_value='02:00:00:00:00:99'),
        )
        fake_scapy=types.SimpleNamespace(all=fake_scapy_all)
        with patch.dict(sys.modules,{'scapy':fake_scapy,'scapy.all':fake_scapy_all}), \
             patch('linux_network.nft',side_effect=FileNotFoundError('no nft')), \
             patch('linux_network.remove_iptables') as remove_mock, \
             patch('device_test_worker.time.sleep'):
            device_test_worker.restore_network(profile,network)
        remove_mock.assert_called_once_with('mini_test_54')
        self.assertEqual(fake_link.send.call_count,5)
        fake_link.close.assert_called_once()
