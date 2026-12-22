"""Independent observational units, two-sided 95% intervals. No automatic design inference."""
import itertools
import numpy as np
from scipy import stats as st

def normal(a):
    if len(a)<3 or np.ptp(a)==0:
        return None
    fun=st.shapiro if len(a)<=5000 else st.normaltest
    v,p=fun(a)
    return dict(test=fun.__name__,statistic=v,p=p)

def desc(a):
    d=dict(n=len(a),mean=a.mean(),median=np.median(a),q=np.quantile(a,[.25,.75]),
           min=a.min(),max=a.max(),normal=normal(a),sd=None,mean_ci=None)
    if len(a)>1:
        sd=a.std(ddof=1)
        d.update(sd=sd,mean_ci=a.mean()+np.array([-1,1])*st.t.ppf(.975,len(a)-1)*sd/np.sqrt(len(a)))
    return d

def groups(frame,g,y,method):
    data={str(k):v[y].to_numpy(float) for k,v in frame.groupby(g,sort=True,observed=True)}
    a=list(data.values())
    n=np.array(list(map(len,a)))
    k=len(n)
    d=dict(group=g,y=y,groups={z:desc(v) for z,v in data.items()},pairs=[])
    if method=='describe':
        for item in d['groups'].values():item['normal']=None
        return d
    if k<2 or n.min()<3 or any(np.ptp(v)==0 for v in a):
        d['gap']='组不足两组、组内少于3个有效观测或常数列。仅描述，不能沿用独立组推断。'
        return d
    f,p=st.levene(*a,center='median')
    d['levene_median']=dict(statistic=f,p=p)
    nonnormal=any(v['normal']['p']<.05 for v in d['groups'].values())
    if method=='screen':
        if not np.isfinite(p):
            d['gap']='方差诊断未定义，请结合设计手动选法'
            return d
        method='rank' if nonnormal else ('welch' if p<.05 else 'anova')
    m=np.array([v.mean() for v in a])
    s2=np.array([v.var(ddof=1) for v in a])
    N=sum(n)
    d['method']=method
    if method=='rank':
        h,p=st.kruskal(*a)
        d.update(statistic=h,p=p,df=k-1,epsilon2=h/(N-1),posthoc='Mann–Whitney / Holm')
    elif method in ['anova','welch']:
        ss=sum(n*(m-np.average(m,weights=n))**2)
        within=sum((n-1)*s2)
        d['descriptive_eta2']=ss/(ss+within)
        if method=='anova':
            f,p=st.f_oneway(*a)
            d.update(statistic=f,p=p,df=[k-1,N-k],posthoc='Tukey–Kramer')
        else:
            w=n/s2
            T=sum((1-w/sum(w))**2/(n-1))/(k*k-1)
            f=sum(w*(m-np.average(m,weights=w))**2)/(k-1)/(1+2*(k-2)*T)
            df2=1/(3*T)
            d.update(statistic=f,p=st.f.sf(f,k-1,df2),df=[k-1,df2],posthoc='Games–Howell')
    else:
        raise ValueError('group method must be anova, rank, welch, describe or screen')
    for i,j in itertools.combinations(range(k),2):
        l,r=a[i],a[j]
        pair=dict(left=list(data)[i],right=list(data)[j],mean_diff=m[i]-m[j])
        if method=='rank':
            u,p=st.mannwhitneyu(l,r,alternative='two-sided')
            # Bounded differences on mean sign(L-R). Changing one record
            # changes the effect by at most 2/n_left or 2/n_right.
            rb=2*u/(len(l)*len(r))-1
            count=k*(k-1)//2
            half=np.sqrt(2*(1/len(l)+1/len(r))*np.log(2*count/.05))
            pair.update(U=u,p=p,rank_biserial=rb,
                        simultaneous_rank_ci=[max(-1,rb-half),min(1,rb+half)],
                        interval_method='McDiarmid + Bonferroni',half_width=half,
                        complete_separation=bool(abs(rb)==1))
        else:
            if method=='anova':
                df=N-k
                se=np.sqrt(within/df*(1/n[i]+1/n[j])/2)
            else:
                x,z=s2[i]/n[i],s2[j]/n[j]
                se=np.sqrt((x+z)/2)
                df=(x+z)**2/(x*x/(n[i]-1)+z*z/(n[j]-1))
            q=abs(m[i]-m[j])/se
            half=st.studentized_range.ppf(.95,k,df)*se
            pair.update(df=df,adjusted_p=st.studentized_range.sf(q,k,df),
                        simultaneous_mean_ci=[m[i]-m[j]-half,m[i]-m[j]+half])
        d['pairs'].append(pair)
    if method=='rank':
        high=0
        for num,x in enumerate(sorted(d['pairs'],key=lambda v:v['p'])):
            high=max(high,min(1,x['p']*(len(d['pairs'])-num)))
            x['adjusted_p']=high
    return d

def relation(frame,x,y,method,ols):
    a,b=frame[x].to_numpy(float),frame[y].to_numpy(float)
    n=len(a)
    d=dict(x=x,y=y,n=n,normal_x=normal(a),normal_y=normal(b))
    if n<4 or min(np.ptp(a),np.ptp(b))==0:
        d['gap']='完整对不足4或存在常数列，相关或回归未估计'
        return d
    if method=='screen':
        method='spearman' if min(d['normal_x']['p'],d['normal_y']['p'])<.05 else 'pearson'
    if method not in ['pearson','spearman']:raise ValueError(method)
    r,p=(st.pearsonr if method=='pearson' else st.spearmanr)(a,b)
    d.update(method=method,r=r,p=p)
    rng=np.random.default_rng(2741)
    boot=[]
    for _ in range(2000):
        ids=rng.integers(0,n,n)
        s,t=a[ids],b[ids]
        if np.ptp(s) and np.ptp(t):
            if method=='spearman':s,t=st.rankdata(s),st.rankdata(t)
            boot.append(np.corrcoef(s,t)[0,1])
    d['bootstrap_valid']=len(boot)
    d['ci']=np.percentile(boot,[2.5,97.5]) if len(boot)>=1900 else None
    if ols:
        fit=st.linregress(a,b)
        res=b-fit.intercept-fit.slope*a
        ci=fit.slope+np.array([-1,1])*st.t.ppf(.975,n-2)*fit.stderr
        lm=n*st.linregress(a,res**2).rvalue**2 if np.ptp(res**2) else None
        d['ols']=dict(intercept=fit.intercept,slope=fit.slope,ci=ci,r2=fit.rvalue**2,p=fit.pvalue,
                      residual=normal(res),BP_LM=lm,BP_p=st.chi2.sf(lm,1) if lm is not None else None)
        # HC3 sandwich variance for the slope, conditional on the observed design.
        dx=a-a.mean()
        h=1/n+dx**2/sum(dx**2)
        if np.max(h)<1-1e-10:
            se=np.linalg.norm(dx*res/(1-h))/sum(dx**2)
            d['ols']['hc3_ci']=fit.slope+np.array([-1,1])*st.norm.ppf(.975)*se
        d['by_x']=[dict(x=z,n=len(v),mean=v[y].mean(),residual_mean=v[y].mean()-fit.intercept-fit.slope*z)
                   for z,v in frame.groupby(x,observed=True)] if frame[x].nunique()<=40 else []
        # Compact summaries for diagnostic plots and model-authored drivers.
        # Collapse repeated x; otherwise split at quantiles, never separate ties.
        chunks=frame.groupby(x,observed=True) if d['by_x'] else frame.groupby(
            pd.qcut(frame[x],10,duplicates='drop'),observed=True)
        d['ols']['bands']=[]
        for _,v in chunks:
            mu=v[y].mean()
            estimated=fit.intercept+fit.slope*v[x].mean()
            d['ols']['bands'].append(dict(x_min=v[x].min(),x_max=v[x].max(),
                n=len(v),observed=mu,fitted=estimated,fit_diff=mu-estimated))
    return d
