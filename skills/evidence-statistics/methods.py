"""Numerical routines for explicit analysis plans. Two-sided inference."""
from itertools import combinations
import numpy as np
from scipy import stats as s


def test(t):
    return dict(stat=t.statistic,p=t.pvalue)


def interval(est,se,df,alpha):
    h=s.t.isf(alpha/2,df)*se
    return [est-h,est+h]


def describe(x):
    x=np.asarray(x,float)
    n=len(x)
    if not n:
        return dict(n=0)
    lo,q1,q2,q3,hi=np.percentile(x,[0,25,50,75,100])
    d=dict(n=n,mean=x.mean(),min=lo,q1=q1,median=q2,q3=q3,max=hi,iqr=q3-q1)
    if n>1:
        sd=x.std(ddof=1)
        d.update(sd=sd,sem=sd/np.sqrt(n))
        if hi>lo:
            d['mean_ci95']=interval(d['mean'],d['sem'],n-1,.05)
            if n>=3:
                d.update(skew=s.skew(x,bias=False))
                if n<=5000: d['shapiro']=test(s.shapiro(x))
            if n>=4: d['excess_kurtosis']=s.kurtosis(x,bias=False)
        else: d['constant']=True
    return d


def extreme(x):
    q1,q3=np.quantile(x,[.25,.75])
    w=1.5*(q3-q1)
    return (x<q1-w)|(x>q3+w)


def pair(x,y):
    x,y=np.asarray(x,float),np.asarray(y,float)
    if x.ndim!=1 or x.shape!=y.shape:
        raise ValueError('paired samples must have equal length and one dimension')
    if not len(x):
        return dict(limit='no complete pairs')
    d=x-y
    if not np.isfinite(d).all():
        raise ValueError('resolve incomplete pairs before analysis')
    r=dict(difference=describe(d),zero_differences=int(sum(d==0)),estimate=d.mean())
    nonzero=d[d!=0]
    if len(nonzero):
        positive=int(sum(nonzero>0))
        r['sign_test_two_sided']={'n':len(nonzero),'positive':positive,
            'negative':len(nonzero)-positive,'p':s.binomtest(positive,len(nonzero)).pvalue}
    if len(d)<2 or np.ptp(d)==0:
        return dict(r,limit='insufficient or constant paired differences')
    r.update(method='paired t',df=len(d)-1,dz=d.mean()/d.std(ddof=1),
             ci95=r['difference']['mean_ci95'],**test(s.ttest_1samp(d,0)))
    return r


def eta(groups):
    n=sum(map(len,groups))
    mu=sum(g.sum() for g in groups)/n
    den=sum(np.sum((g-mu)**2) for g in groups)
    if den>0:
        return sum(len(g)*(g.mean()-mu)**2 for g in groups)/den


def compare(groups,method,rng,B):
    names=list(groups)
    v=list(groups.values())
    k=len(v)
    out=dict(descriptions={g:describe(a) for g,a in groups.items()})
    if k<2 or min(map(len,v))<2:
        return dict(out,limit='fewer than two groups or n < 2')
    n=np.array([len(a) for a in v])
    var=np.array([np.var(a,ddof=1) for a in v])
    m=np.array([a.mean() for a in v])
    deviations=[abs(a-np.median(a)) for a in v]
    if any(np.ptp(z)>0 for z in deviations):
        out['brown_forsythe']=dict(df1=k-1,df2=int(n.sum()-k),**test(s.levene(*v,center='median')))
    if method=="describe": return out
    if np.ptp(np.concatenate(v))==0:
        return dict(out,limit='all observations equal')
    if method=='welch':
        if (var<=0).any(): return dict(out,limit='zero within-group variance')
        w=n/var
        h=sum((1-w/w.sum())**2/(n-1))
        f=sum(w*(m-np.average(m,weights=w))**2)/(k-1)/(1+2*(k-2)*h/(k*k-1))
        df2=(k*k-1)/(3*h)
        out['overall']=dict(method='Welch F',F=f,df1=k-1,df2=df2,p=s.f.sf(f,k-1,df2))
        boots=[eta([rng.choice(a,len(a)) for a in v]) for _ in range(B)]
        finite=[b for b in boots if b is not None]
        out['sample_eta2']=dict(estimate=eta(v),valid=len(finite),
            stratified_percentile_ci95=np.quantile(finite,[.025,.975]) if len(finite)==B else None)
    elif method=='rank':
        out['overall']=dict(method='Kruskal-Wallis',df=k-1,**test(s.kruskal(*v)))
    else:
        raise ValueError('unknown method')
    family=k*(k-1)//2
    out.update(family=family,adjustment='Bonferroni',contrasts=[])
    for i,j in combinations(range(k),2):
        a,b=v[i],v[j]
        line=dict(first=names[i],second=names[j],n=[len(a),len(b)])
        if method=='welch':
            u=var[i]/n[i]
            z=var[j]/n[j]
            df=(u+z)**2/(u*u/(n[i]-1)+z*z/(n[j]-1))
            se=np.sqrt(u+z)
            delta=m[i]-m[j]
            t=delta/se
            nu=len(a)+len(b)-2
            pooled=np.sqrt(((len(a)-1)*var[i]+(len(b)-1)*var[j])/nu)
            line.update(method='Welch t',estimate=delta,df=df,se=se,t=t,p=2*s.t.sf(abs(t),df),
                        ci95=interval(delta,se,df,.05),family_ci95=interval(delta,se,df,.05/family),
                        hedges_g_approx=delta/pooled*(1-3/(4*nu-1)))
        else:
            u,p=s.mannwhitneyu(a,b,alternative='two-sided',method='auto')
            def auc(x,y):
                yy=np.sort(y)
                return (np.searchsorted(yy,x,'left')+np.searchsorted(yy,x,'right')).mean()/(2*len(y))
            boots=[auc(rng.choice(a,len(a)),rng.choice(b,len(b))) for _ in range(B)]
            line.update(method='Mann-Whitney',U=u,p=p,probability_first_higher_half_ties=auc(a,b),
                        pointwise_bootstrap_ci95=np.quantile(boots,[.025,.975]))
        line['p_adj']=min(1,line['p']*family)
        out['contrasts'].append(line)
    return out


def relation(x,y,cluster=None):
    n=len(y)
    if n<4 or not np.ptp(x) or not np.ptp(y):
        return dict(limit='insufficient or constant series')
    X=np.column_stack([np.ones(n),x-x.mean()])
    if np.linalg.matrix_rank(X)<2: return dict(limit='singular design')
    inv=np.linalg.inv(X.T@X)
    beta=inv@X.T@y
    fit=X@beta
    e=y-fit
    h=(X@inv*X).sum(axis=1)
    r=s.pearsonr(x,y)
    d=dict(slope=beta[1],intercept=beta[0]-x.mean()*beta[1],R2=r.statistic**2,
           residuals=describe(e),max_leverage=h.max(),x_range=[x.min(),x.max()])
    if cluster is not None:
        labels,idx=np.unique(cluster,return_inverse=True)
        g=len(labels)
        d.update(clusters=g,method='OLS cluster CR1')
        if g<3: return dict(d,limit='too few clusters')
        scores=np.zeros((g,2))
        np.add.at(scores,idx,X*e[:,None])
        meat=scores.T@scores*g/(g-1)*(n-1)/(n-2)
        df=g-1
        d.update(pearson_r=r.statistic,spearman_rho=s.spearmanr(x,y).statistic)
    else:
        d.update(method='OLS HC3',pearson=dict(r=r.statistic,p=r.pvalue,ci95=list(r.confidence_interval())),
                 spearman=test(s.spearmanr(x,y)))
        if max(h)>=1-1e-12: return dict(d,limit='unit leverage')
        scores=X*(e/(1-h))[:,None]
        meat=scores.T@scores
        df=n-2
    se=np.sqrt((inv@meat@inv)[1,1])
    if not np.isfinite(se) or se<=0 or np.allclose(e,0,rtol=0,atol=np.finfo(float).eps*max(abs(y))*100):
        return dict(d,limit='degenerate fit')
    t=beta[1]/se
    return dict(d,se=se,t=t,df=df,p=2*s.t.sf(abs(t),df),slope_ci95=interval(beta[1],se,df,.05))
