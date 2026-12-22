"""Exact arithmetic for a model-authored cleaning plan. Python >=3.10, stdlib."""
from collections import Counter, defaultdict
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
import csv, json, re, hashlib, platform

def number(s):
    s=str(s)
    if not re.fullmatch(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?',s):
        raise ValueError('not a decimal string')
    d=Decimal(s)
    if abs(d.as_tuple().exponent)>4096 or len(d.as_tuple().digits)>4096:
        raise ValueError('outside supported precision')
    return Fraction(d)

def render(x,places=None):
    """Exact decimal expansion, or deliberate round-half-even at display time."""
    if places is None:
        q=x.denominator
        a=b=0
        while q%2==0: q//=2; a+=1
        while q%5==0: q//=5; b+=1
        if q!=1: raise ValueError('nonterminating: declare display precision')
        places=max(a,b)
    if type(places)!=int or not 0<=places<=4096: raise ValueError('precision')
    n=round(x*10**places)
    digits=str(abs(n)).zfill(places+1)
    return ('-' if n<0 else '')+(digits[:-places]+'.'+digits[-places:] if places else digits)

def convert(token,formula):
    # [subtract, multiplier, divisor, addend], all decimal strings
    base,mul,div,add=map(number,formula)
    if not div or not mul: raise ValueError('non-invertible formula')
    return (number(token)-base)*mul/div+add

def cell(source,key,metric,raw,unit,rule,*,rank=0,context=(),reason='',token=None,notes='',check=None):
    """Author supplies the scoped rule, key and any case-specific overrides."""
    if not isinstance(source,str) or not source or not isinstance(raw,str) or not isinstance(unit,str):
        raise ValueError('source, raw, unit must be strings')
    if type(rank)!=int or isinstance(key,str) or isinstance(context,str): raise ValueError(source)
    if not rule.get('basis'): raise ValueError('rule basis required')
    key=list(key)
    if not reason and (not key or not all(isinstance(x,str) and x.strip() for x in key)):
        raise ValueError('incomplete business key: isolate explicitly')
    u=unit
    t=raw if token is None else token
    r=dict(source=source,key=key,metric=metric,raw=raw,unit=u,token=t,rank=rank,
           context=list(context),target=rule['target'],basis=rule['basis'],notes=notes,
           reason=reason,flags=[],exact=None,value=None,formula=None,peers=[],winner=None)
    def reject(code):
        r['reason']=code
        return r
    if reason: return r
    if t in rule.get('codes',{}): return reject(rule['codes'][t])
    if u not in rule['units']: return reject('unknown_unit')
    r['formula']=rule['units'][u]
    try: number(t)
    except ValueError: return reject('parse')
    x=convert(t,r['formula'])
    r['exact']=str(x)
    if rule.get('integer') and x.denominator!=1: return reject('integer')
    for side,sign in [('min',1),('max',-1)]:
        if side in rule:
            gap=(x-number(rule[side]))*sign
            if gap<0 or (gap==0 and rule.get(side+'_open')): return reject('range')
    if check:
        why=check(x)
        if why: return reject(why)
    for side,sign in [('warn_above',1),('warn_below',-1)]:
        if side in rule and sign*(x-number(rule[side]))>0: r['flags'].append(side)
    r['value']=render(x,rule.get('places'))
    return r

def resolve(rows,*,policy):
    """Only for explicit validity-first, descending-rank, first-in-input policies."""
    if policy!='valid_highest_first': raise ValueError('implement workorder-specific resolver')
    groups=defaultdict(list)
    seen=set()
    for r in rows:
        if r['source'] in seen: raise ValueError('repeated source coordinate '+r['source'])
        seen.add(r['source'])
        if r['reason']:
            if r['reason'] in {'keep','duplicate','conflict','superseded'}: raise ValueError('reserved code')
            continue
        groups[(tuple(r['key']),r['metric'])].append(r)
    for group in groups.values():
        if len({r['target'] for r in group})!=1: raise ValueError('mixed target units')
        best=max(r['rank'] for r in group)
        top=[r for r in group if r['rank']==best]
        different=len({(r['exact'],tuple(r['context'])) for r in top})>1
        winner=None if different else top[0]['source']
        ids=[r['source'] for r in group]
        for r in group:
            r['winner']=winner
            # Keep one stable pointer for each group. Full membership is recoverable
            # from the key and metric without repeating a large list for every row.
            r['peers']=ids[:1] if len(ids)>1 else []
            if r['rank']<best: r['reason']='superseded'
            elif different: r['reason']='conflict'
            elif r['source']==winner: r['reason']='keep'
            else: r['reason']='duplicate'
    return rows

def project(rows):
    fields=('source','key','metric','target','value','context','flags')
    return [{k:r[k] for k in fields} for r in rows if r['reason']=='keep']

def report(rows,metrics,missing):
    stats={}
    for metric in metrics:
        group=[r for r in rows if r['metric']==metric]
        counts=Counter(r['reason'] for r in group)
        n=len(group)
        miss=sum(counts[k] for k in set(missing))
        stats[metric]=dict(cells=n,dispositions=dict(counts),missing=miss,
            missing_rate=render(Fraction(miss,n),6) if n else None,
            kept_warning_cells=sum(bool(r['flags']) and r['reason']=='keep' for r in group),
            converted_cells=sum(r['exact'] is not None and (r['unit']!=r['target'] or
                Fraction(r['exact'])!=number(r['token'])) for r in group),
            duplicate_key_groups=len({tuple(r['key']) for r in group if r['peers']}),
            conflict_groups=len({tuple(r['key']) for r in group if r['reason']=='conflict'}))
    return dict(source_cells=len(rows),kept=len(project(rows)),metrics=stats)

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def dump(p,obj): Path(p).write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf8')
def read(p): return json.loads(Path(p).read_text(encoding='utf8'))
def csv_view(clean):
    return [{k:json.dumps(v,ensure_ascii=False) if isinstance(v,list) else v for k,v in r.items()} for r in clean]

def verify(dest,sources):
    dest=Path(dest)
    sources=list(sources)
    rules=read(dest/'rules.json')
    rows=read(dest/'decisions.json')
    clean=read(dest/'clean.json')
    if Counter(r['source'] for r in rows)!=Counter(sources) or len(set(sources))!=len(sources):
        raise ValueError('source coverage')
    if any(not r['reason'] or r['metric'] not in rules['metrics'] for r in rows):
        raise ValueError('unmapped disposition/metric')
    if rules.get('policy')=='valid_highest_first':
        repeat=[dict(r,reason='',winner=None,peers=[]) if r['reason'] in
                ('duplicate','superseded','keep','conflict') else r for r in rows]
        if resolve(repeat,policy=rules['policy'])!=rows: raise ValueError('group outcome')
    if project(rows)!=clean: raise ValueError('clean projection')
    if len({(tuple(r['key']),r['metric']) for r in clean})!=len(clean): raise ValueError('duplicate clean key')
    for r in rows:
        if r['exact'] is not None:
            x=convert(r['token'],r['formula'])
            if str(x)!=r['exact']: raise ValueError('arithmetic mismatch')
            if r['reason']=='keep' and render(x,rules['metrics'][r['metric']].get('places'))!=r['value']:
                raise ValueError('display value mismatch')
    with (dest/'clean.csv').open(encoding='utf8',newline='') as f:
        table=csv.DictReader(f)
        if table.fieldnames!=list(FIELDS) or list(table)!=csv_view(clean): raise ValueError('CSV mismatch')
    if report(rows,rules['metrics'],rules['missing'])!=read(dest/'quality.json'):
        raise ValueError('report mismatch')
    if (dest/'checks.json').exists():
        recorded=read(dest/'checks.json')['sha256']
        for filename in ('rules.json','decisions.json','clean.json','clean.csv','quality.json'):
            if sha(dest/filename)!=recorded[filename]: raise ValueError('content changed: '+filename)
    return len(clean)

FIELDS=('source','key','metric','target','value','context','flags')
def publish(dest,rows,rules,sources):
    """Publish only a fresh directory. Caller controls the case's actual result/status."""
    dest=Path(dest)
    dest.mkdir(parents=True,exist_ok=False)
    dump(dest/'rules.json',rules)
    dump(dest/'decisions.json',rows)
    clean=project(rows)
    dump(dest/'clean.json',clean)
    with (dest/'clean.csv').open('w',encoding='utf8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(csv_view(clean))
    dump(dest/'quality.json',report(rows,rules['metrics'],rules['missing']))
    n=verify(dest,list(sources))
    dump(dest/'checks.json',dict(kept=n,python=platform.python_version(),
              sha256={p.name:sha(p) for p in sorted(dest.iterdir()) if p.is_file()}))
    return n
