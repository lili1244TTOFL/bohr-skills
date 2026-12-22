"""Isolated illustration. This schema and its simple output contract apply only to this demo."""
from pathlib import Path
import csv, io, sys, shutil
from ledger import cell, resolve, publish, dump, read, sha

def run(source, config, dest):
    source,config,dest=map(Path,(source,config,dest))
    rules=read(config)
    content=source.read_bytes()
    table=csv.reader(io.StringIO(content.decode('utf-8-sig'),newline=''),strict=True)
    if next(table,None)!=['group','visit','metric','reading','unit','edition']:
        raise ValueError('expected illustration columns')
    rows=[]
    coordinates=[]
    for i,values in enumerate(table,1):
        if len(values)!=6: raise ValueError(f'record {i}: expected 6 fields')
        group,visit,metric,raw,unit,rank=values
        ref='example.csv#record='+str(i)+';column=reading'
        coordinates.append(ref)
        key=[group.strip().upper(),visit]
        reason=''
        if not key[0] or not visit.strip(): reason='unknown_key'
        elif metric=='share' and raw=='<0.1' and unit=='%': reason='left_censored'
        rows.append(cell(ref,key,metric,raw,unit,rules['metrics'][metric],
                         rank=int(rank),reason=reason,notes=f'original group={group!r}'))
    resolve(rows,policy=rules['policy'])
    count=publish(dest,rows,rules,coordinates)
    (dest/'example.csv').write_bytes(content)
    for name in ['example.py','ledger.py']:
        shutil.copyfile(Path(__file__).with_name(name),dest/name)
    q=read(dest/'quality.json')
    review=[r['source'] for r in rows if r['reason'] in
            ('unknown_key','conflict','unknown_unit','parse') or (r['reason']=='keep' and r['flags'])]
    dump(dest/'result.json',dict(case_id=rules['case_id'],status='partial' if review or not count else 'success',
        main={'path':'clean.csv','usable':count,'source_records':len(coordinates)},quality=q,
        uncertainty=review,limitations=['no usable measurements'] if not count else [],
        input_sha256=sha(dest/'example.csv'),sources=['example.csv','rules.json'],
        changes='decisions.json',checks='checks.json',
        replay='python -B example.py example.csv rules.json new-output'))
    print('source records',len(rows),'kept',count,'review',len(review))

if __name__=='__main__':
    if len(sys.argv)!=4: raise SystemExit('usage: python -B example.py example.csv example-rules.json NEW_DIR')
    run(*sys.argv[1:])
