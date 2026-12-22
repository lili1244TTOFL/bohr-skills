"""Reusable file workflow for declared wide tables. Semantics come from the agent's plan."""
import csv, io, json, shutil, sys, platform, statistics
from pathlib import Path
from collections import defaultdict, Counter
from fractions import Fraction
from ledger import number, cell, resolve, render, sha, dump, read

def table(path,columns,rows):
    with path.open('w',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=columns)
        w.writeheader()
        w.writerows(rows)
    with path.open(encoding='utf8',newline='') as f:
        actual=list(csv.DictReader(f))
    if actual!=[{k:str(v) for k,v in r.items()} for r in rows]: raise ValueError('table mismatch')
    return actual

def key_of(value,spec):
    if spec.get('strip'): value=value.strip()
    if spec.get('upper'): value=value.upper()
    value=spec.get('aliases',{}).get(value,value)
    return value

def prepare(plan,base):
    metrics=plan['metrics']
    rows=[]
    sources=set()
    for t in plan['tables']:
        raw=(base/t['file']).read_bytes()
        reader=csv.reader(io.StringIO(raw.decode(t.get('encoding','utf-8-sig')),newline=''),
                          delimiter=t.get('delimiter',','),strict=True)
        head=next(reader,None)
        if not head or len(set(head))!=len(head): raise ValueError('missing or duplicate header')
        required=t['keys']+[col for pair in t['fields'].values() for col in pair if not col.startswith('=')]
        if set(required)-set(head): raise ValueError('unmatched columns '+str(set(required)-set(head)))
        if len(t['keys'])!=len(plan['keys']):raise ValueError('key arity')
        for i,line in enumerate(reader,1):
            if len(line)!=len(head):raise ValueError(f"{t['file']} record {i}: width")
            rec=dict(zip(head,line))
            key=[key_of(rec[col],spec) for col,spec in zip(t['keys'],plan['keys'].values())]
            ok=all(x and ('allow' not in spec or x in spec['allow']) for x,spec in zip(key,plan['keys'].values()))
            for metric,(col,ucol) in t['fields'].items():
                r=metrics[metric]
                raw=rec[col]
                unit=ucol[1:] if ucol.startswith('=') else rec[ucol]
                source=f"{t['prefix']}{i}:{metric}"
                if source in sources:raise ValueError('duplicate source')
                sources.add(source)
                token=raw.strip() if plan.get('trim') else raw
                for old,new in plan.get('replace',{}).items(): token=token.replace(old,new)
                reason='' if ok else 'bad_key'
                if ok and r.get('left') and token.startswith('<'):
                    try: number(token[1:])
                    except ValueError: pass
                    else: reason='censored'
                info=dict(r,codes={**plan.get('codes',{}),**r.get('codes',{})})
                row=cell(source,key,metric,raw,unit,info,rank=t['rank'],token=token,reason=reason)
                row.update(file=t['file'],record=i,column=col,key_ok=ok,
                           converted=unit in r['units'] and list(map(number,r['units'][unit]))!=[0,1,1,0])
                rows.append(row)
    return resolve(rows,policy=plan['policy'])

def describe(plan,rows,clean):
    names=list(plan['keys'])
    metrics=plan['metrics']
    cells=defaultdict(dict)
    by_source={r['source']:r for r in rows}
    for r in rows:
        if r['key_ok']: cells[tuple(r['key'])]
    for row in clean:
        key=tuple(row[k] for k in names)
        if row['metric'] in cells[key]:raise ValueError('duplicate selected key')
        cells[key][row['metric']]=row
    mixed=[]; gaps=[]; same_version=[]; same_source=[]
    grid=[]
    for key,values in sorted(cells.items()):
        ids=[v['source'] for v in values.values()]
        coords={(by_source[i]['file'],by_source[i]['record']) for i in ids}
        where='/'.join(key)
        detail=where+'　'+', '.join(f"{m}={v['source']}" for m,v in values.items())
        complete = all(m in values for m in metrics)
        ranks={by_source[i]['rank'] for i in ids}
        if complete and len(coords)==1:
            same_source.append(detail)
        if len(ranks)>1: mixed.append(detail)
        elif len(coords)>1:same_version.append(detail)
        missing=[m for m in metrics if m not in values]
        if missing:gaps.append(where+' 缺 '+', '.join(missing))
        if not missing:
            state='同源完整' if len(coords)==1 else ('跨版本' if len(ranks)>1 else '同版本不同来源行')
        else:
            suffix='；缺 '+', '.join(missing)
            state=('跨版本' if len(ranks)>1 else ('同版本不同来源行' if len(coords)>1 else '同源'))+suffix
        grid.append('| '+' | '.join([where]+[values[m]['value']+' '+values[m]['unit']+' ['+values[m]['source']+']' if m in values else '—' for m in metrics]+[state])+' |')
    contrasts=[]
    if plan.get('pair'):
        field,a,b=plan['pair']
        idx=names.index(field)
        for key,left in sorted(cells.items()):
            if key[idx]!=a:continue
            other=list(key);other[idx]=b
            right=cells.get(tuple(other),{})
            for m in metrics:
                if m not in left or m not in right:continue
                x,y=left[m],right[m]
                unit=metrics[m].get('delta') or ('百分点' if metrics[m].get('target')=='%' else x['unit'])
                v=number(y['value'])-number(x['value'])
                change=('增加 ' if v>0 else '减少 ' if v<0 else '不变，差值 ')+render(abs(v))+' '+unit
                contrasts.append('/'.join(key[:idx]+key[idx+1:])+f"　{m}　{a} {x['value']} {x['unit']} [{x['source']}] → {b} {y['value']} {y['unit']} [{y['source']}]，{change}")
    conflicts=defaultdict(list)
    flags=[];effects=[]
    for r in rows:
        key='/'.join(r['key'])+' '+r['metric']
        origin=f"{r['source']} {r['raw']} {r['unit']}"
        if r['reason']=='conflict': conflicts[key].append(origin)
        if r['reason']=='keep' and r['flags']: flags.append(key+'　'+origin+'，保留待核，'+r['basis'])
        if r['reason']=='superseded' and r['winner']:
            w=by_source[r['winner']]
            if r['exact']!=w['exact']:
                effects.append(f"{key}　{origin} → {w['value']} {w['target']} [{w['source']}]")
    review=[k+'　'+'，'.join(v)+'。该项暂停并列，请查最高版本原列，其他指标见覆盖表。' for k,v in conflicts.items()]
    group_key = plan.get('group') if plan.get('group') in names else names[0]
    gidx=names.index(group_key)
    group_map=defaultdict(lambda: defaultdict(dict))
    for key,values in sorted(cells.items()):
        fixed=tuple((names[j],key[j]) for j in range(len(key)) if j!=gidx)
        for metric,row in values.items():
            group_map[fixed][metric][key[gidx]]=row
    group_lines=[]
    for fixed,per_metric in sorted(group_map.items()):
        parts=[]
        for metric in metrics:
            vals=per_metric.get(metric,{})
            if len(vals)>=2:
                parts.append(metric+': '+'; '.join(f"{gv}={vals[gv]['value']} {vals[gv]['unit']}" for gv in sorted(vals)))
        if parts:
            label=', '.join(f"{n}={v}" for n,v in fixed) or '(全部)'
            group_lines.append(label+': '+'; '.join(parts))

    diagnostics=[]
    for m in metrics:
        vals=[]
        for row in clean:
            if row['metric']!=m: continue
            try: vals.append((float(number(row['value'])),row['source']))
            except (ValueError,TypeError): continue
        if len(vals)>=4:
            xs=sorted(v for v,_ in vals)
            q1,q2,q3=statistics.quantiles(xs,n=4,method='inclusive')
            iqr=q3-q1
            outside=[dict(source=src,value=v) for v,src in vals if v<q1-1.5*iqr or v>q3+1.5*iqr]
            diagnostics.append(dict(metric=m,kept=len(xs),min=xs[0],q1=q1,median=q2,q3=q3,max=xs[-1],
                iqr=iqr,unit=metrics[m].get('target',''),outside=outside))

    intro=f"在 {len(cells)} 个合法组合中保留 {len(clean)} 个汇总值；同源完整 {len(same_source)} 组，跨版本 {len(mixed)} 组，同版本不同来源行 {len(same_version)} 组，缺口 {len(gaps)} 项，冲突 {len(conflicts)} 项。"
    headings=['组合',*metrics,'状态']
    lines=['# 汇总表交接','',intro,'','## 研究使用边界','',plan['scope'],'','## 各组可用值','',
           '| '+' | '.join(headings)+' |','|'+'---|'*len(headings),*grid]
    lines+=['','## 同指标跨期并列与显示值差额','',
            '以下只表示清洗后两期都有可用值，可直接并列读取；是否同一对象、是否可配对未知，不能当作前后变化或效应。']
    for title,items in [('同源完整组（各指标来自同一输入记录）',same_source),
            ('跨版本组合，不能当作同一次共同观测',mixed),('同版本不同来源行',same_version),
            ('缺口',gaps),('冲突待决',review),('保留的警告',flags)]:
        lines+=['','## '+title,'',*['- '+x for x in items or ['无']]]
    if contrasts:
        lines+=['','## 跨期并列读数','',*['- '+x for x in contrasts]]
    if group_lines:
        lines+=['','## 组间并列（固定其余键，变化 '+group_key+'）','',
                '以下只表示同组固定条件下该键的不同取值都有留用值，可直接并列读取；不同键值不保证来自同一次共同观测，不能据此推断差异或效应。',
                *['- '+x for x in group_lines]]
    if diagnostics:
        lines+=['','## 保留值分布诊断（仅提示，不改变处置）','',
                '以下四分位与 1.5×IQR 只供研究者复核，不进入 quality.flags，也不改变 K/S/D/X 判定；合法极端值不能因诊断被自动删除。']
        for d in diagnostics:
            out='；'.join(f"{x['source']}={x['value']:g}" for x in d['outside']) or '无'
            lines.append(f"- {d['metric']}：n={d['kept']}，范围 {d['min']:g}–{d['max']:g} {d['unit']}，"
                         f"Q1={d['q1']:g}，中位数={d['median']:g}，Q3={d['q3']:g}，IQR={d['iqr']:g}；区间外保留值：{out}")
    return lines,dict(summary=intro,pairs=contrasts,same_source=same_source,mixed=mixed,
                      same_version=same_version,gaps=gaps,conflicts=review,flags=flags,
                      group_comparisons=group_lines,diagnostics=diagnostics)

def deliver(plan,out='out',base='.'):
    base=Path(base)
    dest=Path(out)
    rows=prepare(plan,base)
    dest.mkdir(parents=True,exist_ok=False)
    names=list(plan['keys'])
    clean=[{**dict(zip(names,r['key'])),'metric':r['metric'],'value':r['value'],'unit':r['target'],'source':r['source']}
           for r in rows if r['reason']=='keep']
    clean=table(dest/'clean.csv',names+['metric','value','unit','source'],clean)
    dump(dest/'plan.json',plan)
    dump(dest/'cells.json',rows)
    decisions=[]
    for r in rows:
        why=r['reason']
        decisions.append(dict(source=r['source'],raw=r['raw'],raw_unit=r['unit'],
            code=plan['labels'].get(why,why),winner=r['winner'] or '',reason=why+' | '+r['basis'],
            metric=r['metric'],converted=str(int(r['converted'])),warning=','.join(r['flags'])))
    d=table(dest/'decisions.csv',['source','raw','raw_unit','code','winner','reason','metric','converted','warning'],decisions)
    quality={}
    for m in plan['metrics']:
        part=[r for r in rows if r['metric']==m]
        c=Counter(r['reason'] for r in part)
        q=dict(total=len(part),kept=c['keep'],missing=c['missing'],missing_rate=c['missing']/len(part) if part else None,
               invalid=sum(c[k] for k in ['bad_key','integer','range','unknown_unit','parse']),
               duplicates=c['duplicate'],conflicts=c['conflict'],conversions=sum(r['converted'] for r in part if r['reason']=='keep'),
               flags=sum(bool(r['flags']) for r in part if r['reason']=='keep'))
        if q['kept']!=sum(r['metric']==m for r in clean):raise ValueError('count mismatch')
        quality[m]=q
    dump(dest/'quality.json',quality)
    return finish(plan,dest,base)

def finish(plan,dest,base):
    dest=Path(dest);base=Path(base)
    rows=read(dest/'cells.json')
    quality=read(dest/'quality.json')
    with (dest/'clean.csv').open(encoding='utf8',newline='') as f: clean=list(csv.DictReader(f))
    lines,summary=describe(plan,rows,clean)
    lines+=['','## 各指标处置件数','']
    for m,q in quality.items():
        c=Counter(plan['labels'].get(r['reason'],r['reason']) for r in rows if r['metric']==m)
        lines.append(f"- {m}　来源 {q['total']}，留用 {q['kept']}，计入换算 {q['conversions']}。"+'，'.join(f'{k} {v}' for k,v in sorted(c.items())))
    (dest/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
    per_metric={}
    for m,q in quality.items():
        codes=Counter(plan['labels'].get(r['reason'],r['reason']) for r in rows if r['metric']==m)
        other=q['total']-q['kept']-q['missing']-q['invalid']-q['duplicates']-q['conflicts']
        per_metric[m]=dict(total=q['total'],decisions=sum(codes.values()),kept=q['kept'],
            clean_rows=sum(1 for r in clean if r['metric']==m),codes=dict(sorted(codes.items())),
            other_excluded=other,
            reconciles=q['total']==q['kept']+q['missing']+q['invalid']+q['duplicates']+q['conflicts']+other)
    checks=dict(case_id=plan['case_id'],cells=len(rows),decisions=len(rows),clean_rows=len(clean),
        unique_sources=len({r['source'] for r in rows})==len(rows),
        unique_clean_sources=len({r['source'] for r in clean})==len(clean),
        metrics=per_metric,ok=all(x['reconciles'] and x['kept']==x['clean_rows'] for x in per_metric.values()))
    dump(dest/'checks.json',checks)
    replay=dest/'replay'
    replay.mkdir(exist_ok=True)
    sources=[t['file'] for t in plan['tables']]+plan.get('documents',[])
    for name in sources:
        src=base/name
        if Path(name).name!=name:raise ValueError('only flat filenames for bundled replay')
        shutil.copyfile(src,replay/name)
    for n in ('tableflow.py','ledger.py'):shutil.copyfile(Path(__file__).with_name(n),replay/n)
    dump(replay/'plan.json',plan)
    versions={n:sha(replay/n) for n in sources+['ledger.py','tableflow.py','plan.json']}
    dump(dest/'log.json',dict(input_versions=versions,python=platform.python_version(),cells=len(rows),kept=len(clean),
             output_sha256={n:sha(dest/n) for n in ('clean.csv','decisions.csv','quality.json','report.md','checks.json')}))
    dump(dest/'result.json',dict(case_id=plan['case_id'],status=plan['status'],
        analysis=dict(table='clean.csv',report='report.md',checks='checks.json',**summary),quality=quality,
        exceptions=[dict(source=r['source'],cause=r['reason'],raw=r['raw']) for r in rows if r['reason'] not in ('keep','duplicate','superseded')],
        sources=versions,changes='decisions.csv',uncertainty=plan['scope'],replay='cd replay && python -B tableflow.py plan.json'))
    return summary

if __name__=='__main__':
    deliver(read(sys.argv[1]))
