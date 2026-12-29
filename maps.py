"""Coordinate plots for Mosaic-analyze. No image or mask reader."""
import argparse
import re
from pathlib import Path
import json
import numpy as np
import pandas as pd
from scipy.ndimage import gaussian_filter
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt

mpl.rcParams.update({'font.family':'sans-serif','font.sans-serif':['Liberation Sans','Arial','DejaVu Sans'],
                     'pdf.fonttype':42,'font.size':7.4,'text.color':'#192F43','axes.labelcolor':'#192F43'})
PALETTE=['#097E73','#5643A0','#DE812F','#2D689F','#B33F72','#60A84D','#982D35','#258FA6',
         '#BCAD36','#9D6239','#B883CB','#006045','#DB5331','#4E60CA','#D74B9A','#444B5D',
         '#79A4DB','#B75C4A','#00768A','#836A24']
BASE='#CFD9E0'
REGIONS={0:'#A5B1BF',1:'#285EA4',2:'#E29135'}
def limits(xy):
    lo,hi=xy.min(0),xy.max(0)
    pad=max(1,np.ptp(xy,axis=0).max()*.03)
    return lo-pad,hi+pad

def tumorview(ax,xy,values,mode,*,roi=None,point_size=1.35,color='#087D72',palette=None,
              preview=0,seed=42,labels=True,cmap='viridis',rasterized=True):
    """Draw one set of cell coordinates. Return the artist, legend entries and label.
    A positive preview cap affects point display only. Density and counts use every row.
    """
    v=np.asarray(values)
    xy=np.asarray(xy,dtype=float)
    if mode not in range(1,15) or not len(xy) or len(v)!=len(xy) or not np.isfinite(xy).all():
        raise ValueError('Expected mode 1–14 and a nonempty finite XY table aligned to the values.')
    lo,hi=limits(xy)
    ax.set(xlim=(lo[0],hi[0]),ylim=(hi[1],lo[1]),aspect='equal')
    ax.set_axis_off()
    pick=np.ones(len(v),bool)
    if 0<preview<len(v):
        pick[:]=False
        pick[np.random.default_rng(seed).choice(len(v),preview,replace=False)]=True
    def dots(which,colors,size=1,alpha=.93,**kw):
        use=pick & which
        if not use.any(): return None
        coords=xy[use]
        c=colors if isinstance(colors,str) else np.asarray(colors)[use]
        return ax.scatter(*coords.T,c=c,s=point_size*size,linewidths=0,alpha=alpha,rasterized=rasterized,**kw)
    valid=~pd.isna(v)
    art=None; entries=[]; tag=''
    if mode in (1,7):
        num=v.astype(float)
        valid=np.isfinite(num)
        if not valid.any(): raise ValueError('No finite intensity measurements')
        if mode==1:
            if num[valid].min()>np.e: num=np.log(num);tag='ln'
            else: num=np.arcsinh(num);tag='asinh'
            low,high=num[valid].min(),num[valid].max()
        else:
            low,high=np.percentile(num[valid],[1,99]);tag='Raw, P1–P99'
        art=dots(valid,num,cmap=cmap,vmin=low,vmax=high)
    elif mode in (4,5,6,9,12):
        if mode==6:
            v=v.astype(float)
        cats=sorted(pd.unique(v[valid]))
        if mode==6:
            palette={1:'#E4B700',2:'#089664',3:BASE,4:'#CC352F'}
            if any(c not in palette for c in cats):raise ValueError('Mode 6 requires codes 1 through 4')
        def hue(c):
            if palette is not None and c in palette:return palette[c]
            if isinstance(c,(int,float,np.number)) and c>=0 and c==int(c):
                return BASE if c==0 else PALETTE[(int(c)-1)%len(PALETTE)]
            return PALETTE[cats.index(c)%len(PALETTE)]
        # Draw unassigned cells first, then all assigned cells in a single collection.
        zero=valid & pd.Series(v).eq(0).fillna(False).to_numpy(dtype=bool)
        dots(zero,hue(0),.63)
        mapping={c:hue(c) for c in cats}
        colors=pd.Series(v).map(mapping).fillna(BASE).to_numpy()
        dots(valid & ~zero,colors)
        if labels and mode in (4,5,6,9,12):
            counts=pd.Series(v).value_counts()
            centers=None
            if mode==9:
                centers=pd.DataFrame({'x':xy[:,0],'y':xy[:,1],'key':v}).groupby('key')[['x','y']].mean()
            for category in cats:
                lab=str(category)
                if isinstance(category,(float,np.floating)) and category.is_integer(): lab=str(int(category))
                if mode==5:lab+=' ({:.1%})'.format(counts.loc[category]/valid.sum())
                entries.append((lab,hue(category)))
                if mode==9 and category!=0:
                    ax.text(*centers.loc[category],lab,ha='center',va='center',fontsize=6,
                            bbox=dict(facecolor='white',alpha=.85,edgecolor='none',pad=.35))
    else:
        num=v.astype(float)
        if not np.isin(num[np.isfinite(num)],[0,1]).all():raise ValueError('Use a binary gate for this plot mode')
        valid=np.isfinite(num)
        positive=num==1
        dots(num==0,BASE,.64,.76)
        if mode in (13,14):
            if roi is None: raise ValueError('Supply an ROI membership column')
            dots(np.asarray(roi,dtype=float)>0,'#9EA9B6' if mode==13 else '#DFBC35',.86)
        if mode in (2,8,13): dots(positive,color,1.24)
        if positive.any() and mode in (3,8,10,11,14):
            # Gaussian-smoothed occupied bins approximate the external MATLAB dscatter function.
            bins=144
            z,xe,ye=np.histogram2d(*xy[positive].T,bins=bins,range=list(zip(lo,hi)))
            z=gaussian_filter(z,2.3)
            xx,yy=(xe[1:]+xe[:-1])/2,(ye[1:]+ye[:-1])/2
            if mode in (3,11):
                ids=np.clip(((xy-lo)/(hi-lo)*bins).astype(int),0,bins-1)
                art=dots(positive,z[ids[:,0],ids[:,1]],1.5,cmap=cmap,vmin=0,vmax=z.max())
            if mode in (8,10,11,14):
                ax.contour(xx,yy,z.T,levels=z.max()*np.array([.18,.4,.65,.85]),
                           colors=['#0C6267','#164060','#C46827','#943F22'],linewidths=.46)
        tag=f'{positive.sum():,} positive ({positive.sum()/max(valid.sum(),1):.1%})'
    return art,entries,tag

def save(fig,base):
    fig.savefig(base.with_suffix('.pdf'),dpi=600,facecolor='white')
    fig.savefig(base.with_suffix('.png'),dpi=600,facecolor='white')
    fig.savefig(base.with_suffix('.jpg'),dpi=300,facecolor='white',pil_kwargs={'quality':96})
    plt.close(fig)

def overview(d,xy,config,base):
    fig=plt.figure(figsize=(180/25.4,89/25.4))
    gate=config['cluster_gate']
    n=len(d);cats=d.ClusterID
    topic_count=d.final_topics.nunique()
    for i,(name,field,mode) in enumerate([('Positive cells',gate,8),('kNN areas','Region',5),
                                         ('Cell clusters','ClusterID',12),('Spatial LDA','final_topics',12)]):
        left=.013+.249*i
        fig.text(left,.936,'ABCD'[i],fontsize=10.8,weight='bold')
        fig.text(left+.026,.936,name,fontsize=8.15,weight='bold')
        ax=fig.add_axes([left,.309,.227,.55])
        tumorview(ax,xy,(d[field].astype(float)>0).astype(int) if i==0 else d[field],mode,point_size=1.02,labels=False,palette=REGIONS if i==1 else None)
        if i in [2,3]:
            keys=sorted(int(x) for x in d[field].dropna().unique() if x>0)
            for j,val in enumerate(keys[:18]):
                xx=left+.011+.0252*(j%9)
                yy=.278-.053*(j//9)
                fig.add_artist(mpl.lines.Line2D([xx],[yy],marker='o',ms=7.1 if val<10 else 8.3,
                               color=PALETTE[(val-1)%len(PALETTE)],markeredgewidth=0,transform=fig.transFigure))
                fig.text(xx,yy,str(val),ha='center',va='center',color='white',fontsize=5.0,weight='bold')
            if len(keys)>18: fig.text(left+.21,.199,'…',fontsize=6)
        if i==0:
            caption=f'{gate} > 0';desc=f'{(d[gate].astype(float)>0).sum():,} of {n:,} cells'
        elif i==1:
            caption=f'{config["area_gate"]}  ·  k = {config["k"]}';desc=f'Border < {config["border_um"]} µm'
        elif i==2:
            caption=f'{cats.max()} clusters  ·  {(cats>0).sum():,} cells';desc=f'Link ≤ {config["link_um"]} µm, size > {config["size_cutoff"]}'
        else:
            caption=f'{topic_count} topics assigned';desc=f'{config["window_um"]} µm  ·  4 grids'
        fig.text(left+.114,.173+(.057 if i<2 else 0),caption,ha='center',fontsize=7.35,weight='bold')
        fig.text(left+.114,.121+(.057 if i<2 else 0),desc,ha='center',fontsize=7.1)
        if i==0:
            sx=np.ptp(xy,axis=0)[0]
            unit=10**np.floor(np.log10(max(sx*.20,1e-6)))
            scale=max([i*unit for i in [1,2,5] if i*unit<=max(sx*.20,1e-6)])
            ax.apply_aspect()
            dx=scale/np.ptp(ax.get_xlim())*ax.get_position().width
            fig.add_artist(mpl.lines.Line2D([.018,.018+dx],[.049,.049],color='#172D43',lw=1.65,transform=fig.transFigure))
            fig.text(.025+dx,.04,f'{scale:g} µm',fontsize=7)
    for x,c,label in [(.206,REGIONS[1],'Area'),(.305,REGIONS[2],'Border'),(.422,REGIONS[0],'Other')]:
        fig.add_artist(mpl.lines.Line2D([x],[.048],marker='o',ms=4.7,mec='none',color=c,transform=fig.transFigure))
        fig.text(x+.011,.038,label,fontsize=7)
    fig.text(.533,.038,'C and D use separate color keys for cluster and topic IDs.',fontsize=6.65)
    save(fig,base)

def heatmap(frame,base):
    nrows,ncols=frame.shape
    fig,ax=plt.subplots(figsize=(max(6.25,.32*ncols+1.6),max(3.15,.26*nrows+1.1)),layout='constrained')
    art=ax.imshow(frame.to_numpy(),cmap='viridis',vmin=0,aspect='auto',interpolation='nearest')
    ax.set_xticks(range(ncols),np.arange(1,ncols+1))
    ax.set_yticks(range(nrows),frame.index)
    ax.set_xlabel('Topic ID')
    ax.tick_params(length=0,pad=5)
    for spine in ax.spines.values():spine.set_visible(False)
    fig.colorbar(art,ax=ax,shrink=.92,pad=.03,label='Probability of feature given topic')
    save(fig,base)

def main():
    arg=argparse.ArgumentParser(description='Create spatial figures for every section in a completed batch.')
    arg.add_argument('manifest',type=Path);arg.add_argument('settings',type=Path);arg.add_argument('results',type=Path)
    arg.add_argument('--view',nargs=2,metavar=('COLUMN','MODE'));arg.add_argument('--roi')
    arg.add_argument('--preview',type=int,default=0,help='Cap points in optional single view only. Full data by default.')
    args=arg.parse_args()
    config=json.loads(args.settings.read_text(encoding='utf8'))
    manifest=pd.read_csv(args.manifest,dtype=str,keep_default_na=False)
    from batch import MANIFEST
    manifest=manifest[MANIFEST]
    summary=pd.read_csv(args.results/'summary.csv',dtype=str,keep_default_na=False)
    if not manifest.equals(summary[manifest.columns]):
        arg.error('The selected manifest and result sections differ.')
    with np.load(args.results/'fitted.npz',allow_pickle=False) as model:
        if config!=json.loads(model['settings'].item()):
            arg.error('Settings do not match this batch.')
    (args.results/'figures').mkdir(exist_ok=True)
    if not args.view:
        heatmap(pd.read_csv(args.results/'topic_weights.csv',index_col=0),args.results/'figures'/'topic-weights')
    for num,item in enumerate(manifest.itertuples(index=False),1):
        d=pd.read_csv(args.results/f'{num:03}.csv',low_memory=False)
        xy=d[[item.x,item.y]].to_numpy(float)*float(item.um_per_unit)
        base=args.results/'figures'/f'{num:03}'
        if not args.view: overview(d,xy,config,base);continue
        col,mode=args.view;mode=int(mode)
        fig=plt.figure(figsize=(5.5,4.45));ax=fig.add_axes([.028,.07,.69,.78])
        art,legend,tag=tumorview(ax,xy,d[col].values,mode,roi=d[args.roi] if args.roi else None,
                                  preview=args.preview,seed=config['seed'],point_size=2.5)
        fig.text(.03,.945,f'{item.dataset}  /  {item.slideName}  /  {item.section}',weight='bold',fontsize=10)
        fig.text(.03,.89,f'{col}   {tag}   '+(f'Preview {args.preview:,}' if 0<args.preview<len(d) else 'All cells'))
        if art is not None: fig.colorbar(art,cax=fig.add_axes([.76,.17,.024,.58]))
        if legend:
            for j,(label,hue) in enumerate(legend[:24]):
                fig.text(.746,.84-j*.032,'●',color=hue);fig.text(.77,.84-j*.032,label,fontsize=6.5)
            if len(legend)>24:fig.text(.74,.04,f'+ {len(legend)-24} more IDs')
        fig.text(.03,.026,'Cell positions in µm   /   Y increases downward   /   Equal X and Y scale')
        name=re.sub(r'[^a-zA-Z0-9_-]+','_',col)[:70] or 'value'
        save(fig,base.with_name(f'{num:03}-{name}-view-{mode:02}'))
if __name__=='__main__': main()
