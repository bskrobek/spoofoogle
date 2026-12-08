"""Explicitly restore only a selected local speaker mapping; no import side effects."""
import argparse
from pathlib import Path

def main():
 parser=argparse.ArgumentParser(description=__doc__);group=parser.add_mutually_exclusive_group(required=True)
 group.add_argument('--key');group.add_argument('--legacy',action='store_true');args=parser.parse_args()
 root=Path(__file__).resolve().parent
 from network_environment import load
 network=load(root,require_legacy=args.legacy)
 if args.key:
  from device_onboarding import profile_path
  from panel_data import read_json
  from device_test_worker import restore_network
  restore_network(read_json(profile_path(root,args.key),{}),network)
 else:
  from scapy.all import ARP,Ether,sendp
  packet=Ether(src=network['router_mac'],dst=network['mini_mac'])/ARP(op=2,psrc=network['router_ip'],hwsrc=network['router_mac'],pdst=network['mini_ip'],hwdst=network['mini_mac'])
  sendp(packet,iface=network['interface'],count=5,inter=.2,verbose=False)
 print('Selected speaker router mapping restored')

if __name__=='__main__':main()
