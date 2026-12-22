"""Run from any directory. Data and spec live next to this script."""
import json, textwrap
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

def draw(root):
    root=Path(root)
    s=json.loads((root/'figure_spec.json').read_text('utf8'))
    d=pd.read_csv(root/'figure_data.csv',dtype={'x':str},keep_default_na=False)
    assert len(d)==s['n'] and len(d)>0
    fig,ax=plt.subplots(figsize=(8,5),layout='constrained')
    rng=np.random.default_rng(2741)
    colors=['#096C77','#BC4E22','#5057A6','#667829']
    ax.spines[['top','right']].set_visible(False)
    ax.set_axisbelow(True)
    ax.grid(axis='y',color='#e1e7ea',lw=.6)
    if s['kind']=='groups':
        pos=[];labels=[];boxes=False
        for i,(g,v) in enumerate(d.groupby('x',sort=False)):
            a=v.y.to_numpy(float)
            c=colors[i%len(colors)]
            pos.append(i);labels.append(f'{g}\n(n={len(a)})')
            if len(a)>=3:
                boxes=True
                ax.boxplot(a,positions=[i],widths=.42,showfliers=False,patch_artist=True,
                           boxprops=dict(facecolor=c+'20',edgecolor=c),medianprops=dict(color=c,lw=2))
            ax.scatter(i+rng.uniform(-.16,.16,len(a)),a,c=c,alpha=.6,s=18,marker=['o','^','s','D'][i%4])
        ax.set_xticks(pos,labels,rotation=25 if len(labels)>5 else 0)
        ax.set_xlim(-.55,len(labels)-.45)
        ax.text(1,1.005,'Points = observations   |   Box = IQR   |   Line = median   |   Whiskers within 1.5 IQR' if boxes else 'Points = observations',
                 transform=ax.transAxes,ha='right',va='bottom',fontsize=8,color='#445661')
    else:
        x=d.x.astype(float)
        ax.scatter(x,d.y,c=colors[0],s=17,alpha=.36,label='Observations')
        if 'fit' in d:
            idx=np.argsort(x)
            ax.plot(x.iloc[idx],d.fit.iloc[idx],color=colors[1],label='Linear fit',lw=1.7)
        if 'bin_mean' in d:
            v=d.assign(x=x).drop_duplicates('x').sort_values('x')
            ax.scatter(v.x,v.bin_mean,c='#222840',marker='D',s=32,label='Mean at each x',zorder=4)
        ax.legend(frameon=False)
    ax.set(xlabel=s['xlabel'],ylabel=s['ylabel'])
    ax.set_title(textwrap.fill(s['title'],width=60)+'\n'+s['annotation'],loc='left',pad=13,fontsize=12,color='#1F364A')
    for ext in ['png','pdf']:
        fig.savefig(root/('figure.'+ext),dpi=300,bbox_inches='tight',pad_inches=.12)
    plt.close(fig)
if __name__=='__main__':draw(Path(__file__).resolve().parent)
