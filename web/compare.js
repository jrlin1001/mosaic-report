/* Descriptive comparisons on the original cell values. Each section owns its pin.
   The metadata summaries intentionally use every row in each section. */
(() => {
  'use strict';
  const saved = new Map();
  const styles = `
  .ma-cmp {color:#142f45;display:grid;grid-template-columns:minmax(0,1fr);gap:14px;background:white;border-radius:10px;border:1px solid #dce5ec;padding:14px;min-width:0;font-size:13px}
  .ma-cmp * {box-sizing:border-box}
  .ma-cmp .mc-tools {display:flex;flex-wrap:wrap;gap:9px;align-items:end}
  .ma-cmp .mc-tools label {display:grid;gap:5px;font-weight:600;font-size:12px}
  .ma-cmp .mc-tools select {min-width:108px;max-width:212px}
  .ma-cmp .mc-tools button {white-space:nowrap}
  .ma-cmp .mc-note {font-size:12px;color:#506577;line-height:1.6}
  .ma-cmp .mc-cols {display:grid;grid-template-columns:minmax(290px,1.45fr) minmax(215px,1fr);gap:12px}
  .ma-cmp .mc-panel {min-width:0;border:1px solid #d9e4e9;border-radius:8px;padding:13px}
  .ma-cmp .mc-title {font-weight:700;font-size:14px;line-height:1.5;margin-bottom:6px}
  .ma-cmp .mc-grid {overflow:auto;max-height:310px;margin:9px 0}
  .ma-cmp table {border-spacing:0;border-collapse:separate;font-size:12px;width:100%;font-variant-numeric:tabular-nums}
  .ma-cmp :is(th,td) {text-align:right;white-space:nowrap;border:0;padding:7px 9px;border-bottom:1px solid #e4ebef}
  .ma-cmp th {background:#f1f6f8;position:sticky;top:0;z-index:2}
  .ma-cmp tr>*:first-child {position:sticky;left:0;text-align:left;background:white;z-index:1}
  .ma-cmp tr>th:first-child {z-index:3;background:#f1f6f8}
  .ma-cmp .mc-cell {appearance:none;border:0;padding:7px 10px;background:transparent;color:inherit;cursor:pointer;min-width:100%;width:auto;font-size:12px;text-align:right;box-shadow:none}
  .ma-cmp td:has(.mc-cell) {padding:0}
  .ma-cmp .mc-cell:hover,.ma-cmp .mc-cell[aria-pressed=true] {box-shadow:inset 0 0 0 2px #007c73}
  .ma-cmp td:first-child .mc-cell {text-align:left;color:#007c73;font-weight:600}
  .ma-cmp .mc-legend {display:flex;gap:10px;align-items:center;flex-wrap:wrap}
  .ma-cmp .mc-legend label,.ma-cmp .mc-tags label {flex-direction:row;align-items:center}
  .ma-cmp .mc-legend button {font-weight:700;padding:5px 9px;max-width:100%;overflow:hidden;text-overflow:ellipsis}
  .ma-cmp .mc-tools input[type=checkbox] {width:auto;margin:0}
  .ma-cmp .mc-tags {max-height:146px;overflow:auto;display:flex;flex-wrap:wrap;gap:8px;padding:10px 0}
  .ma-cmp .mc-tags label {display:flex;align-items:center;gap:5px;font-size:12px}
  .ma-cmp .mc-tags input {margin:0;width:auto}
  .ma-cmp summary {cursor:pointer;font-weight:600;color:#007c73}
  .ma-cmp .mc-note strong {color:#142f45}
  .ma-cmp svg {width:100%;display:block;margin:8px 0}
  @media(max-width:900px) {.ma-cmp .mc-cols {grid-template-columns:minmax(0,1fr)}}
  `;
  const teal = '#007c73', blue = '#495fbc';
  const esc = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
  const num = x => x == null || x === '' ? NaN : +x;
  const fmt = x => Number.isFinite(x) ? Number(x.toPrecision(4)).toLocaleString('en-US',{maximumSignificantDigits:4}) : '—';
  const count = n => n.toLocaleString('en-US');
  const cmp = (a,b) => a-b;
  const mean = a => a.length ? a.reduce((s,v)=>s+v,0)/a.length : NaN;
  const median = a => a.length ? (a[(a.length-1)>>1]+a[a.length>>1])/2 : NaN;
  const select = (key,title,items,current) =>
    `<label>${esc(title)}<select data-field="${key}">${items.map(item=>{
      const [v,t]=Array.isArray(item)?item:[item,item];
      return `<option value="${esc(v)}" ${v===current?'selected':''}>${esc(t)}</option>`;
    }).join('')}</select></label>`;
  const btn = (action,title,cls='')=>`<button type="button" class="${cls}" data-act="${action}">${esc(title)}</button>`;
  const grid = (head,body)=>`<div class="mc-grid"><table><thead><tr>${head.map(x=>'<th>'+esc(x)+'</th>').join('')}</tr></thead><tbody>${body}</tbody></table></div>`;
  function exportCsv(file,rows){
    function cell(v){
      if (v==null || (typeof v==='number'&&!Number.isFinite(v))) return '';
      let val=String(v);
      if (typeof v==='string' && /^\s*[=+@-]/.test(v)) val="'"+val;
      return '"'+val.replaceAll('"','""')+'"';
    }
    const text=rows.map(r=>r.map(cell).join(',')).join('\r\n');
    const url=URL.createObjectURL(new Blob(['\ufeff',text],{type:'text/csv;charset=utf-8'}));
    const a=document.createElement('a'); a.href=url; a.download=file; a.click();
    setTimeout(()=>URL.revokeObjectURL(url),3000);
  }
  // Traverse tied values together so the KS distance is invariant to input order.
  function ks(x,y){
    if (!x.length || !y.length) return NaN;
    let i=0,j=0,d=0;
    while (i<x.length || j<y.length){
      const value=Math.min(x[i]??Infinity,y[j]??Infinity);
      while (i<x.length&&x[i]<=value) ++i;
      while (j<y.length&&y[j]<=value) ++j;
      d=Math.max(d,Math.abs(i/x.length-j/y.length));
    }
    return d;
  }
  function histogram(a,b,marker){
    if (!a.length || !b.length) return '<div class="mc-note">Choose two groups with measured values to compare their distributions.</div>';
    const lo=Math.min(a[0],b[0]),hi=Math.max(a.at(-1),b.at(-1));
    const binary=lo>=0&&hi<=1&&[a,b].every(xs=>xs.every(x=>x===0||x===1));
    const n=binary?2:40, low=binary?-.5:lo===hi?lo-.5:lo, high=binary?1.5:lo===hi?hi+.5:hi;
    const dx=(high-low)/n, width=422/n;
    const bins=[a,b].map(xs=>{
      const values=Array(n).fill(0);
      for (const v of xs) values[Math.min(n-1,Math.floor((v-low)/dx))]++;
      return values.map(v=>v*100/xs.length);
    });
    const peak=Math.max(...bins.flat()), max=Math.ceil(peak/5)*5;
    const y=v=>174-v/max*154;
    let svg='<svg viewBox="0 0 500 219" role="img" aria-label="Histogram of '+esc(marker)+' by group" font-size="11" fill="#496077">';
    for (let i=0;i<=4;i++){
      const v=i*max/4,yy=y(v);
      svg+=`<line x1="46" x2="468" y1="${yy}" y2="${yy}" stroke="#e2ebf0"/><text x="40" y="${yy+4}" text-anchor="end">${fmt(v)}%</text>`;
    }
    for (const g of [0,1]){
      const col=[teal,blue][g];
      let path='M46,174';
      bins[g].forEach((p,i)=>{path+=`V${y(p)}H${46+width*(i+1)}`;});
      svg+=`<path d="${path}V174" fill="${col}" fill-opacity=".15" stroke="${col}" stroke-width="1.7"/>`;
    }
    for(let i=0;i<n;i++){
      const range=binary?i:fmt(low+dx*i)+' – '+fmt(low+dx*(i+1));
      svg+=`<rect x="${46+width*i}" y="17" width="${width}" height="158" fill="transparent"><title>${range} · A ${fmt(bins[0][i])}% · B ${fmt(bins[1][i])}%</title></rect>`;
    }
    for(const x of binary?[0,1]:[0,1,2,3,4].map(i=>low+(high-low)*i/4)){
      svg+=`<text x="${46+(x-low)/(high-low)*422}" y="191" text-anchor="middle">${fmt(x)}</text>`;
    }
    return svg+'<text x="257" y="211" text-anchor="middle">'+esc(marker)+'</text></svg>';
  }
  function summary(rows, key) {
    const groups=new Map();
    for (const s of rows) {
      const label=key==='slideName'?[s.dataset,s.slideName].join(' / '):s[key];
      if(!label) continue;
      if(!groups.has(label)) groups.set(label,{sections:0,n:0,total:0,sum:0,patients:new Map(),incomplete:false});
      const group=groups.get(label);
      group.sections++;group.total+=s.total;group.n+=s.n;group.sum+=s.sum;
      if(!s.n)continue;
      if(!s.patient){group.incomplete=true;continue;}
      const p=group.patients.get(s.patient)||{sum:0,n:0};
      p.sum+=s.sum;p.n+=s.n;group.patients.set(s.patient,p);
    }
    return Array.from(groups,([label,g])=>[label,g.sections,g.total,g.n,
      g.n?g.sum/g.n:NaN,g.patients.size,g.incomplete?NaN:mean(Array.from(g.patients.values(),p=>p.sum/p.n))]);
  }
  function patientTests(markers,shown){
    // Numeric category IDs are labels. Their means are not interpretable as intensities.
    markers=markers.filter(m=>!(/^(?:cluster(?:id)?|quadrant|region|(?:final_)?topics|frame_.+|topics_.+|[tu]map_?\d+|tsne_?\d+)$/i.test(m)));
    const labels=k=>[...new Set(window.M.sections.map(s=>String(s[k]||'').trim()).filter(Boolean))].sort();
    const mode=labels('cohort').length<2&&labels('timepoint').length>=2?'timepoint':'cohort';
    modal('Patient tests',
      '<div class="three">'+sel('ptBy','Design',[['cohort','Independent cohorts'],['timepoint','Paired timepoints']],mode)+
        sel('ptA','Group A',[])+sel('ptB','Group B',[])+'</div>'+
      '<div class="tip" id="ptHint"></div>'+
      '<div class="small">Choose measurements or binary calls only. All sections in the two groups contribute, regardless of plot filters. Pool measured cells within each patient and group, then compare the patient means or binary fractions. Patient IDs must be consistent across datasets. Demo copies are ineligible.</div>'+
      '<div class="split"><h3>Measurements</h3><button class="mini" id="ptClear">Clear selection</button></div>'+
      '<div class="checklist" id="ptMarkers">'+markers.map((m,i)=>check('patientMarker'+i,m,shown.includes(m))).join('')+'</div>'+
      '<div class="row right"><button id="ptRun" class="primary">Run patient tests</button></div>'+
      '<div id="ptResults" class="ma-cmp" hidden></div>',true);
    const result=$('ptResults');
    const reset=()=>{result.hidden=true;$('problem').hidden=true;};
    const refresh=()=>{
      reset();
      const by=val('ptBy'),values=labels(by);
      $('ptA').innerHTML=opt(values,values[0]);
      $('ptB').innerHTML=opt(values,values[1]);
      $('ptRun').disabled=values.length<2;
      $('ptHint').textContent=values.length<2?
        'Set at least two '+(by==='cohort'?'cohort':'timepoint')+' labels and patient IDs in Data.':
        by==='cohort'?'Two-sided Mann–Whitney U. Use at least two independent patients per cohort with no shared IDs.':
        'Two-sided Wilcoxon signed-rank. At least two patients must have measurements at both timepoints.';
    };
    change('ptBy',refresh);change('ptA',reset);change('ptB',reset);change('ptMarkers',reset);
    call('ptClear',()=>{$('ptMarkers').querySelectorAll('input').forEach(t=>t.checked=false);reset();});
    refresh();
    call('ptRun',async()=>{
      reset();
      const request={action:'patients',by:val('ptBy'),a:val('ptA'),b:val('ptB'),
                     markers:markers.filter((m,i)=>checked('patientMarker'+i))};
      if(!request.markers.length)throw Error('Select at least one measurement.');
      if(request.a===request.b)throw Error('Select two different labels.');
      const output=await busy('Comparing patients…',()=>api(request));
      if(!output||!result.isConnected)return;
      M.patientResults=output.results.map(r=>({...r,group_a:output.a,group_b:output.b,test:output.test,
        ci_method:output.ci_method,ci_level:output.ci_level,bootstrap_count:output.bootstrap_count,bootstrap_seed:output.bootstrap_seed}));
      const headers=['Marker','Measure','N A','N B','Omitted A','Omitted B','Mean A','Mean B','A − B','CI low','CI high','p','BH q'];
      const values=output.results.map(r=>[r.marker,r.measure,r.n_a,r.n_b,r.omitted_a,r.omitted_b,r.mean_a,r.mean_b,r.effect,r.low,r.high,r.p,r.q]);
      result.innerHTML='<div class="mc-title">'+esc(output.test)+' · A '+esc(output.a)+' vs B '+esc(output.b)+'</div>'+
        grid(headers,values.map(row=>'<tr>'+row.map((v,j)=>'<td>'+esc(j<2?v:fmt(v))+'</td>').join('')+'</tr>').join(''))+
        '<div class="mc-note">A − B is the difference between group means. The pointwise 95% percentile intervals resample patients 10,000 times, retaining matched pairs. Binary effects are differences in fractions. N counts patients used per marker. Omissions reflect missing measurements or unmatched pairs. Benjamini–Hochberg correction covers this run only.</div>'+
        '<div class="row"><button id="ptCSV">Full results CSV</button><button id="ptVolcano">+ Volcano plot</button><button id="ptForest">+ Forest plot</button>'+
        reportButton('ptReport','Add the patient comparison with confidence intervals and adjusted significance')+'</div>';
      const patientPlot=kind=>{
        const spec={kind,source_kind:'patient',summary_rows:M.patientResults,effect:'effect',label:'marker',
          title:output.a+' vs '+output.b,xlabel:'Difference (A − B)'};
        if(kind==='volcano')Object.assign(spec,{p:'q',alpha:0.05,threshold:0,top_n:8});
        else Object.assign(spec,{low:'low',high:'high',null:0});
        return spec;
      };
      for(const kind of ['volcano','forest'])call(kind==='volcano'?'ptVolcano':'ptForest',()=>{
        add(patientPlot(kind),null);closeModal()
      });
      bindReport('ptReport','Patient comparison',()=>{
        const kinds=M.patientResults.every(r=>Number.isFinite(r.q)&&r.q>0)?['forest','volcano']:['forest'];
        return {type:'figure',panels:kinds.map(k=>figurePanel(patientPlot(k),null)),style:{cols:kinds.length}};
      });
      result.hidden=false;
      call('ptCSV',()=>exportCsv('patient-tests.csv',[
        ['Design','Group A','Group B','Two-sided test',...headers],
        ...values.map(row=>[output.by,output.a,output.b,output.test,...row])]));
      result.scrollIntoView({block:'nearest'});
    });
  }
  window.renderCompare=function renderCompare(host){
    const M=window.M;
    if(!M.meta||!M.cols){host.textContent='Import a cell table to compare populations.';return;}
    if(!document.getElementById('ma-compare-css')){
      const style=document.createElement('style');style.id='ma-compare-css';style.textContent=styles;document.head.append(style);
    }
    const root=document.createElement('div');root.className='ma-cmp';host.replaceChildren(root);
    const cols=M.cols,meta=M.meta,all=Object.keys(cols),scope=Array.from(M.rows);
    const markers=M.numeric.filter(m=>m!=='CellID'&&m!==meta.x&&m!==meta.y);
    if(!markers.length){root.textContent='Add a numeric marker to compare groups.';return;}
    const rois=all.filter(k=>k.startsWith('ROI_'));
    const pops=Array.from(new Set([...(meta.populations||[]),...markers.filter(k=>!k.startsWith('ROI_')&&!k.startsWith('QC_') &&
      cols[k].every(v=>v==null||v===''||num(v)===0||num(v)===1))])).filter(k=>all.includes(k));
    const columns=all.filter(k=>{
      if(k==='CellID'||k===meta.x||k===meta.y)return false;
      const seen=new Set();
      for(const v of cols[k]){if(v!=null&&v!=='')seen.add(v);if(seen.size>256)return false;}
      return seen.size;
    });
    const preferred=markers.filter(m=>!pops.includes(m)&&!rois.includes(m)&&!(/^(?:UMAP|tSNE|QC_|frame_|topics_|ClusterID)/i.test(m)));
    const st=saved.get(meta.id)||{mode:columns.length?'column':'selection', column:columns.includes('Cluster')?'Cluster':columns[0],
      a:'',b:'rest',remove:false,group:'slideName',metric:'mean',marker:markers.includes('CD45')?'CD45':markers[0],
      markers:(preferred.length?preferred:markers).slice(0,12)};
    saved.set(meta.id,st);
    if(!columns.includes(st.column))st.column=columns[0];
    if(!markers.includes(st.marker))st.marker=markers[0];
    st.markers=st.markers.filter(k=>markers.includes(k));
    if(!st.markers.length)st.markers=[st.marker];
    const choices=[...(columns.length?[['column','Column']]:[]),...(rois.length?[['roi','Regions']]:[]),
      ...(pops.length?[['pop','Populations']]:[]),['selection','Selection vs rest']];
    if(!choices.some(([k])=>k===st.mode))st.mode=choices[0][0];
    const data=(rows,m)=>rows.map(i=>num(cols[m][i])).filter(Number.isFinite).sort(cmp);
    const grouped=()=>{
      if(st.mode==='selection')return [{name:'Selection',rows:scope.filter(i=>M.selected.has(i))}];
      if(st.mode!=='column')return (st.mode==='roi'?rois:pops).map(m=>({name:m,rows:scope.filter(i=>num(cols[m][i])===1)}));
      const d=new Map();
      for(const i of scope){const v=cols[st.column][i];if(v==null||v==='')continue;
        const k=String(v);if(!d.has(k))d.set(k,[]);d.get(k).push(i);}
      return Array.from(d,([name,rows])=>({name,rows})).sort((a,b)=>a.name.localeCompare(b.name,undefined,{numeric:true}));
    };
    let groups,cache,epoch=0;
    const update=()=>{
      groups=grouped();
      if(!groups.some(g=>g.name===st.a))st.a=groups[0]?.name||'';
      if(st.b!=='rest'&&!groups.some(g=>'g'+g.name===st.b))st.b='rest';
      cache=null; draw();
    };
    function draw(){
      epoch++;
      const a=groups.find(g=>g.name===st.a)||{name:'No group',rows:[]};
      const member=new Set(a.rows);
      const alt=st.pin?{name:st.pin.name+' (pinned)',rows:scope.filter(i=>st.pin.ids.has(cols.CellID[i]))}:
        groups.find(g=>'g'+g.name===st.b)||{name:'Rest of scope',rows:scope.filter(i=>!member.has(i))};
      const overlap=new Set(alt.rows.filter(i=>member.has(i)));
      const trim=rows=>st.remove?rows.filter(i=>!overlap.has(i)):rows;
      const x=trim(a.rows),y=trim(alt.rows);
      const shown=st.markers.includes(st.marker)?st.markers:[st.marker,...st.markers];
      const rank=shown.map(m=>{
        const u=data(x,m),v=data(y,m);
        return {m,d:ks(u,v),a:median(u),b:median(v),na:u.length,nb:v.length};
      }).sort((l,r)=>(Number.isFinite(r.d)?r.d:-1)-(Number.isFinite(l.d)?l.d:-1));
      const u=data(x,st.marker),v=data(y,st.marker);
      const stats=groups.map(g=>shown.map(m=>{
        const values=g.rows.map(i=>num(cols[m][i])).filter(Number.isFinite);
        return {n:values.length,value:st.metric==='median'?median(values.sort(cmp)):mean(values)};
      }));
      const limits=shown.map((m,j)=>{
        const vals=stats.map(row=>row[j].value).filter(Number.isFinite);
        return [Math.min(...vals),Math.max(...vals)];
      });
      const aNames=groups.map(g=>g.name);
      const bNames=[['rest','Rest of scope'],...aNames.map(k=>['g'+k,k])];
      root.innerHTML=`<div class="mc-tools">
        ${select('mode','Group by',choices,st.mode)}
        ${st.mode==='column'?select('column','Column',columns,st.column):''}
        ${select('a','Group A',aNames,st.a)}
        ${st.pin?btn('unpin','Unpin B'):select('b','Reference B',bNames,st.b)}
        ${btn('pin','Pin A as B')}
        ${st.mode==='selection'?btn('refresh','Refresh selection'):''}
        ${select('marker','Marker',markers,st.marker)}
        ${btn('csv','Summary CSV','primary')}${reportButton('cmpReport','Add the distribution and marker comparison for groups A and B')}
      </div>
      <div class="mc-legend">
        <button data-act="a" style="color:${teal}">A · ${esc(a.name)} (${count(x.length)})</button>
        <button data-act="b" style="color:${blue}">B · ${esc(alt.name)} (${count(y.length)})</button>
        <span>${count(overlap.size)} shared</span>
        <label><input type="checkbox" data-field="remove" ${st.remove?'checked':''}> Exclude shared cells from both</label>
        <span class="mc-note">${count(scope.length)} cells in scope</span>
      </div>
      <div class="mc-cols"><div class="mc-panel">
        <div class="mc-title">${esc(st.marker)} distribution</div>
        <div class="mc-note">Within-group percentages · A ${count(u.length)} measured · B ${count(v.length)} measured</div>
        ${histogram(u,v,st.marker)}
        <div class="mc-note">Each group uses its own measured denominator. Select A or B above to highlight its cells.</div>
      </div>
      <div class="mc-panel"><div class="mc-title">Marker rank</div>
        <div class="mc-note">KS distance spans 0–1. Larger values indicate greater separation.</div>
        ${grid(['Marker','KS D','Median A','Median B'],rank.map((r,i)=>`<tr><td><button class="mc-cell" data-rank="${i}" aria-pressed="${r.m===st.marker}">${esc(r.m)}</button></td><td>${fmt(r.d)}</td><td>${fmt(r.a)}</td><td>${fmt(r.b)}</td></tr>`).join(''))}
      </div></div>
      <div class="mc-panel"><div class="mc-tools">
        <div class="mc-title">Group × marker</div>${select('metric','Summarize by',[['mean','Mean'],['median','Median']],st.metric)}
        ${btn('heatcsv','Heatmap CSV')}${reportButton('groupReport','Add the group by marker summary for all displayed groups')}${st.mode==='column'&&st.metric==='mean'?btn('add','+ Add mean heatmap to figure'):''}
      </div>
      <div class="mc-note">Color scales separately per marker. Each row includes all its members, including overlaps. Select a value to compare that group and marker.</div>
      ${grid(['Group','Cells',...shown],groups.map((g,i)=>`<tr><td><button class="mc-cell" data-group="${i}" aria-pressed="${g.name===st.a}">${esc(g.name)}</button></td><td>${count(g.rows.length)}</td>`+
        stats[i].map(({value,n},j)=>{
          const [min,max]=limits[j],t=!n?0:max===min ? .28 : (value-min)/(max-min);
          return `<td style="background:rgba(0,124,115,${.02+t*.76});color:${t>.76?'white':'#142f45'}"><button class="mc-cell" data-group="${i}" data-col="${j}" title="${n} measured">${fmt(value)}</button></td>`;
        }).join('')+'</tr>').join(''))}
      <details><summary>Choose markers · ${shown.length} displayed</summary><div class="mc-tags">${markers.map((m,i)=>`<label><input type="checkbox" value="${i}" ${shown.includes(m)?'checked':''}>${esc(m)}</label>`).join('')}</div>
        ${btn('apply','Apply markers')}</details></div>
      <div class="mc-panel"><div class="mc-tools"><div class="mc-title">Across datasets</div>
        ${select('group','Summarize all sections by',[['slideName','Slide'],['patient','Patient'],['cohort','Cohort'],['dataset','Dataset'],['sample','Sample'],['timepoint','Timepoint']],st.group)}
        ${btn('summary','Summarize '+st.marker,'primary')}${btn('patients','Patient tests')}</div>
        <div class="mc-note">Uses all cells in every loaded section, independently of the current section’s filter. Patient means give each patient equal weight within a group.</div>
        <div data-report></div></div>`;
      const cellIds=rows=>rows.map(i=>cols.CellID[i]);
      $('cmpReport').disabled=!x.length||!y.length;
      bindReport('cmpReport','Population comparison',()=>({type:'compare',id:meta.id,
        a:cellIds(x),b:cellIds(y),marker:st.marker,markers:shown,shared:overlap.size,remove:st.remove}));
      $('groupReport').disabled=!groups.some(g=>g.rows.length);
      bindReport('groupReport','Group by marker',()=>({type:'groups',id:meta.id,
        groups:groups.map(g=>cellIds(g.rows)),markers:shown,metric:st.metric}));
      root.onchange=e=>{
        const k=e.target.dataset.field;if(!k)return;
        st[k]=k==='remove'?e.target.checked:e.target.value;
        if(k==='mode'||k==='column'){st.a='';st.b='rest';update();}
        else if(k==='group'){across();}else draw();
      };
      root.onclick=e=>{
        const b=e.target.closest('button');if(!b)return;
        if(b.dataset.rank!=null){st.marker=rank[+b.dataset.rank].m;draw();return;}
        if(b.dataset.group!=null){
          const g=groups[+b.dataset.group];st.a=g.name;
          if(b.dataset.col!=null)st.marker=shown[+b.dataset.col];
          if(st.mode!=='selection')M.select(g.rows);
          draw();return;
        }
        switch(b.dataset.act){
          case 'refresh':update();break;
          case 'pin':if(!a.rows.length)return M.toast('Select a nonempty group first.');
            st.pin={name:a.name,ids:new Set(a.rows.map(i=>cols.CellID[i]))};draw();break;
          case 'unpin':delete st.pin;st.b='rest';draw();break;
          case 'a':M.select(x);break;
          case 'b':M.select(y);break;
          case 'apply':{
            const checked=Array.from(root.querySelectorAll('.mc-tags input:checked'),t=>markers[+t.value]);
            if(!checked.length)return M.toast('Select at least one marker.');
            st.markers=checked;if(!checked.includes(st.marker))st.marker=checked[0];draw();break;
          }
          case 'add':M.add({kind:'heatmap',markers:shown.slice(),group:st.column,title:'Mean by '+st.column});break;
          case 'csv':exportCsv('marker-comparison.csv',[
            ['dataset','slideName','section','group A','group B','shared','exclude shared','A cells','B cells','marker','A measured','B measured','A median','B median','KS D'],
            ...rank.map(r=>[meta.dataset,meta.slideName,meta.section,a.name,alt.name,overlap.size,st.remove,x.length,y.length,r.m,r.na,r.nb,r.a,r.b,r.d])]);break;
          case 'heatcsv':exportCsv('group-markers.csv',[
            ['dataset','slideName','section','group','cells','marker','measured',st.metric],
            ...groups.flatMap((g,i)=>shown.map((m,j)=>[meta.dataset,meta.slideName,meta.section,g.name,g.rows.length,m,stats[i][j].n,stats[i][j].value]))]);break;
          case 'summary':across();break;
          case 'patients':patientTests(markers,shown);break;
        }
      };
    }
    async function across(){
      const token=++epoch,report=root.querySelector('[data-report]'),marker=st.marker,group=st.group;
      try{
        const stats=[];
        if(cache?.marker===marker)stats.push(...cache.stats);
        else {
          for(const s of M.sections){
            if(token!==epoch||!root.isConnected)return;
            report.textContent='Summarizing section '+(stats.length+1)+' of '+M.sections.length+'…';
            const remote=s.id===meta.id?cols:await M.data(s.id);
            const data=remote.CellID ? remote : remote.cols;
            const values=data[marker],total=data.CellID.length;
            let sum=0,n=0;
            if(values)for(const raw of values){const v=num(raw);if(Number.isFinite(v)){sum+=v;n++;}}
            stats.push({...s,total,n,sum});
          }
        }
        if(token!==epoch||!root.isConnected)return;
        cache={marker,stats};
        const skipped=stats.filter(r=>!r[group]).length,empty=stats.filter(r=>!r.n).length;
        const header=[group==='slideName'?'Dataset / slide':group,'Sections','Cells','Measured','Cell mean','Patients','Mean of patient means'];
        const rows=summary(stats,group);
        report.innerHTML=`<div class="mc-note"><strong>${esc(marker)}</strong> · ${skipped} sections missing a group label omitted · ${empty} sections without measurements. Patient-weighted means require complete patient IDs for measured cells.</div>`+
          (rows.length?grid(header,rows.map(row=>'<tr>'+row.map((v,j)=>'<td>'+(!j?esc(v):j===4||j===6?fmt(v):count(v))+'</td>').join('')+'</tr>').join(''))+
          '<div class="row">'+btn('report','Export summary CSV')+reportButton('acrossReport','Add the summary across all sections')+'</div>':'Assign group labels in Data to compare these sections.');
        bindReport('acrossReport','Across sections',()=>({type:'across',marker,group}));
        const save=report.querySelector('button');if(save)save.onclick=()=>exportCsv('section-summary.csv',[
          ['Marker',...header],...rows.map(r=>[marker,...r])]);
      }catch(error){if(token===epoch)report.textContent=error.message;}
    }
    update();
  };
})();
