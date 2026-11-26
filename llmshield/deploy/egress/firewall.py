"""Network-namespace egress policy. No application secrets, no Docker socket."""
import ipaddress
import json
import os
from pathlib import Path
import socket
import subprocess
import time


def rule(binary: str, *args: str) -> None:
    subprocess.run([binary, '-w', '5', *args], check=True, stdout=subprocess.DEVNULL)


def configure() -> None:
    mode = os.environ.get('EGRESS_MODE', 'public')
    if mode not in {'public', 'endpoints'}:
        raise ValueError('Unknown egress mode')
    destinations = []
    for host, port in json.loads(os.environ.get('EGRESS_ENDPOINTS', '[]')):
        for row in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
            destinations.append((ipaddress.ip_address(row[4][0]), str(port)))
    for binary, version in (('iptables', 4), ('ip6tables', 6)):
        # The kernel default stays DROP even while the small allowlist refreshes.
        rule(binary, '-P', 'OUTPUT', 'DROP')
        subprocess.run([binary, '-w', '5', '-N', 'LLMSHIELD_EGRESS'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        exists = subprocess.run([binary, '-w', '5', '-C', 'OUTPUT', '-j', 'LLMSHIELD_EGRESS'],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if exists.returncode:
            rule(binary, '-I', 'OUTPUT', '1', '-j', 'LLMSHIELD_EGRESS')
        rule(binary, '-F', 'LLMSHIELD_EGRESS')
        def allow(*args):
            rule(binary, '-A', 'LLMSHIELD_EGRESS', *args)
        allow('-m', 'conntrack', '--ctstate', 'ESTABLISHED,RELATED', '-j', 'ACCEPT')
        allow('-o', 'lo', '-j', 'ACCEPT')
        # Docker's embedded resolver is local; external DNS is not permitted.
        if version == 4:
            for protocol in ('udp', 'tcp'):
                allow('-d', '127.0.0.11', '-p', protocol, '--dport', '53', '-j', 'ACCEPT')
        if mode == 'endpoints':
            for address, port in set(destinations):
                if address.version == version:
                    allow('-d', str(address), '-p', 'tcp', '--dport', port, '-j', 'ACCEPT')
        elif version == 4:
            for subnet in ('0.0.0.0/8','10.0.0.0/8','100.64.0.0/10','127.0.0.0/8',
                           '169.254.0.0/16','172.16.0.0/12','192.0.0.0/24','192.0.2.0/24',
                           '192.168.0.0/16','198.18.0.0/15','198.51.100.0/24',
                           '203.0.113.0/24','224.0.0.0/4','240.0.0.0/4'):
                allow('-d', subnet, '-j', 'REJECT')
            allow('-p', 'tcp', '-m', 'multiport', '--dports', '80,443', '-j', 'ACCEPT')
        else:
            for subnet in ('2001::/32', '2001:db8::/32', '2002::/16'):
                allow('-d', subnet, '-j', 'REJECT')
            allow('-d', '2000::/3', '-p', 'tcp', '-m', 'multiport', '--dports', '80,443', '-j', 'ACCEPT')


while True:
    configure()
    Path('/tmp/ready').touch()
    time.sleep(15)
