"""Render checked evidence into a Chinese report fragment. Direction fixed by plan."""
import csv,json,sys,math,hashlib
from pathlib import Path
from decision import limits

def num(x):
    if x is None:return '待核'
    if x==0:return '0'
    return format(x,'.4g')

def ci(c):return '['+', '.join(map(num,c))+']'

def pv(p):
    if p==0:return '低于数值精度'
    return num(p)

def emit(folder,d=None,N=None):
    r=json.loads((folder/'result.json').read_text('utf8'))
    if r.get('status')!='ok':raise ValueError('read computation status before reporting')
    for name in ['plan.json','eligible.csv','flags.csv']:
        if hashlib.sha256((folder/name).read_bytes()).hexdigest()!=r['artifacts'][name]:
            raise ValueError('changed input '+name)
    p=json.loads((folder/'plan.json').read_text('utf8'))
    a=r['analysis']; u=p['unit']
    def rows(name):
        with (folder/name).open(encoding='utf8',newline='') as f:return list(csv.DictReader(f))
    used=rows('eligible.csv')
    flags=rows('flags.csv')
    labels={'at_least':'区间整体达到','below':'区间整体低于','uncertain':'跨门槛，尚不确定'}
    h=limits(r,d,N)['rows'] if d is not None else []
    def vs(i):
        if not h:return ''
        state=h[i]['versus_minimum']
        target=f'{num(d)} {u} 的门槛'
        if state=='uncertain':return '。区间跨过'+target+'，尚不能确定是否达到'
        return '。'+labels[state]+target
    ss=r['sensitivity']
    lines=[]; intro=[]; changes=[]
    w=lines.append
    if 'contrasts' in a and p.get('method','welch')=='welch':
        desc=a['descriptions']
        w(f"**{p['y']}（{u}）**　"+'、'.join(f"{g} n={v['n']}，均值 {num(v['mean'])}（SD {num(v['sd'])}）" for g,v in desc.items())+'。')
        o=a['overall']
        w(f"Welch F({o['df1']}, {num(o['df2'])})={num(o['F'])}，p={pv(o['p'])}。下表对 {a['family']} 个双侧差异作 Bonferroni 校正，正值表示前组更高。")
        w('\n|比较|差值|家族 95% 区间|校正 p|'+('与最低优势 '+num(d)+' 比较|' if h else '')+'\n|---|---:|---|---:|'+('---|' if h else ''))
        active=[]
        for i,v in enumerate(a['contrasts']):
            rev=bool(h) and v['estimate']<0
            z=h[2*i+int(rev)] if h else None
            first,second=(v['second'],v['first']) if rev else (v['first'],v['second'])
            e=z['estimate'] if h else v['estimate']
            bounds=[z['lo'],z['hi']] if h else v['family_ci95']
            w(f"|{first} − {second}|{num(e)}|{ci(bounds)}|{pv(v['p_adj'])}|"+(labels[z['versus_minimum']]+'|' if h else ''))
            if h:active.append((i,first,second,rev))
        w('')
        if active:
            report=[]
            for state,phrase in [('at_least','支持达到'),('below','可排除达到该门槛'),('uncertain','尚不能确定')]:
                names=[f'{f} − {g}' for i,f,g,rev in active if h[2*i+int(rev)]['versus_minimum']==state]
                if names:report.append('、'.join(names)+' '+phrase)
            intro.append(f'以均值差至少 {num(d)} {u} 为准，'+ '；'.join(report)+'。以下按记录独立作工作假设，均值优势不能直接判别个体。')
        eta=a.get('sample_eta2',{})
        if eta.get('estimate') is not None:
            e_ci=eta.get('stratified_percentile_ci95')
            w('样本 η²='+num(eta['estimate'])+('，分层自助法 95% 区间 '+ci(e_ci) if e_ci else '，区间未确定')+'。')
        w('各组原始观测范围（非置信区间）：'+'；'.join(f"{g} {ci([v['min'],v['max']])}" for g,v in desc.items())+'。')
        w('与上表方向一致的近似 Hedges g（合并 SD，仅描述）：'+'；'.join(
            f"{first} − {second} {num((-1 if rev else 1)*a['contrasts'][i]['hedges_g_approx'])}"
            for i,first,second,rev in active)+'。' if active else '')
        bft=a.get('brown_forsythe')
        if bft:
            w("组内 Shapiro p（按上文组序）为 "+'、'.join(pv(v.get('shapiro',{}).get('p')) for v in desc.values())+"。Brown–Forsythe p="+pv(bft['p'])+"。")
        for flag,meaning in [('same_row','全字段相同行'),('iqr','组内 IQR 标记')]:
            ids={q['__row'] for q in flags if q[flag]=='True'}
            if ids:
                values=[q[p['group']]+' 第'+q['__row']+'条（'+q[p['y']]+'）' for q in used if q['__row'] in ids]
                w(f"{meaning}共 {len(ids)} 条。按本次快照列出其中的入选行（至多6条）"+'、'.join(values[:6])+'。')
        for label,item in ss.items():
            b=item['result']
            if 'contrasts' not in b:continue
            name={'unique_full_rows':'折叠全同记录','omit_y_or_difference_flags':'仅试算排除组内 IQR 标记'}[label]
            parts=[]
            for i,first,second,rev in active:
                v=next((q for q in b['contrasts'] if {q['first'],q['second']}=={first,second}),None)
                if v is None:continue
                sign=1 if v['first']==first else -1
                lo,hi=sorted(sign*t for t in v['family_ci95'])
                decision='at_least' if lo>=d else 'below' if hi<d else 'uncertain'
                old=h[i*2+int(rev)]['versus_minimum']
                if old in labels:
                    if decision!=old:changes.append(f'{name}时 {first} − {second} 从“{labels[old]}”变为“{labels[decision]}”')
                    change='，判定改为'+labels[decision] if decision!=old else '，判定不变'
                    parts.append(f"{first} − {second} 为 {num(sign*v['estimate'])} {ci([lo,hi])}"+change)
            w(f"{name}后 n={item['n']}。"+('；'.join(parts)+'。' if parts else '明细见敏感性表。'))
        if changes:intro.append('优先核实敏感比较。'+'；'.join(changes)+'。')
        if any(t in ss for t in ('unique_full_rows','omit_y_or_difference_flags')):
            intro.append('仅凭全同或统计标记不能删行，主分析保留身份或成因未明的观测。')
    elif 'within' in a:
        left,right=a['margins'];v=a['within']
        if h:
            intro.append(f"就两个水平都有记录的键而言，同键等权差为 {num(v['estimate'])} {u}"+vs(0)+'。未匹配行差受两端构成和重复次数影响，全域斜率概括整个取值范围，均不能替代同键对照。')
            if len(h)>1:intro.append('按全域直线换算的变化量为 '+num(a['linear_change'])+' '+u+vs(1)+'。相同键不保证批次或条件相同，不能直接推广到没有配对的键。')
        w(f"**同键比较**　{a['overlap']} 个键覆盖两个水平，两个水平各有 {a['blocks_at_levels'][0]}、{a['blocks_at_levels'][1]} 个不同键。同键同水平先平均，再按键等权。后减前均差 {num(v['estimate'])} {u}（配对 t，df={v['df']}，p={pv(v['p'])}，95% 区间 {ci(v['ci95'])}）{vs(0)}。")
        w(f"**行均值**　{left['level']} 与 {right['level']} {p['x_unit']} 分别有 {left['n']} 行和 {right['n']} 行，均值 {num(left['mean'])} 与 {num(right['mean'])} {u}，未匹配差 {num(right['mean']-left['mean'])} {u}。")
        w(f"**线性趋势**　{r['n_used']} 行，按 {a['clusters']} 个键聚类。斜率 {num(a['slope'])} {u}/{p['x_unit']}，跨 {num(right['level']-left['level'])} {p['x_unit']} 折合 {num(a['linear_change'])} {u}（CR1 95% 区间 {ci(a['linear_change_ci95'])}）。")
        w(f"重叠键只占起始水平的 {a['overlap']/a['blocks_at_levels'][0]:.1%}，占结束水平的 {a['overlap']/a['blocks_at_levels'][1]:.1%}。")
        for lab,name in [('unique_full_rows','折叠全同记录'),('omit_x_flags','去掉自变量 IQR 标记')]:
            if lab not in ss:continue
            q=ss[lab];t=q['result']
            if t.get('slope') is not None:
                w(f"仅试算{name}后 n={q['n']}，斜率 {num(t['slope'])} {u}/{p['x_unit']}，同键差 {num(t.get('within',{}).get('estimate'))} {u}。")
    elif 'direction' in a:
        n=r['n_used'];delta=a['difference']
        w(f"**{p['y']} − {p['x']}（{u}）**　{r['n_raw']} 行，去除已确认重复 {r['dedup_removed']} 行，完整配对 n={n}。均差 {num(a['estimate'])}，95% 区间 {ci(a['ci95'])}{vs(0)}。t({a['df']})={num(a['stat'])}，双侧 p={pv(a['p'])}，中位数 {num(delta['median'])}。")
        q=ss.get('omit_y_or_difference_flags')
        def pairline(name,n,t):
            if t.get('ci95') is None or None in t['ci95']:return
            low,high=t['ci95']
            state=('达到最低优势' if low>=d else '低于门槛' if high<d else '跨门槛，未定') if h else '未设门槛'
            w(f"|{name}|{n}|{num(t['estimate'])}|{ci([low,high])}|{num(t['stat'])} ({t['df']})|{pv(t['p'])}|{state}|")
        table=['|配对口径|对数|均差|95% 区间|t (df)|双侧 p|区间判读|','|---|---:|---:|---|---|---:|---|']
        lines=table
        w=lines.append
        pairline('主分析',n,a)
        if q:pairline('仅试算排除标记',q['n'],q['result'])
        lines=['\n'.join(lines)];w=lines.append
        intro.append(f"**{p['y']} − {p['x']}（{u}）**　原始 {r['n_raw']} 行，去除已确认重复 {r['dedup_removed']} 行。"+(f"最低均差为 {num(d)} {u}。" if h else '')+"主分析保留极端差。统计标记只供核查。")
        w(f"差值中位数 {num(delta['median'])}，SD {num(delta['sd'])}，偏度 {num(delta.get('skew'))}，Shapiro p={pv((delta.get('shapiro') or {}).get('p'))}。小样本下偏斜会影响 t 区间的可靠性。")
        sig=a.get('sign_test_two_sided')
        if sig and sig.get('n'):
            w(f"符号检验先去掉 {a['zero_differences']} 个零差，余下 {sig['n']} 对中有 {sig['positive']} 个正差，双侧 p={pv(sig['p'])}。它检验方向平衡，不能判断均差是否达标。")
        marked={q['__row'] for q in flags if q['iqr']=='True'}
        for row in [q for q in used if q['__row'] in marked][:4]:
            w('差值标记 '+', '.join(k+'='+row[k] for k in p['key'])+f"（原始第 {row['__row']} 条）为 {num(float(row[p['y']])-float(row[p['x']]))} {u}。")
        if N is not None and h:
            total=math.fsum(float(t[p['y']])-float(t[p['x']]) for t in used)
            w(f"设 {N-n} 个未观测差值的均值为 x，全部 {N} 个单位的均差为 ({num(total)} + {N-n}×x)/{N}。点估计达到 {num(d)} 须 x≥{num(h[0]['missing_mean_needed_for_point'])} {u}。临界值只用于合并点估计，既不能预测缺失值，也不能保证区间达标。若 x=0，合并均差为 {num(h[0]['full_mean_if_missing_zero'])} {u}。")
    else:raise ValueError('use original statistics for this estimand')
    return (''.join(intro)+'\n\n' if intro else '')+'\n\n'.join(lines)

if __name__=='__main__':
    print(emit(Path(sys.argv[1]),float(sys.argv[2]) if len(sys.argv)>2 else None,int(sys.argv[3]) if len(sys.argv)>3 else None))
