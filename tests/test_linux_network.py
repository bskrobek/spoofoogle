import unittest
from linux_network import validate,rules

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
