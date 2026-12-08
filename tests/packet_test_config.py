"""Synthetic identities; packet tests never read installation credentials."""
from contextlib import ExitStack
from unittest.mock import patch

def activate():
    import probe_forwarder,cached_s3_nat,mini_l2_ingress
    stack=ExitStack()
    for module in (probe_forwarder,cached_s3_nat,mini_l2_ingress):
        values={k:v for k,v in {'MINI_IP':'192.168.50.10','PC_IP':'192.168.50.20','MINI_MAC':'02:00:00:00:00:10','ROUTER_IP':'192.168.50.1','ROUTER_MAC':'02:00:00:00:00:01'}.items() if hasattr(module,k)}
        stack.enter_context(patch.multiple(module,**values))
    return stack
