"""Validate a trusted pg_dump -Fc in a new disposable PostgreSQL container.
No database connection string, volumes from the host, or exposed ports.
External files should be exported under their original object keys.
"""
import argparse
import csv
import io
from pathlib import Path
import secrets
import subprocess
import time


def verify(rows, root):
    count=external=0
    for asset,workspace,size,length,storage in rows:
        count+=1
        if storage=='inline':
            if int(size)!=int(length):
                raise ValueError('Incomplete embedded file '+asset)
            continue
        external+=1
        name={'r2':'videos','teacher':'teacher/cms','supabase':'cms'}[storage]
        path=(root/name/workspace/asset).resolve()
        if not path.is_relative_to(root) or not path.is_file() or path.stat().st_size!=int(size):
            raise ValueError('Missing or wrong size for '+asset)
    print('Checked',count,'media records including',external,'external files (sizes only)')


def drill(dump,root,version):
    name='wemath-check-'+secrets.token_hex(8)
    image='postgres:'+version
    def docker(*args,**kwargs):
        return subprocess.run(['docker',*args],check=True,**kwargs)
    with dump.open('rb') as source:
        if source.read(5)!=b'PGDMP':
            raise ValueError('Use a custom-format pg_dump -Fc archive')
        source.seek(0)
        cid=docker('run','-d','--network','none','--name',name,
                   '-e','POSTGRES_PASSWORD='+secrets.token_hex(32),image,
                   stdout=subprocess.PIPE,text=True).stdout.strip()
        try:
            for _ in range(90):
                try:
                    docker('exec',cid,'pg_isready','-h','127.0.0.1','-U','postgres',stdout=subprocess.DEVNULL)
                    break
                except subprocess.CalledProcessError:
                    time.sleep(1)
            else:
                raise TimeoutError('PostgreSQL startup')
            docker('exec','-i',cid,'pg_restore','-U','postgres','-d','postgres',
                   '--no-owner','--no-privileges','--exit-on-error','--single-transaction',stdin=source)
            def query(sql):
                return docker('exec',cid,'psql','-X','-U','postgres','-d','postgres','-v','ON_ERROR_STOP=1',
                              '-Atc',sql,stdout=subprocess.PIPE,text=True).stdout
            for table in ('users','cms_content','activity_attempts','wemath_curriculum.lessons'):
                print(table,query('SELECT count(*) FROM '+table).strip())
            records=query("""COPY (SELECT id,workspace_id,size,octet_length(data),CASE
                WHEN octet_length(data)=0 THEN 'supabase'
                WHEN data=convert_to('R2','UTF8') THEN 'r2'
                WHEN data=convert_to('T2','UTF8') THEN 'teacher'
                ELSE 'inline' END FROM cms_media_assets) TO STDOUT WITH CSV""")
            verify(csv.reader(io.StringIO(records)),root)
        finally:
            docker('rm','-fv',cid,stdout=subprocess.DEVNULL)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dump',type=Path)
    parser.add_argument('objects',type=Path)
    parser.add_argument('--postgres',required=True,choices=['14','15','16','17','18'])
    args=parser.parse_args()
    drill(args.dump,args.objects.resolve(),args.postgres)
