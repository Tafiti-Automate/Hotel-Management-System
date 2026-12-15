"""Record evidence for an existing hotel. No database or routing writes."""
import argparse
from contextlib import closing
import json
from pathlib import Path
from registry import connect,now,selected_preset
from hotel_clone import private_file,sha_file,HEX

def record_shadow(db,slug,manifest,archive,operator):
    manifest=private_file(manifest);archive=private_file(archive)
    if not operator.strip():raise ValueError('Operator required.')
    data=json.loads(manifest.read_text())
    required={'version','kind','tenant_id','source_database','target_database','archive_sha256','tables','verified_at'}
    if not isinstance(data,dict) or set(data)!=required or data['version']!=1 or data['kind']!='hotel_shadow_copy' or not HEX.fullmatch(data['archive_sha256']) or sha_file(archive)!=data['archive_sha256']:
        raise ValueError('Invalid reconciliation evidence or archive checksum mismatch.')
    tables=data['tables']
    if not isinstance(tables,dict) or not {'django_migrations','organization_hotel','accounts_user','departments_branch'}.issubset(tables) or any(not isinstance(v,dict) or set(v)!={'rows','sha256'} or type(v['rows']) is not int or v['rows']<0 or not HEX.fullmatch(v['sha256']) for v in tables.values()):
        raise ValueError('Invalid table reconciliation evidence.')
    with db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute('SELECT * FROM tenant WHERE slug=?',(slug,)).fetchone()
        if not row or row['state']!='pending' or row['industry']!='hotel' or selected_preset(row)!='hotel_full' or row['id']!=data['tenant_id'] or data['target_database']!='axis_'+row['id'].replace('-','') or data['source_database']==data['target_database']:
            raise ValueError('Evidence must belong to a pending full-hospitality workspace.')
        if db.execute('SELECT 1 FROM provisioning WHERE tenant_id=?',(row['id'],)).fetchone():raise ValueError('New-client provisioning and hotel adoption cannot be combined.')
        digest=sha_file(manifest);stamp=now()
        db.execute('INSERT INTO hotel_adoption VALUES (?,?,?,?,?,?,?,?)',(row['id'],digest,data['archive_sha256'],len(tables),sum(v['rows'] for v in tables.values()),'shadow_verified','Backup restoration and table content reconciliation recorded.',stamp))
        db.execute('INSERT INTO event(tenant_id,action,operator,evidence,happened_at) VALUES (?,?,?,?,?)',(row['id'],'hotel_shadow_verified',operator,digest,stamp))
        return digest

def review(db,slug,digest,operator,evidence,checks):
    # Review is an explicit human attestation, not a claim of automatic tests.
    if not operator.strip() or not 50<=len(evidence.strip())<=1000 or set(checks)!={'write_freeze','final_reconciliation','audit_chain','media','auth','financial_acceptance','rollback'}:raise ValueError('All cutover checks and detailed supporting evidence required.')
    with db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute('SELECT t.id,t.state,a.manifest_sha256,a.state AS adoption_state FROM tenant t JOIN hotel_adoption a ON a.tenant_id=t.id WHERE t.slug=?',(slug,)).fetchone()
        if not row or row['state']!='pending' or row['adoption_state']!='shadow_verified' or row['manifest_sha256']!=digest:raise ValueError('Review must match the verified shadow evidence.')
        stamp=now()
        db.execute("UPDATE hotel_adoption SET state='cutover_reviewed',evidence=?,updated_at=? WHERE tenant_id=?",(evidence.strip(),stamp,row['id']))
        db.execute('INSERT INTO event(tenant_id,action,operator,evidence,happened_at) VALUES (?,?,?,?,?)',(row['id'],'hotel_cutover_reviewed',operator,evidence.strip(),stamp))

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--registry',required=True);p.add_argument('--operator',required=True)
    sub=p.add_subparsers(dest='action',required=True)
    s=sub.add_parser('record-shadow');s.add_argument('slug');s.add_argument('--manifest',required=True);s.add_argument('--archive',required=True)
    s=sub.add_parser('review');s.add_argument('slug');s.add_argument('--manifest-sha256',required=True);s.add_argument('--evidence',required=True);s.add_argument('--check',action='append',default=[])
    a=p.parse_args()
    with closing(connect(a.registry)) as db:
        if a.action=='record-shadow':print(record_shadow(db,a.slug,a.manifest,a.archive,a.operator))
        else:review(db,a.slug,a.manifest_sha256,a.operator,a.evidence,a.check);print('Review recorded. Workspace is still pending; no routing changed.')
if __name__=='__main__':main()
