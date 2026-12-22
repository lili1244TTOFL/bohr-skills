"""Translate pre-specified contrasts into reproducible numerical decision inputs."""
import json,math,sys
from pathlib import Path

def limits(r,d,N=None):
    if not math.isfinite(d): raise ValueError('threshold must be finite')
    a=r.get('analysis',{})
    if r.get('status')!='ok':raise ValueError('inspect result limitations first')
    rows=[]
    def put(label,n,e,ci,where,sign=1):
        if ci is None or len(ci)!=2 or None in ci:raise ValueError('interval unavailable')
        lo,hi=sorted(sign*z for z in ci)
        if not all(math.isfinite(x) for x in (lo,hi,e)):raise ValueError('nonfinite effect')
        rows.append(dict(contrast=label,n=n,estimate=sign*e,lo=lo,hi=hi,
                         threshold=d,source=where,zero_excluded=hi<0 or lo>0,
                         versus_minimum='at_least' if lo>=d else 'below' if hi<d else 'uncertain'))
    if 'contrasts' in a:
        for i,v in enumerate(a['contrasts']):
            if v['method']!='Welch t':raise ValueError('not a mean contrast')
            for sign in [1,-1]:
                first,second=(v['first'],v['second'])[::sign]
                put(first+' minus '+second,v['n'][::sign],v['estimate'],v['family_ci95'],
                    'analysis.contrasts.'+str(i)+'.family_ci95',sign)
    elif 'direction' in a:
        put(a['direction'],r['n_used'],a['estimate'],a.get('ci95'),'analysis.ci95')
        if N is not None:
            n=r['n_used']
            if not isinstance(N,int) or N<=n:raise ValueError('target count must exceed observed count')
            missing=(N*d-n*a['estimate'])/(N-n)
            rows[0].update(target_n=N,missing_mean_needed_for_point=missing,
                           full_mean_if_missing_zero=n*a['estimate']/N)
    elif 'within' in a:
        v=a['within']
        put('second level minus first within overlapping keys',a['overlap'],v['estimate'],v.get('ci95'),'analysis.within.ci95')
        if 'linear_change_ci95' in a:
            put('linear trend over same span',r['n_used'],a['linear_change'],a['linear_change_ci95'],'analysis.linear_change_ci95')
    else:raise ValueError('need Welch means, complete pairs, or matched levels')
    if N is not None and 'direction' not in a:raise ValueError('missing mean calculation requires paired differences')
    return dict(case_id=r['case_id'],unit=r['units']['unit'],rows=rows)

if __name__=='__main__':
    r=json.loads(Path(sys.argv[1]).read_text('utf8'))
    print(json.dumps(limits(r,float(sys.argv[2]),int(sys.argv[3]) if len(sys.argv)>3 else None),
                     indent=2,ensure_ascii=False,allow_nan=False))
