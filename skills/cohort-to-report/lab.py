"""Small reusable analysis primitives. Call from a model-authored, reviewable run.py."""
from pathlib import Path
import sys,sqlite3,shutil,json,hashlib,platform,math
from contextlib import closing
import numpy as np
import pandas as pd
import scipy
import methods

def pure(v):
    if isinstance(v,(list,tuple,np.ndarray)):return [pure(z) for z in v]
    if isinstance(v,dict):return {str(k):pure(x) for k,x in v.items()}
    if isinstance(v,np.generic):return pure(v.item())
    if isinstance(v,float) and not math.isfinite(v):return None
    return v

def save(p,d):
    p.write_text(json.dumps(pure(d),ensure_ascii=False,indent=2,allow_nan=False,default=str),'utf8')

def fmt(x):
    if x is None:return '未估计'
    if isinstance(x,(list,tuple,np.ndarray)):return '['+', '.join(map(fmt,x))+']'
    return f'{x:.5g}' if np.isfinite(x) else '未定义'

def norm(d):
    return f"{d['test']} p={fmt(d['p'])}" if d else '未做检验'

def summarise(d):
    if 'groups' in d:
        order=sorted(d['groups'],key=lambda z:d['groups'][z]['mean'],reverse=True)
        return '各组均值从高到低为 '+'，'.join(f"{k} {fmt(d['groups'][k]['mean'])}" for k in order)
    if 'r' in d:return f"{d['method']} 系数 {fmt(d['r'])}，95% CI {fmt(d['ci'])}"
    return d.get('gap','')

def details(d):
    lines=[]
    if 'groups' in d:
        lines+=['|组别|有效 n|均值|样本 SD|中位数|Q1, Q3|正态性|','|---|---:|---:|---:|---:|---|---|']
        for k,v in d['groups'].items():
            lines.append(f"|{k}|{v['n']}|{fmt(v['mean'])}|{fmt(v['sd'])}|{fmt(v['median'])}|{fmt(v['q'])}|{norm(v['normal'])}|")
        if 'p' in d:
            rank=d['method']=='rank'
            a=d['levene_median']
            name={'anova':'单因素 ANOVA F','welch':'Welch F','rank':'Kruskal–Wallis H'}[d['method']]
            effect='秩 ε² = H/(N−1)' if rank else '描述性 η² = 组间平方和/总平方和'
            lines+=['',f"Levene（中位数中心）统计量={fmt(a['statistic'])}，p={fmt(a['p'])}。{name}={fmt(d['statistic'])}，df={fmt(d['df'])}，p={fmt(d['p'])}。{effect}={fmt(d.get('epsilon2',d.get('descriptive_eta2')))}。",
                    '',d['posthoc']+'，方向均为左组减右组。'+
                    ('效应为秩二列相关，正值表示左组较大更常见。效应按 2U/(n左×n右)−1 计算。各组内独立同分布且组间独立时，用有界差分不等式与 Bonferroni 给出保守的同时 95% 区间。校正 p 采用 Holm，区间与检验并非互相反演。各组形状不同时不作中位数差解释。' if rank else '效应为原量纲均值差，列出族内同时 95% 区间。'),
                    '','|左组|右组|均值差|效应|区间|校正 p|'+('U|' if rank else ''),'|---|---|---:|---:|---|---:|'+('---:|' if rank else '')]
            for t in d['pairs']:
                e=t.get('rank_biserial',t['mean_diff'])
                ci=t.get('simultaneous_rank_ci',t.get('simultaneous_mean_ci'))
                lines.append(f"|{t['left']}|{t['right']}|{fmt(t['mean_diff'])}|{fmt(e)}|{fmt(ci)}|{fmt(t['adjusted_p'])}|"+(fmt(t['U'])+'|' if rank else ''))
            for t in d['pairs']:
                if t.get('complete_separation'):
                    lines+=['',f"{t['left']} 与 {t['right']} 在这批样本中完全分离。组内重抽样会重复同一极端秩效应，无法反映总体不确定性。表中区间为保守界，不能据此断言总体也完全分离。"]
    elif 'r' in d:
        lines+=[f"{d['x']} {norm(d['normal_x'])}。{d['y']} {norm(d['normal_y'])}。双侧 p={fmt(d['p'])}，按观测对重抽样，取 2.5% 和 97.5% 分位数。有效次数为  {d['bootstrap_valid']}/2000。"]
        if 'strata' in d:
            t=d['strata']
            lines+=['',f"按 {t['column']} 分层，沿用总体方法，仅作描述（组别缺失 {t['missing']} 条）。",
                    '','|组|有效 n|组内系数|','|---|---:|---:|']
            for row in t['rows']:lines.append(f"|{row['group']}|{row['n']}|{fmt(row['r'])}|")
        if d.get('ols'):
            a=d['ols']
            lines+=['',f"用全部 {d['n']} 对完整记录作线性拟合 y = {fmt(a['intercept'])} + ({fmt(a['slope'])}) x。斜率常规 95% CI {fmt(a['ci'])}，双侧 p={fmt(a['p'])}，R²={fmt(a['r2'])}。HC3 稳健标准误的近似 95% CI {fmt(a.get('hc3_ci'))}。",
                    f"残差 {norm(a['residual'])}，平方残差对 x 辅助回归 nR²={fmt(a['BP_LM'])}，异方差检验 p={fmt(a['BP_p'])}。"]
            if d.get('by_x'):
                lines+=['','|x|n|观察均值|均值减拟合值|','|---:|---:|---:|---:|']
                for b in d['by_x']: lines.append('|'+ '|'.join(fmt(z) for z in b.values())+'|')
    if d.get('gap'):lines+=['',d['gap']]
    return lines

class Study:
    def __init__(self,src,out,file,numeric=(),dedup=None,flags=(),units=None,encoding='utf-8-sig',na=('',),**read_options):
        self.src,self.out=Path(src),Path(out)
        o=self.out
        o.mkdir(exist_ok=True,parents=True)
        if any(o.iterdir()):raise ValueError('use a fresh empty output directory')
        self.case=json.loads((self.src/'case.json').read_text('utf-8-sig'))
        self.a={};self.sql=[];self.gaps=[];self.sources={};self.units=units or {};self.fig=None
        self.file=file
        self.notes=[]
        (o/'raw').mkdir()
        save(o/'result.json',dict(case_id=self.case.get('case_id'),status='partial',
              output_contract=self.case.get('output_contract'),uncertainty=['执行未完成']))
        for f in ['case.json','task.md',file]:
            if (self.src/f).is_file():self.snapshot(f)
        p=self.snapshot(file)
        if p.suffix.lower()=='.xlsx':
            orig=pd.read_excel(p,dtype=str,keep_default_na=False,**read_options)
            encoding='xlsx'
        else:
            orig=pd.read_csv(p,dtype=str,keep_default_na=False,encoding=encoding,skip_blank_lines=False,**read_options)
        orig.index=np.arange(1,len(orig)+1)
        if orig.empty:self.gaps.append('输入表没有数据记录')
        df=orig.mask(orig.isin(list(na)))
        self.q=dict(file=file,encoding=encoding,columns=list(orig),units=self.units,rows=len(df),
                    missing=df.isna().sum().to_dict(),missing_codes=list(na),invalid={},flags={},
                    exact_excess=int(orig.duplicated().sum()),dedup=dedup)
        events=[]
        def event(mask,col,action):
            for i in orig.index[mask]:
                events.append([i,col,orig.at[i,col] if col in orig else '',action])
        for c in orig:event(df[c].isna(),c,'missing')
        for c in numeric:
            if c not in df:
                self.gaps.append('缺少数值列 '+c)
                continue
            v=pd.to_numeric(df[c],errors='coerce').replace([np.inf,-np.inf],np.nan)
            mask=v.isna()&df[c].notna()
            event(mask,c,'invalid -> null')
            self.q['invalid'][c]=int(mask.sum())
            df[c]=v
        self.raw=df.copy()
        if dedup is not None and dedup!='all' and not isinstance(dedup,list):raise ValueError('dedup expects list, all or None')
        keys=list(orig) if dedup=='all' else dedup
        drop=pd.Series(False,index=orig.index)
        if keys:
            drop=orig.duplicated(subset=keys,keep='first')
            if dedup!='all':drop &= df[keys].notna().all(axis=1)
            for i in orig.index[drop]:
                first=orig.index[orig[keys].eq(orig.loc[i,keys]).all(axis=1)][0]
                events.append([i,'*',json.dumps(orig.loc[i].to_dict(),ensure_ascii=False),f'duplicate of {first}'])
        df=df.loc[~drop].copy()
        self.q.update(removed=list(orig.index[drop]),retained=len(df))
        for c in flags:
            if c not in df or not df[c].notna().any():
                self.gaps.append('无法计算异常界限 '+c)
                continue
            lo,hi=df[c].quantile([.25,.75])
            low,high=lo-1.5*(hi-lo),hi+1.5*(hi-lo)
            flagged=(df[c]<low)|(df[c]>high)
            self.q['flags'][c]=dict(bounds=[low,high],lower=low,upper=high,n=int(flagged.sum()),records=list(df.index[flagged]))
            event(flagged.reindex(orig.index,fill_value=False),c,'outside 1.5 IQR; retained')
        self.q=pure(self.q)
        self.df=df
        df.to_csv(o/'clean.csv',index=False)
        pd.DataFrame({'clean_record':range(1,len(df)+1),'source_record':df.index}).to_csv(o/'records.csv',index=False)
        pd.DataFrame(events,columns=['source_record','column','original','action']).to_csv(o/'decisions.csv',index=False)
        save(o/'quality.json',self.q)
        self.checkpoint()

    def snapshot(self,f):
        if not (self.src/f).is_file():raise FileNotFoundError('材料缺失 '+str(f))
        p=(self.src/f).resolve(strict=True)
        if not p.is_relative_to(self.src.resolve()):raise ValueError('outside source')
        q=self.out/'raw'/p.relative_to(self.src.resolve())
        q.parent.mkdir(parents=True,exist_ok=True)
        if not q.exists():shutil.copyfile(p,q)
        self.sources[str(f)]=hashlib.sha256(q.read_bytes()).hexdigest()
        return q

    def checkpoint(self):
        save(self.out/'stats.json',dict(analyses=self.a,queries=self.sql))
        save(self.out/'result.json',dict(case_id=self.case['case_id'],output_contract=self.case.get('output_contract'),
             status='partial',sources=self.sources,changes=self.q,analyses=self.a,queries=self.sql,
             uncertainty=self.gaps+['等待报告与契约核对']))

    def compare(self,group,y,method,reason,key='comparison'):
        return self.measure(key,'groups',group,y,method or 'describe',reason)

    def associate(self,x,y,method,reason,ols=False,strata=None,key='association'):
        r=self.measure(key,'relation',x,y,method,reason,ols)
        if strata and 'r' in r:
            self.by_group(key,strata)
        return r

    def reconcile(self,file,table,value,group=None):
        """Recompute count and mean on unfiltered records. Null keys are retained."""
        quote=lambda s:'"'+s.replace('"','""')+'"'
        g=quote(group) if group else None
        sql='SELECT '+(g+' AS category, ' if g else '')+'COUNT(*) AS n, COUNT('+quote(value)+') AS valid, AVG('+quote(value)+') AS average FROM '+quote(table)
        if g:sql+=' GROUP BY '+g+' ORDER BY '+g
        q=self.query(file,sql)
        if 'error' in q:return q
        try:
            def summary(frame):
                if group:
                    v=frame.groupby(group,dropna=False)[value].agg(['size','count','mean']).reset_index()
                    v.columns=['category','n','valid','average']
                    return v
                v=frame[value]
                return pd.DataFrame([dict(n=len(v),valid=v.count(),average=v.mean())])
            a,b=summary(self.raw),pd.DataFrame(q['rows'])
            q['reference']=pure(a.to_dict('records'))
            q['clean']=pure(summary(self.df).to_dict('records'))
            if group:
                for z in [a,b]:
                    z['category']=z.category.astype('string')
                    z.sort_values('category',inplace=True)
            pd.testing.assert_frame_equal(a.reset_index(drop=True),b.reset_index(drop=True),check_dtype=False,
                                          check_exact=False,rtol=1e-8,atol=1e-10)
            q['matched']=True
        except Exception as e:
            q['error']='原表汇总与数据库比较未通过 '+str(e)
            self.gaps.append(q['error'])
        self.checkpoint()
        return q


    def measure(self,key,kind,x,y,method,reason,ols=False):
        if not key.isidentifier() or key in self.a:raise ValueError('require unique identifier')
        if kind=='describe':kind,method='groups','describe'
        rec=self.a[key]=dict(kind=kind,x=x,y=y,reason=reason,requested=method)
        try:
            for label,frame in [('main',self.df),('undropped',self.raw)]:
                if label=='undropped' and len(frame)==len(self.df):break
                z=frame[[x,y]].dropna()
                if z.empty:raise ValueError('无有效记录')
                if kind=='groups':d=methods.groups(z,x,y,method)
                elif kind=='relation':d=methods.relation(z,x,y,method,ols)
                else:raise ValueError('unknown kind')
                rec[label]=pure(dict(d,n=len(z),records=list(z.index)))
                if 'gap' in d:self.gaps.append(key+' '+label+' '+d['gap'])
        except Exception as e:
            rec['error']=str(e)
            self.gaps.append(key+' 计算失败 '+str(e))
        self.checkpoint()
        return rec.get('main',{})

    def by_group(self,key,group):
        """Same correlation, split by stratum, no multiple testing claims."""
        from scipy import stats
        r=self.a[key]
        if 'main' not in r or group in (r['x'], r['y']) or group not in self.df or 'r' not in r['main']:
            self.gaps.append('分层列无效或相关结果不可用 '+str(group))
            return []
        d=r['main']
        fn=stats.spearmanr if d['method']=='spearman' else stats.pearsonr
        rows=[]
        z=self.df.loc[d['records']]
        for k,f in z.groupby(group,observed=True):
            a,b=f[r['x']],f[r['y']]
            est=fn(a,b)[0] if len(f)>=4 and a.nunique()>1 and b.nunique()>1 else None
            rows.append(dict(group=str(k),n=len(f),r=est,records=list(f.index)))
        d['strata']=dict(column=group,rows=pure(rows),missing=int(z[group].isna().sum()))
        self.checkpoint()
        return d['strata']['rows']

    def query(self,file,sql,expected=None):
        q=dict(file=str(file),sql=sql)
        self.sql.append(q)
        try:
            p=self.snapshot(file)
            if not sql.lstrip().lower().startswith(('select ','select\n','with ')):raise ValueError('read-only SELECT required')
            with closing(sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True)) as con:
                con.execute('pragma query_only=on')
                q['schema']=con.execute("SELECT name,sql FROM sqlite_master WHERE type IN ('table','view')").fetchall()
                rows=pd.read_sql_query(sql,con)
            q.update(rows=rows.to_dict('records'),count=len(rows))
            rows.to_csv(self.out/f'query{len(self.sql)}.csv',index=False)
            if expected is not None:
                q['reference']=expected.to_dict('records')
                pd.testing.assert_frame_equal(rows.reset_index(drop=True),expected.reset_index(drop=True),check_dtype=False,check_exact=False,rtol=1e-8,atol=1e-10)
                q['matched']=True
        except Exception as e:
            q['error']=str(e)
            self.gaps.append('SQL 或对账失败 '+str(e))
        self.checkpoint()
        return q

    def figure(self,key,xlabel,ylabel,title):
        import plot
        r=self.a[key]
        if 'main' not in r:
            self.gaps.append('图件缺少有效观测 '+key)
            self.checkpoint()
            return
        d=r['main']
        frame=self.df.loc[d['records']]
        data=pd.DataFrame(dict(record=frame.index,x=frame[r['x']],y=frame[r['y']]))
        txt=f"n = {len(data)}"
        if r['kind']=='groups':
            data=data.sort_values('x',kind='stable')
            title=f'{ylabel} by {xlabel}'
        elif 'r' in d:
            txt+=f"    {d['method']} = {d['r']:.3f}"
            if d.get('ols'):
                a=d['ols']
                data['fit']=a['intercept']+data.x*a['slope']
                txt+=f"    OLS R² = {a['r2']:.3f}"
                if d.get('by_x'):data['bin_mean']=data.groupby('x').y.transform('mean')
        self.fig=dict(key=key,n=len(data),kind=r['kind'],xlabel=xlabel,ylabel=ylabel,title=title,annotation=txt)
        data.to_csv(self.out/'figure_data.csv',index=False)
        save(self.out/'figure_spec.json',self.fig)
        shutil.copyfile(Path(__file__).with_name('plot.py'),self.out/'plot.py')
        plot.draw(self.out)

    def facts(self):
        """Numeric contrasts only. Interpretation belongs to the caller."""
        q=self.q
        lines=[]
        for key,rec in self.a.items():
            if 'main' not in rec:continue
            d=rec['main']
            old=rec.get('undropped',{})
            x,y=rec['x'],rec['y']
            unit=' '+self.units[y] if y in self.units else ''
            if 'groups' in d:
                lines.append(f"{y} 按 {x} 分组，共 {d['n']} 个有效值。"+'，'.join(
                    f"{k} 组均值 {fmt(v['mean'])}{unit}（n={v['n']}）" for k,v in d['groups'].items())+'。')
                if d['pairs']:
                    pairs=sorted(d['pairs'],key=lambda p:abs(p['mean_diff']))
                    rank=d['method']=='rank'
                    name={'rank':'Kruskal–Wallis','anova':'ANOVA','welch':'Welch ANOVA'}[d['method']]
                    effect='秩 ε²='+fmt(d['epsilon2']) if rank else '描述性 η²='+fmt(d['descriptive_eta2'])
                    lines.append(f"{name} p={fmt(d['p'])}，{effect}。")
                    items=[('两组',pairs[0])] if len(pairs)==1 else [('均值相距最远的两组',pairs[-1]),('均值最接近的两组',pairs[0])]
                    for label,p in items:
                        stat=(f"秩二列相关 {fmt(p['rank_biserial'])}，保守同时 95% CI {fmt(p['simultaneous_rank_ci'])}，秩检验" if rank
                              else f"同时 95% CI {fmt(p['simultaneous_mean_ci'])}{unit}，")
                        lines.append(f"{label}为 {p['left']} 与 {p['right']}，前者减后者为 {fmt(p['mean_diff'])}{unit}，{stat}校正 p={fmt(p['adjusted_p'])}。")
                    if 'p' in old:lines.append(f"保留重复时 n={old['n']}，{old['method']} 的 p={fmt(old['p'])}。")
            if 'r' in d:
                lines.append(f"{x} 与 {y} 有 {d['n']} 对完整观测，{summarise(d)}，p={fmt(d['p'])}。")
                if d.get('strata'):
                    lines.append('按 '+d['strata']['column']+' 分层后各组系数为 '+ '、'.join(
                        f"{v['group']} 组 {fmt(v['r'])}" for v in d['strata']['rows'])+'。')
                if 'ols' in d:
                    a=d['ols']
                    scale=unit+'/'+self.units[x] if x in self.units and unit else ''
                    lines.append(f"直线拟合斜率 {fmt(a['slope'])}{scale}，常规 95% CI {fmt(a['ci'])}，R²={fmt(a['r2'])}。")
                if 'r' in old:lines.append(f"保留重复时 n={old['n']}，{old['method']} 系数 {fmt(old['r'])}。")
        for t in self.sql:
            if t.get('matched') and 'clean' in t:
                lines.append(f"数据库 {t['file']} 的计数与均值同未去重原表逐格一致。")
                if q['removed']:lines.append('清洗后的汇总单独列出，不作为数据库校验基准。')
        lines.append(f"共读入 {q['rows']} 行，去重移除 {len(q['removed'])} 行，保留 {q['retained']} 行。")
        return ''.join(lines)

    def deliver(self,title,interpretation,limits,status,driver='run.py',fields=None):
        return self.finish(title,self.facts()+'\n\n'+interpretation,limits,status,fields=fields,driver=driver)


    def finish(self,title,summary,limits,status,fields=None,driver='run.py'):
        import matplotlib
        o=self.out
        self.checkpoint()
        q=self.q
        lines=['# '+title,'',summary,'','## 结果与判断依据']
        for key,r in self.a.items():
            lines+=['','### '+key+' · '+r['x']+' / '+r['y'],'',r['reason'],'']
            for label,desc in [('main','主分析'),('undropped','敏感性复算（保留重复记录）')]:
                if label not in r:continue
                d=r[label]
                lines+=[f"{desc}，n={d['n']}。{summarise(d)}。",'']+details(d)+['']
        if self.fig:
            f=self.fig
            caption=('点为有效观测，横向轻微错开。至少三点时箱体为 Q1 到 Q3，横线为中位数，须止于 1.5 IQR 范围内的最远观测。' if f['kind']=='groups'
                     else '每点是一对完整记录。'+('直线为最小二乘拟合。' if self.a[f['key']]['main'].get('ols') else '')+
                     ('菱形标出同一横坐标的样本均值。' if self.a[f['key']]['main'].get('by_x') else ''))
            lines+=['',f"![{f['title']}](figure.png)",'',f"{f['xlabel']} / {f['ylabel']}，n={f['n']}。"+caption,'']
        for i,t in enumerate(self.sql,1):
            lines+=['',f"### 数据库核对 {i} · {t['file']}",'', '~~~sql',t['sql'],'~~~','']
            for row in t.get('rows',[])[:12]:lines.append('- '+'，'.join(f'{k}={v}' for k,v in row.items()))
            if t.get('count',0)>12:lines.append(f"完整 {t['count']} 行见 query{i}.csv。")
            if t.get('clean') and q['removed']:
                lines.append('清洗表另计，不能用其均值直接验证原始库。')
                for row in t['clean'][:12]:lines.append('- '+'，'.join(f'{k}={v}' for k,v in row.items()))
            if t.get('count')==0:lines.append('查询返回零行。')
            if t.get('matched'):lines.append('数据库与独立计算的参照表逐格相符，参照值见 stats.json。')
            if t.get('error'):lines.append(t['error'])
        lines+=['','## 数据处理','',f"{self.file} 读入 {q['rows']} 行，整行完全重复的多余记录 {q['exact_excess']} 条。"+
                (f"按 {q['dedup']} 保留首次，去掉 {len(q['removed'])} 行。" if q['dedup'] else '不删重复。')+
                f"清洗表保留 {q['retained']} 行。分析分别取所需字段完整的记录，不填补。原始记录从首条数据记为 1。",
                f"原始缺失单元格 {sum(q['missing'].values())} 个，另有非法或非有限数值 {sum(q['invalid'].values())} 个置空。字段单位按字典记录为 {q['units'] or '未指定'}。"]
        for c,v in q['flags'].items():
            lines.append(f"- {c} 的 Q1−1.5 IQR 至 Q3+1.5 IQR 为 {fmt(v['bounds'])}，界外 {v['n']} 条，标记保留。"+(f"源记录号 {v['records'][:10]}，完整标记见 quality.json。" if v['n'] else ''))
        lines+=['','## 解释边界和待处理事项','']+['- '+x for x in list(limits)+self.gaps]
        lines+=['','## 复核','', 'raw/ 保存原件。records.csv 连接清洗表与原记录，decisions.csv 记录变更，quality.json 列出各列缺失与标记。stats.json 的各分析 main.records 定位原始记录，undropped 为未去重口径。涉及重抽样时用种子 2741、2000 次。']
        (o/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
        code=o/'code'
        code.mkdir(exist_ok=True)
        for f in ['lab.py','methods.py','plot.py']:shutil.copyfile(Path(__file__).with_name(f),code/f)
        shutil.copyfile(driver,o/'run.py')
        con=self.case.get('output_contract',{})
        result=dict(case_id=self.case['case_id'],output_contract=con,status=status,summary=summary,
                    sources=self.sources,quality=q,changes=dict(removed=q['removed'],events='decisions.csv',records='records.csv'),
                    uncertainty=list(limits)+self.gaps,gaps=self.gaps,analyses=self.a,queries=self.sql,figure=self.fig,
                    evidence={key:f'stats.json / analyses / {key} / main / records → raw/{self.file}' for key in self.a},
                    reproduce=dict(python=platform.python_version(),pandas=pd.__version__,numpy=np.__version__,
                      scipy=scipy.__version__,matplotlib=matplotlib.__version__,sqlite=sqlite3.sqlite_version,
                      command='Copy raw/ as input/, code/ as skill/, and run.py into an empty directory. Run python -B run.py; replot with python output/plot.py.'),
                    artifacts=sorted(p.relative_to(o).as_posix() for p in o.rglob('*') if p.is_file()))
        if isinstance(con,dict):
            for k,v in con.items():
                if k in result:continue
                for name in [k,v]:
                    if isinstance(name,str) and name in result['artifacts']:
                        result[k]=name
                        break
        for k,v in (fields or {}).items():
            if k in result and (k not in con or k in ('case_id','status','output_contract')):
                result.setdefault('supplement',{})[k]=v
                continue
            result[k]=v
        if isinstance(con,dict):
            result['unmapped']=[k for k in con if k not in result]
        save(o/'result.json',result)
        return pure(result)
