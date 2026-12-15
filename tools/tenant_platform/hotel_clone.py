"""Offline operator-run PostgreSQL clone with consistent snapshot reconciliation.

Credentials are read via private libpq service and password files, never CLI
connection strings. Source is read-only. Target must be a new empty database.
"""
import argparse
from contextlib import closing
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
from uuid import UUID

SERVICE=re.compile(r'[a-zA-Z0-9_-]{1,64}\Z')
HEX=re.compile(r'[0-9a-f]{64}\Z')

def private_file(path):
    p=Path(path)
    if p.is_symlink() or not stat.S_ISREG(p.stat().st_mode) or p.stat().st_mode & 0o077:
        raise ValueError('Use private regular files with mode 0600.')
    return p.resolve()

def private_dir(path):
    p=Path(path)
    if p.is_symlink() or not p.is_dir() or p.stat().st_mode & 0o077:
        raise ValueError('Use a private directory with mode 0700.')
    return p.resolve()

def write_private(path,data):
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    with os.fdopen(fd,'w') as stream:stream.write(data)

def sha_file(path):
    digest=hashlib.sha256()
    with open(path,'rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):digest.update(chunk)
    return digest.hexdigest()

def environment(service_file,pass_file,service):
    if not SERVICE.fullmatch(service):raise ValueError('Invalid PostgreSQL service name.')
    # Do not allow inherited PGHOST, PGPASSWORD, PGOPTIONS, etc. to
    # silently override an explicitly reviewed service definition.
    env={k:v for k,v in os.environ.items() if not k.startswith('PG')}
    env.update(PGSERVICEFILE=str(private_file(service_file)),PGPASSFILE=str(private_file(pass_file)),PGSERVICE=service,PGCONNECT_TIMEOUT='10')
    return env

def connect_service(env,readonly):
    import psycopg
    # Explicit servicefile parameters are not accepted by libpq. The calling
    # process uses the same reviewed environment for psycopg and pg tools.
    os.environ.update({k:v for k,v in env.items() if k.startswith('PG')})
    for k in list(os.environ):
        if k.startswith('PG') and k not in env:os.environ.pop(k)
    conn=psycopg.connect('',connect_timeout=10)
    conn.execute('BEGIN ISOLATION LEVEL REPEATABLE READ '+('READ ONLY' if readonly else 'READ WRITE'))
    conn.execute("SET LOCAL TIME ZONE 'UTC'")
    conn.execute("SET LOCAL DateStyle TO 'ISO, YMD'")
    conn.execute("SET LOCAL IntervalStyle TO 'postgres'")
    conn.execute("SET LOCAL extra_float_digits TO 3")
    conn.execute("SET LOCAL bytea_output TO 'hex'")
    conn.execute("SET LOCAL lock_timeout TO '10s'")
    conn.execute("SET LOCAL search_path TO pg_catalog")
    return conn

def dbname(conn):
    return conn.execute('SELECT current_database()').fetchone()[0]

def table_names(conn):
    # Only the supported application layout. Reject extra user schemas
    # rather than silently omitting their data.
    extra=conn.execute("""SELECT n.nspname FROM pg_namespace n
        WHERE n.nspname NOT IN ('public','information_schema')
        AND n.nspname NOT LIKE 'pg_%' ORDER BY 1""").fetchall()
    if extra:raise ValueError('Unexpected non-public schema; manual migration review required.')
    unsupported=conn.execute("""SELECT relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='public' AND c.relkind IN ('f','m','p')""").fetchall()
    if unsupported:raise ValueError('Foreign, materialized or partitioned relations require manual review.')
    return [r[0] for r in conn.execute("""SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='public' AND c.relkind='r' ORDER BY c.relname COLLATE "C" """)]

def inventory(conn):
    from psycopg import sql
    result={}
    for i,name in enumerate(table_names(conn)):
        # Order by canonical row text using C collation. Hash a length-framed
        # multiset, including duplicates, NULLs and every column, without
        # returning personal data to logs or the manifest.
        query=sql.SQL('SELECT row_to_json(t)::text FROM {} t ORDER BY (row_to_json(t)::text) COLLATE "C"').format(sql.Identifier('public',name))
        digest=hashlib.sha256();count=0
        with conn.cursor(name='axis_reconcile_'+str(i)) as cursor:
            cursor.execute(query)
            for (value,) in cursor:
                data=value.encode('utf-8')
                digest.update(len(data).to_bytes(8,'big'));digest.update(data);count+=1
        result[name]={'rows':count,'sha256':digest.hexdigest()}
    return result

def compare(expected,actual):
    missing=sorted(set(expected)-set(actual));extra=sorted(set(actual)-set(expected))
    changed=sorted(k for k in expected.keys()&actual.keys() if expected[k]!=actual[k])
    if missing or extra or changed:raise ValueError('Reconciliation failed; missing='+','.join(missing)+' extra='+','.join(extra)+' changed='+','.join(changed))

def run(args,env):
    subprocess.run(args,env=env,check=True,timeout=7200)

def clone(*,tenant,source,target,service_file,pass_file,output):
    if str(UUID(tenant))!=tenant:raise ValueError('Canonical tenant UUID required.')
    if source==target:raise ValueError('Source and target services must differ.')
    root=private_dir(output)
    archive=root/'hotel.pgcustom';manifest=root/'reconciliation.json'
    if archive.exists() or manifest.exists() or archive.is_symlink() or manifest.is_symlink():raise ValueError('Use a fresh private output directory; existing evidence is never overwritten.')
    senv=environment(service_file,pass_file,source);tenv=environment(service_file,pass_file,target)
    target_name='axis_'+tenant.replace('-','')
    # Test the target before reading the source. No CREATE/DROP DATABASE
    # or --clean operation is ever issued by this tool.
    with closing(connect_service(tenv,True)) as conn:
        if dbname(conn)!=target_name or table_names(conn) or conn.execute("SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relkind IN ('S','v') LIMIT 1").fetchone():
            raise ValueError('Target must be the dedicated new empty tenant database.')
    with closing(connect_service(senv,True)) as conn:
        source_name=dbname(conn)
        if source_name==target_name:raise ValueError('Source database name must differ from the new tenant database.')
        names=table_names(conn)
        if not {'django_migrations','organization_hotel','accounts_user','departments_branch'}.issubset(names):raise ValueError('Source does not look like a hotel installation.')
        if 'organization_tenantinstallation' in names and conn.execute('SELECT 1 FROM public.organization_tenantinstallation LIMIT 1').fetchone():
            raise ValueError('Source already has a tenant binding; use a separate tenant migration procedure.')
        snapshot=conn.execute('SELECT pg_export_snapshot()').fetchone()[0]
        before=inventory(conn)
        # Exclusive creation and restrictive permissions before pg_dump writes.
        fd=os.open(archive,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
        run(['pg_dump','--format=custom','--no-owner','--no-privileges','--snapshot='+snapshot,'--file='+str(archive)],senv)
        conn.rollback()
    archive_hash=sha_file(archive)
    # Reconfirm target is empty immediately before restore. External
    # infrastructure must keep the target isolated from all other writers.
    with closing(connect_service(tenv,True)) as conn:
        if dbname(conn)!=target_name or table_names(conn):raise ValueError('Target changed before restore.')
    run(['pg_restore','--single-transaction','--exit-on-error','--no-owner','--no-privileges','--dbname=service='+target,str(archive)],tenv)
    with closing(connect_service(tenv,True)) as conn:
        if dbname(conn)!=target_name:raise ValueError('Unexpected restored database.')
        after=inventory(conn)
    compare(before,after)
    if sha_file(archive)!=archive_hash:raise ValueError('Archive changed after restoration.')
    report={'version':1,'kind':'hotel_shadow_copy','tenant_id':tenant,'source_database':source_name,'target_database':target_name,
        'archive_sha256':archive_hash,'tables':before,'verified_at':datetime.now(timezone.utc).isoformat()}
    write_private(manifest,json.dumps(report,indent=2,sort_keys=True)+'\n')
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('tenant','source','target','service-file','pass-file','output'):p.add_argument('--'+key,required=True)
    args=p.parse_args()
    # Ensure the pg tools' temporary artifacts are private too.
    os.umask(0o077)
    try:
        r=clone(tenant=args.tenant,source=args.source,target=args.target,service_file=args.service_file,pass_file=args.pass_file,output=args.output)
        print('Shadow restore verified: '+str(len(r['tables']))+' tables; '+str(sum(v['rows'] for v in r['tables'].values()))+' rows. Source not modified.')
    except (ValueError,OSError,subprocess.SubprocessError) as exc:p.exit(1,'Clone stopped; preserve existing private evidence and do not publish the target. '+str(exc)+'\n')

if __name__=='__main__':main()
