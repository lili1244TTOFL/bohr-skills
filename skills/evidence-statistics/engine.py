"""Reproducible analysis of one estimand per plan. Paths relative to the plan."""
import csv, hashlib, json, math, platform, shutil, sqlite3, sys, warnings
from collections import Counter
from pathlib import Path
import numpy as np
import pandas as pd
import scipy
import methods as m

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def plain(v):
    if isinstance(v,dict): return {str(k):plain(x) for k,x in v.items()}
    if isinstance(v,(list,tuple,np.ndarray)):return [plain(x) for x in v]
    if isinstance(v,np.generic): return plain(v.item())
    if isinstance(v,float) and not math.isfinite(v): return None
    if v is pd.NA:return None
    return v

def write(path,obj):
    path.write_text(json.dumps(plain(obj),ensure_ascii=False,allow_nan=False,indent=2),'utf8')

def read(path):
    return json.loads(path.read_text('utf-8-sig'))

def quote(s):
    return '"'+s.replace('"','""')+'"'

def source(path,table,log,inspect=False):
    if not path.is_file():raise FileNotFoundError(path.name)
    log.update(name=path.name,sha256=digest(path))
    if path.suffix.lower() in ('.db','.sqlite','.sqlite3','.db3'):
        db=sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)
        try:
            db.execute('PRAGMA query_only=ON')
            db.execute('PRAGMA trusted_schema=OFF')
            ddl="SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            log.update(schema_query=ddl,tables={})
            for name,statement in db.execute(ddl):
                q='PRAGMA table_info('+quote(name)+')'
                fields=[dict(zip(['cid','field','type','notnull','default','pk'],row)) for row in db.execute(q)]
                log['tables'][name]=dict(ddl=statement,fields=fields,pragma=q)
            if inspect and table is None:return None
            if table not in log['tables']:raise ValueError('missing or unknown SQLite table: '+str(table))
            q='SELECT * FROM '+quote(table)
            log.update(query=q,params=[])
            f=pd.read_sql_query(q,db,coerce_float=False)
            storage={}
            for c in f.columns:
                sql='SELECT typeof('+quote(c)+'), count(*) FROM '+quote(table)+' GROUP BY 1'
                storage[c]=dict(query=sql,counts=dict(db.execute(sql)))
            log['storage']=storage
        finally:db.close()
    elif path.suffix.lower() in ('.csv','.tsv'):
        sep='\t' if path.suffix.lower()=='.tsv' else ','
        with path.open(encoding='utf-8-sig',newline='') as handle:
            reader=csv.reader(handle,delimiter=sep)
            head=next(reader,[])
            if not head or len(set(head))!=len(head) or '' in head:raise ValueError('missing or duplicate headers')
            for i,row in enumerate(reader,1):
                if len(row)!=len(head):raise ValueError('ragged row '+str(i))
        f=pd.read_csv(path,dtype=str,na_filter=False,sep=sep,encoding='utf-8-sig')
    else:raise ValueError('use CSV, TSV or a supported SQLite file')
    log.update(n=len(f),columns=list(f),null_or_empty={c:int((f[c].isna()|f[c].eq('')).sum()) for c in f})
    if inspect: log.update(sample=f.head(4).astype(str).to_dict('records'))
    return f

def reconcile(a,b,numeric):
    if set(a)!=set(b):return dict(equal=False,columns_only_left=sorted(set(a)-set(b)),columns_only_right=sorted(set(b)-set(a)))
    def cell(x,c):
        if pd.isna(x) or x=='':return ('empty',)
        if c in numeric:
            try:
                v=float(x)
                if math.isfinite(v):return ('num',format(v,'.12g'))
            except (TypeError,ValueError):pass
        return ('text',str(x))
    def bag(f):
        return Counter(tuple(cell(x,c) for c,x in zip(a.columns,r)) for r in f[list(a)].itertuples(name=None,index=False))
    left,right=bag(a),bag(b)
    return dict(equal=left==right,left_only=sum((left-right).values()),right_only=sum((right-left).values()),
                example_left=list((left-right).items())[:2],example_right=list((right-left).items())[:2],
                numeric_12sig=sorted(numeric),empty_matches_null=True)

def analyze(f,p,B,seed):
    y=p['y']; kind=p['kind']
    rng=np.random.default_rng(seed)
    if not len(f):return dict(limit='no usable observations')
    if kind=='groups':
        labels=list(dict.fromkeys(f[p['group']]))
        order=[str(s) for s in p.get('order',labels)]
        if set(order)!=set(labels) or len(order)!=len(labels):return dict(limit='verify requested group labels',observed=labels)
        return m.compare({g:f.loc[f[p['group']]==g,y].to_numpy(float) for g in order},p.get('method','welch'),rng,B)
    x=p['x']; a=f[x].to_numpy(float); b=f[y].to_numpy(float)
    if kind=='paired':return dict(m.pair(b,a),direction=y+' minus '+x,first=m.describe(b),second=m.describe(a))
    keys=p.get('cluster',[])
    ids=f.groupby(keys,sort=False).ngroup().to_numpy() if keys else None
    result=m.relation(a,b,ids)
    result.update(x=m.describe(a),y=m.describe(b))
    if 'levels' in p:
        start,end=p['levels']
        if start==end:raise ValueError('identical levels')
        part=f.loc[f[x].isin([start,end])]
        result['margins']=[dict(level=t,**m.describe(part.loc[part[x]==t,y])) for t in (start,end)]
        if 'slope' in result:
            result['linear_change']=result['slope']*(end-start)
            if 'slope_ci95' in result:result['linear_change_ci95']=sorted(v*(end-start) for v in result['slope_ci95'])
            result['extrapolation']=min(start,end)<a.min() or max(start,end)>a.max()
        if keys:
            wide=part.groupby(keys+[x])[y].mean().unstack(x).reindex(columns=[start,end]) if len(part) else pd.DataFrame(columns=[start,end])
            both=wide.dropna()
            result.update(blocks_at_levels=list(wide.count()),overlap=len(both),block_weight='one per complete key; mean within key and level')
            result['within']=m.pair(both[end].to_numpy(),both[start].to_numpy()) if len(both) else dict(limit='no overlapping blocks')
    return result


def draw(f,p,out,seed):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,(ax,qq)=plt.subplots(1,2,figsize=(11,4.6),layout='constrained')
    rng=np.random.default_rng(seed)
    y=p['y'];v=f[y].to_numpy(float)
    def prob(values,label):
        if len(values)<3 or not np.ptp(values):return
        (x,z),_=scipy.stats.probplot((values-values.mean())/values.std(ddof=1))
        qq.scatter(x,z,label=label,s=12,alpha=.65)
    if p['kind']=='groups':
        g=p['group']
        order=list(map(str,p.get('order',f[g].unique())))
        for i,k in enumerate(order):
            a=f.loc[f[g]==k,y].to_numpy(float)
            ax.scatter(i+rng.uniform(-.13,.13,len(a)),a,s=14,alpha=.52)
            ax.boxplot(a,positions=[i],widths=.45,showfliers=False)
            prob(a,k)
        ax.set_xticks(range(len(order)),[k+'\nn='+str(sum(f[g]==k)) for k in order],rotation=12)
        ax.set_xlabel(g)
    else:
        x=p['x']; u=f[x].to_numpy(float)
        if p['kind']=='paired':
            ax.plot([0,1],np.vstack([u,v]),'o-',alpha=.45,lw=.9,ms=4,color='#236288')
            ax.set_xticks([0,1],[x,y]);ax.set_xlabel('Complete pairs')
            prob(v-u,'Differences')
        else:
            ax.scatter(u,v,alpha=.43,s=13,color='#21618c')
            ax.set_xlabel(x+' ['+p['x_unit']+']')
            if np.ptp(u):
                l=scipy.stats.linregress(u,v)
                xx=np.array([min(u),max(u)])
                ax.plot(xx,l.intercept+l.slope*xx,color='#bd461a',label='Linear trend')
                ax.legend()
                prob(v-l.intercept-l.slope*u,'Residuals')
    ax.set_ylabel((y if p['kind']!='paired' else 'Measurement')+' ['+p['unit']+']')
    ax.set_title('Analysis sample   n='+str(len(f)),loc='left')
    ax.grid(axis='y',alpha=.16)
    qq.plot([-2.6,2.6],[-2.6,2.6],ls='--',lw=1,color='gray')
    qq.set(title='Normal Q-Q',xlabel='Theoretical quantile',ylabel='Standardized observation')
    if qq.collections:qq.legend(fontsize=8)
    else:qq.set_title('Q-Q unavailable: small or constant sample')
    fig.savefig(out/'diagnostics.png',dpi=160)
    plt.close(fig)
    return matplotlib.__version__

def process(p,base,out,r):
    def load(item,side):
        path=base/item['file']
        info=r['sources'][side]={}
        df=source(path,item.get('table'),info)
        target=side+path.suffix
        if p.get('copy_inputs',False):
            shutil.copyfile(path,out/target)
            info['local']=target
        return df
    raw=load(p,'primary')
    r.update(n_raw=len(raw),duplicate_excess=int(raw.duplicated().sum()))
    if not len(raw):raise ValueError('empty source')
    raw.index=pd.RangeIndex(1,len(raw)+1,name='__row')
    if any(c.startswith('__') for c in raw):raise ValueError('reserve __ prefix')
    kind=p['kind']; y=p['y']
    if kind not in ('groups','paired','linear'):raise ValueError('unknown kind')
    nums=[y]+([] if kind=='groups' else [p['x']])
    labels=[p['group']] if kind=='groups' else []
    keys=p.get('key',[]); cluster=p.get('cluster',[])
    if not isinstance(keys,list) or not isinstance(cluster,list):raise ValueError('keys must be lists')
    if kind=='paired' and not keys:raise ValueError('pair key required')
    if cluster and kind!='linear':raise ValueError('cluster correction available only for linear')
    cols=nums+labels+keys+cluster+p.get('dates',[])
    if not set(cols)<=set(raw):raise ValueError('missing fields: '+str(sorted(set(cols)-set(raw))))
    if len(set(nums+labels+cluster))!=len(nums+labels+cluster):raise ValueError('reused analysis field')
    blockers=[]
    if 'mirror' in p:
        other=load(p['mirror'],'mirror')
        numeric=set(nums+p.get('numeric_mirror',[]))
        if not numeric<=set(raw):raise ValueError('check numeric_mirror names')
        r['mirror']=reconcile(raw,other,numeric)
        if not r['mirror']['equal']:blockers.append('source discrepancy; check matching columns, units and records')
    f=raw.copy()
    flags=pd.DataFrame(index=f.index)
    flags['same_row']=raw.duplicated(keep=False)
    flags['extra_copy']=raw.duplicated()
    drop=flags.extra_copy if p.get('dedup',False) else pd.Series(False,index=f.index)
    if p.get('dedup',False) and not p.get('dedup_basis'):blockers.append('dedup requires evidence')
    r['dedup_removed']=int(drop.sum())
    for c in sorted(set(cols)):
        mask=raw[c].isna()|raw[c].astype(str).str.strip().eq('')|raw[c].astype(str).isin([str(x) for x in p.get('missing',{}).get(c,[])])
        flags['missing_'+c]=mask
        f[c]=raw[c].mask(mask)
    for c in nums:
        a=pd.to_numeric(f[c],errors='coerce').astype(float)
        flags['invalid_'+c]=f[c].notna()&~np.isfinite(a)
        f[c]=a.where(np.isfinite(a))
        if c in p.get('allowed',{}):
            lo,hi=p['allowed'][c]
            bad=f[c].notna()&~f[c].between(lo,hi)
            flags['outside_'+c]=bad
            if bad.any():blockers.append('verify range of '+c)
    for c in p.get('dates',[]):
        flags['bad_date_'+c]=f[c].notna()&pd.to_datetime(f[c],format=p.get('date_format','%Y-%m-%d'),errors='coerce').isna()
    if keys:
        repeated=f.loc[~drop].duplicated(keys,keep=False)
        flags['key_repeat']=repeated.reindex(f.index,fill_value=False)
        if repeated.any() or f[keys].isna().any().any():blockers.append('resolve missing or nonunique identity')
    for c in labels:
        f[c]=f[c].map(str,na_action='ignore')
        r['group_sizes']={str(k):dict(total=len(g),missing_y=int(g[y].isna().sum())) for k,g in f.loc[~drop].groupby(c,dropna=False)}
    if kind=='paired' and keys and f.loc[~drop,keys].duplicated().any():
        blockers.append('paired units must be unique before estimating a difference')
    keep=(~drop)&f[nums+labels+keys+cluster].notna().all(axis=1)
    clean=f.loc[keep].copy()
    r.update(n_used=len(clean),n_excluded=len(f)-len(clean),units={k:p[k] for k in ['unit','unit_source','x_unit'] if k in p})
    if not str(p.get('unit') or '').strip() or not p.get('unit_source') or (kind=='linear' and not p.get('x_unit')):
        blockers.append('confirm units and dictionary source')
    if len(clean)==0:blockers.append('no complete observations')
    if len(clean)<.6*(len(raw)-drop.sum()):blockers.append('high loss; check selection before inference')
    flags['eligible']=keep
    flags['iqr']=False
    if len(clean):
        for _,g in (clean.groupby(labels[0]) if labels else [(None,clean)]):
            z=(g[y]-g[p['x']]) if kind=='paired' else g[y]
            flags.loc[g.index,'iqr']=m.extreme(z.to_numpy(float))
        if kind=='linear':flags.loc[clean.index,'x_iqr']=m.extreme(clean[p['x']].to_numpy(float))
    r['flag_counts']={c:int(flags[c].sum()) for c in flags}
    flags.to_csv(out/'flags.csv')
    clean.to_csv(out/'eligible.csv')
    r['status']='partial'
    if 'group_sizes' in r:
        for k in r['group_sizes']:
            r['group_sizes'][k]['used']=int((clean[labels[0]]==k).sum())
    r['descriptive_raw_scale']={c:m.describe(clean[c]) for c in nums}
    r['limitations'].extend(blockers)
    if blockers:return
    B=int(p.get('B',2000));seed=int(p.get('seed',2718))
    if not 100<=B<=50000:raise ValueError('B outside 100..50000')
    r.update(B=B,seed=seed,sensitivity={})
    r['analysis']=analyze(clean,p,B,seed)
    if 'limit' in r['analysis']:r['limitations'].append(r['analysis']['limit'])
    if 'within' in r['analysis'] and 'limit' in r['analysis']['within']:
        r['limitations'].append(r['analysis']['within']['limit'])
    for label,col in [('unique_full_rows','extra_copy'),('omit_y_or_difference_flags','iqr'),('omit_x_flags','x_iqr')]:
        if col not in flags:continue
        subset=clean.loc[~flags.loc[clean.index,col].astype(bool)]
        if len(subset)!=len(clean):
            r['sensitivity'][label]=dict(n=len(subset),result=analyze(subset,p,B,seed))
    if kind=='linear' and cluster and 'levels' in p:
        clean.groupby(cluster+[p['x']])[y].agg(['size','mean']).reset_index().to_csv(out/'block_means.csv',index=False)
    try:r['versions']['matplotlib']=draw(clean,p,out,seed)
    except Exception as e:r['limitations'].append('plot: '+str(e))
    if not r['limitations']:r['status']='ok'

def execute(plan,out):
    if out.exists() and any(out.iterdir()):raise FileExistsError('new directory required')
    out.mkdir(parents=True,exist_ok=True)
    r=dict(status='failed',sources={},limitations=[],versions=dict(python=platform.python_version(),
          numpy=np.__version__,pandas=pd.__version__,scipy=scipy.__version__,sqlite=sqlite3.sqlite_version))
    try:
        p=read(plan)
        r.update(case_id=p.get('case_id'),plan_sha256=digest(plan))
        for file in ['engine.py','methods.py']:
            shutil.copyfile(Path(__file__).with_name(file),out/file)
        write(out/'plan.json',p)
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter('always')
            process(p,plan.resolve().parent,out,r)
            r['warnings']=list(dict.fromkeys(str(q.message) for q in w))
        if p.get('copy_inputs',False):
            p['file']=r['sources']['primary']['local']
            if 'mirror' in p:p['mirror']['file']=r['sources']['mirror']['local']
            write(out/'replay.json',p)
    except Exception as e:
        r['status']='failed'
        r['error']=dict(type=type(e).__name__,message=str(e))
    r['artifacts']={a.name:digest(a) for a in sorted(out.iterdir()) if a.is_file()}
    write(out/'result.json',r)
    print(json.dumps(dict(status=r['status'],n=r.get('n_used'),limits=r['limitations'],error=r.get('error'))))
    return 1 if r['status']=='failed' else 0

if __name__=='__main__':
    if sys.argv[1]=='inspect':
        log={}
        source(Path(sys.argv[2]),sys.argv[3] if len(sys.argv)>3 else None,log,True)
        print(json.dumps(plain(log),ensure_ascii=False,indent=2))
    elif sys.argv[1]=='run':sys.exit(execute(Path(sys.argv[2]),Path(sys.argv[3])))
    else:raise SystemExit('inspect FILE [TABLE] | run PLAN NEW_DIR')
