"""Generate two reproducible multiplexed imaging table fixtures with no patient data."""
from __future__ import annotations
from copy import deepcopy
import gzip
from io import BytesIO
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
DESIGN = json.loads((HERE / 'design.json').read_text(encoding='utf8'))
MARKERS = DESIGN['file_contract']['markers']
GATES = {m: 1000 for m in MARKERS}
SEED = DESIGN['generator']['master_seed']
META = 'dataset slideName section patient_id sample cohort timepoint batch'.split()
NICHES = np.array(['Epithelial', 'Tcell', 'Bcell', 'Vascular'])
CLASSES = np.array(['Epithelial', 'CD8 T', 'CD4 T', 'Treg', 'B', 'Macrophage',
                    'Dendritic', 'Endothelial', 'Stromal', 'Other'])
def save_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False)+'\n', encoding='utf-8')

def zipped_csv(frame, path):
    with path.open('wb') as f, gzip.GzipFile(filename='', fileobj=f, mode='wb', mtime=0, compresslevel=5) as g:
        frame.to_csv(g,index=False,lineterminator='\n')

def add_file(z, path, data):
    info = ZipInfo(path, (2026, 12, 30, 0, 0, 0))
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    z.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=5)

def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def allocation(size):
    if size == 'Standard':
        return deepcopy(DESIGN['allocation'])
    if size != 'Mini':
        raise ValueError('Use Mini or Standard')
    items=[]
    for p in range(1,5):
        patient=f'MS{p:03d}'
        for visit in ['T0','T1'] if p != 4 else ['T0']:
            sample=f'{patient}_{visit}'
            for i in range(1,3 if p==1 and visit=='T0' else 2):
                name=f'{sample}_S{i}'
                n=1000 if i==1 else 500
                split='development' if p in [1,3] else 'holdout'
                ref=visit=='T0' and split=='development'
                m=dict(path=name+'/Mosaic-Data-cells.csv',dataset='MosaicSynthetic',slideName=name,
                       section=str(i),patient_id=patient,sample=sample,cohort='A' if p<=2 else 'B',
                       timepoint=visit,batch='Run1' if p in [1,4] else 'Run2',units='um',um_per_unit=1,
                       role='train' if ref and i==1 else 'apply',rules=name+'/gates.json',
                       membership=name+'/Mosaic-Data-ROI-membership.csv',qc=name+'/Mosaic-Data-QC.csv')
                items.append(dict(manifest=m,planning=dict(split=split,baseline_ifm_reference=ref,
                                  planned_cells=n,planned_qc_pass=19*n//20)))
    return items

def rng(seed,p,v=0,r=0,stage=0):
    return np.random.Generator(np.random.PCG64(np.random.SeedSequence([seed,p,v,r,stage])))

def geometry(g, n):
    # Spaced, jittered cell centroids inside a smoothly deformed tumor field.
    # The ranked radius fixes disjoint compartment sizes after QC. Two-sided IM
    # straddles the central boundary at the 60th percentile of the tissue area.
    k=int(np.ceil(np.sqrt(4*n/np.pi)))+4
    a,b=np.mgrid[:k,:k].reshape(2,-1)
    a=(a+g.uniform(.09,.91,len(a))-k/2)
    b=(b+g.uniform(.09,.91,len(b))-k/2)
    chosen=g.permutation(np.argsort(a*a+b*b)[:n])
    a,b=a[chosen],b[chosen]
    t=np.arctan2(b,a);rho=np.hypot(a,b)/np.hypot(a,b).max()
    ph=g.uniform(0,2*np.pi,4)
    rad=rho*(1+.105*np.cos(3*t+ph[0])+.057*np.sin(5*t+ph[1])+.027*np.cos(9*t+ph[2]))
    x,y=rad*np.cos(t),rad*np.sin(t)
    # Two B cell aggregates and a vascular corridor cross compartment boundaries.
    angle=ph[3]
    u,v=x*np.cos(angle)+y*np.sin(angle),y*np.cos(angle)-x*np.sin(angle)
    bx=g.uniform(.43,.56); by=g.uniform(.36,.5)
    lymph=(np.hypot(u-bx,v-by)<.235)|(np.hypot(u+.53,v+.55)<.20)
    vessel=(np.abs(u+.19+.11*np.cos(5*v+ph[1])) < .126) | (np.abs(u-.79+.04*np.sin(6*v))<.085)
    # The disjoint niche variable represents the dominant local cell mixture.
    # The ROI masks themselves may overlap.
    niche=np.where((rho<.695)|(rho>.937),0,1)
    niche[np.hypot(u-.29,v+.24)<.18]=1
    niche[(rho>.937)&(v<.15)]=3
    niche[vessel]=3
    niche[lymph]=2
    scale=1080*(n/8000)**.28
    return np.round((x+1.25)*scale,3), np.round((y+1.25)*scale,3), rho, niche, lymph, vessel

def draw_section(spec, seed, pid, effects, null):
    m=spec['manifest']; plan=spec['planning']
    visit=int(m['timepoint'][1:]); sec=int(m['section'])
    g,h,k,q=[rng(seed,pid,visit,sec,s) for s in range(1,5)]
    n=plan['planned_cells']
    X,Y,rho,niche,lymph,vessel=geometry(g,n)
    # Simulated QC failures include one localized cycle problem.
    fails=n-plan['planned_qc_pass']
    badspot=q.integers(n)
    d=np.hypot(X-X[badspot],Y-Y[badspot])
    cycle=np.argsort(d)[:fails//3]
    pool=np.setdiff1d(np.arange(n),cycle)
    dna,area=np.array_split(q.choice(pool,fails-len(cycle),replace=False),2)
    reasons=np.full(n,'',object)
    for idx,lbl in [(cycle,'Cycle'),(dna,'DNA'),(area,'Area')]: reasons[idx]=lbl
    good=(reasons=='')
    comp=np.zeros(n,dtype='int8')
    for take in (good,~good):
        idx=np.where(take)[0]; idx=idx[np.argsort(rho[idx])]
        comp[idx[:len(idx)*2//5]]=1
        comp[idx[len(idx)*2//5:len(idx)*4//5]]=2
    # Four different, overlapping immunophenotypic mixtures.
    # Columns follow CLASSES. CD8 cells are allocated separately below.
    probs=np.array([
        [76,0, 3, 1, 1, 5, 2, 1, 7,4],
        [ 7,0,44,10, 3,15, 8, 2, 5,6],
        [ 2,0, 8, 2,73, 5, 5, 1, 2,2],
        [ 3,0, 2, 1, 1, 7, 2,38,42,4]],float)
    common,redistribution,immune,stroma,prolif,checkpoint=effects
    probs[:,2:7]*=np.exp(immune)
    probs[:,8]*=np.exp(stroma)
    mix=probs[niche]
    mix[rho>.87,0]*=.12
    cls=np.sum(h.random((n,1))*mix.sum(1,keepdims=True)>np.cumsum(mix,1),axis=1)
    target=DESIGN['simulation']['CD8a_positive_percent_nominal'][m['cohort']][m['timepoint']]
    ct,im,bg=target if not null else (8.,8.,2.)
    # Preserve section total under redistribution up to integer rounding.
    shift=redistribution+h.uniform(-.22,.22)
    total=common+h.uniform(-.09,.09)
    rates=np.array([bg+total/2,ct+total+shift,im+total-shift])/100
    for level in [0,1,2]:
        idx=np.flatnonzero(good & (comp==level))
        target_n=round(len(idx)*rates[level])
        assert 0<target_n<len(idx)
        weights=np.array([.9,5.5,.95,.55])[niche[idx]]
        cls[h.choice(idx,target_n,replace=False,p=weights/weights.sum())]=1
    cls[(~good)&(h.random(n)<.065)]=1
    is_t=np.isin(cls,[1,2,3]); is_myeloid=np.isin(cls,[5,6]); epithelial=cls==0
    def flip(p):
        return k.random(n)<np.asarray(p)
    signals={
      'panCK':epithelial & flip(.98),'ECAD':epithelial & flip(.9),
      'Ki67':flip(np.where(epithelial,.27+prolif,.057)),
      'CD45':np.isin(cls,[1,2,3,4,5,6]) & flip(.985),
      'CD3e':is_t & flip(.975),'CD8a':cls==1,'CD4':np.isin(cls,[2,3]) & flip(.97),
      'FOXP3':(cls==3) & flip(.97),'CD20':(cls==4) & flip(.97),
      'CD68':(cls==5) & flip(.96),'CD163':(cls==5) & flip(.65),
      'CD11c':(cls==6)|((cls==5)&flip(.2)),'PD_1':is_t & flip(.19+checkpoint),
      'PD_L1':flip(np.where(is_myeloid,.49,np.where(epithelial,.18,.03))*(1+checkpoint*3)),
      'CD31':(cls==7) & flip(.985),'SMA':(cls==8)&flip(.85)}
    cols=dict(CellID=np.arange(1,n+1),X_centroid=X,Y_centroid=Y,Compartment=comp,Phenotype=CLASSES[cls])
    # Observed signals share a per-cell gain, a field effect and a run offset.
    gain=k.normal(0,.17,n)+k.normal(0,.04)+(.04 if m['batch']=='Run2' else -.04)
    for marker in MARKERS:
        on=signals[marker]
        z=k.normal(np.where(on,7.98,5.62),np.where(on,.52,.55))+gain
        values=np.clip(np.rint(np.exp(z)),1,65535).astype('int32')
        # Keep the requested positive counts, retaining values close to the gate.
        cols[marker]=np.where(on,np.maximum(values,GATES[marker]),np.minimum(values,GATES[marker]-1))
    cells=pd.DataFrame(cols)
    roi=pd.DataFrame(dict(CellID=cells.CellID,ROI_Center=comp==1,ROI_Margin=comp==2,
                          ROI_Lymphoid=lymph,ROI_Vessel=vessel)).astype('int32')
    qc=pd.DataFrame(dict(CellID=cells.CellID,QC_Area=(reasons!='Area').astype(int),
        QC_DNA=(reasons!='DNA').astype(int),QC_Cycle=(reasons!='Cycle').astype(int),
        QC_ROI=np.ones(n,int),QC_Pass=good.astype(int),QC_Status=np.where(good,'Pass','Fail'),QC_Reason=reasons))
    truth=pd.DataFrame(dict(slideName=m['slideName'],CellID=cells.CellID,Niche=NICHES[niche],
          TrueClass=CLASSES[cls],TrueCompartment=comp,TrueCD8=(cls==1).astype(int),
          TruePass=good.astype(int),TumorSide=(rho<np.sqrt(.6)).astype(int)))
    return cells,roi,qc,truth

def generate(root, size, seed=SEED, null=False):
    root=Path(root)
    for sub in ['truth','models','audit']:
        (root/sub).mkdir(parents=True,exist_ok=True)
    specs=allocation(size)
    manifest=pd.DataFrame([s['manifest'] for s in specs])
    plan=pd.DataFrame([{**s['manifest'],**s['planning']} for s in specs])
    plan.to_csv(root/'allocation.csv',index=False,lineterminator='\n')
    # One biological profile per patient, centered within group for designed
    # comparisons. No patient or section is copied.
    patients=manifest.drop_duplicates('patient_id').reset_index(drop=True)
    ps=patients.patient_id.tolist()
    effects=np.array([rng(seed,p+1).uniform(-1,1,6) for p in range(len(ps))])
    for group in 'AB':
        subset=patients.cohort.eq(group).to_numpy()
        effects[subset]-=effects[subset].mean(axis=0)
    effects*=np.array([.30,.48,.35,.4,.036,.098])
    rules=dict(version=1,gates=[dict(marker=m,threshold=GATES[m],op='>=') for m in MARKERS],
               locks=[],approved=[])
    gates=json.dumps(rules,indent=2)+'\n'
    csv=lambda f:f.to_csv(index=False,lineterminator='\n').encode()
    with ZipFile(root/'native.zip','w') as out, (root/'flat.csv').open('w',encoding='utf8',newline='') as flat, \
            (root/'truth/cells.csv.gz').open('wb') as raw, gzip.GzipFile(filename='',fileobj=raw,mode='wb',mtime=0,compresslevel=5) as truth:
        add_file(out,'manifest.csv',csv(manifest))
        for j,s in enumerate(specs):
            m=s['manifest']; i=ps.index(m['patient_id'])
            cells,roi,qc,hidden=draw_section(s,seed,i+1,effects[i],null)
            add_file(out,m['path'],csv(cells))
            add_file(out,m['rules'],gates)
            add_file(out,m['membership'],csv(roi))
            add_file(out,m['qc'],csv(qc))
            calls=pd.DataFrame({k+'p':(cells[k]>=v).astype('int8') for k,v in GATES.items()})
            full=pd.concat([cells,calls,roi.drop(columns='CellID'),qc.drop(columns='CellID')],axis=1)
            for name in reversed(META): full.insert(0,name,m[name])
            full.to_csv(flat,index=False,header=j==0,lineterminator='\n')
            hidden.to_csv(truth,index=False,header=j==0,lineterminator='\n')
    files=['native.zip','flat.csv','allocation.csv','truth/cells.csv.gz']
    save_json(root/'generation.json',dict(study='Mosaic Synthetic Cohort 01',size=size,
        simulated=True,seed=seed,scenario='null' if null else 'spatial redistribution',rng='PCG64',
        markers=GATES,operator='>=',coordinate_units='um',sections=len(specs),
        cells=int(plan.planned_cells.sum()),qc_pass=int(plan.planned_qc_pass.sum()),
        numpy=np.__version__,pandas=pd.__version__,sha256={f:digest(root/f) for f in files}))
    print('Generated',size,len(specs),'sections',int(plan.planned_cells.sum()),'cells',flush=True)
