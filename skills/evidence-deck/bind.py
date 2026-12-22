"""Bind a complete evidence-page revision to a unique native table in a plan."""
from pathlib import Path
import json,sys
from deck import read,save,build

def replace(plan,patch):
    slots=[(op,key) for op in plan['slides'] if not op.get('keep')
           for key,v in op.get('set',{}).items() if isinstance(v,list)]
    if len(slots)!=1:raise ValueError('expected a single editable table; use an explicit plan otherwise')
    page,key=slots[0]
    before=page['set'][key]
    after=patch.pop('table')
    if not isinstance(after,list) or len(before)!=len(after) or any(not isinstance(b,list) or len(a)!=len(b) for a,b in zip(before,after)):
        raise ValueError('preserve row and column counts')
    page['set'][key]=after
    for n,v in patch.items():
        if n in ('notes','claim','basis','evidence','why'):page[n]=v
        elif n in page['set'] and n!=key and isinstance(v,str):page['set'][n]=v
        else:raise ValueError('unexpected field: '+n)
    page['why']=patch.get('why','Reconcile the table, visible interpretation, speaker notes and sources.')
    return plan

if __name__=='__main__':
    src,action,dest=sys.argv[1:]
    path=Path(dest)
    if path.exists():raise FileExistsError(path)
    plan=replace(read(src),read(action))
    plan['version']=path.name
    save(path,plan)
