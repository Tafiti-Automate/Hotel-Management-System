#!/usr/bin/env python3
"""Create local-only secrets without overwriting any existing environment file."""
import argparse
import ipaddress
import os
from pathlib import Path
import re
import secrets


def configuration(host,bind):
    if not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*\.test',host):
        raise ValueError('Use a dedicated local .test hostname, e.g. axis-retail.test.')
    address=ipaddress.IPv4Address(bind)
    private=any(address in ipaddress.IPv4Network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))
    if not private:raise ValueError('Use a private RFC1918 IPv4 address assigned to the local server.')
    return {
        'AXIS_LAN_HOST':host,'AXIS_LAN_BIND':str(address),
        'AXIS_DB_PASSWORD':secrets.token_hex(32),
        'AXIS_DJANGO_SECRET':secrets.token_hex(48),
        'AXIS_AUDIT_SECRET':secrets.token_hex(48),
        'AXIS_RETAIL_CASH_PILOT':'0','AXIS_RETAIL_FEFO_PILOT':'0',
        'AXIS_RETAIL_REFUND_PILOT':'0','AXIS_RETAIL_STOCK_RECOVERY':'0',
        'AXIS_RETAIL_FISCAL_POLICY':'internal_test','AXIS_RETAIL_CASH_PAYMENT_METHOD':'',
    }


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host',required=True)
    parser.add_argument('--bind',required=True)
    args=parser.parse_args()
    values=configuration(args.host,args.bind)
    path=Path(__file__).with_name('.env')
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as stream:
        stream.write(''.join(f'{k}={v}\n' for k,v in values.items()))
    print('Created private local configuration. Selling is disabled.')


if __name__=='__main__':
    main()
