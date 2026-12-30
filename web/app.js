'use strict';
const $=id=>document.getElementById(id), esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]),
  fmt=n=>Number(n).toLocaleString('en-US'), val=id=>$(id)?.value??'', num=id=>Number(val(id)), checked=id=>!!$(id)?.checked,
  opt=(pairs,v)=>pairs.map(t=>{const [k,l]=Array.isArray(t)?t:[t,t];return '<option value="'+esc(k)+'" '+(String(k)===String(v)?'selected':'')+'>'+esc(l)+'</option>'}).join(''),
  sel=(id,label,pairs,v)=>'<label>'+esc(label)+'<select id="'+id+'">'+opt(pairs,v)+'</select></label>',
  input=(id,label,v='',type='text',attrs='')=>'<label>'+esc(label)+'<input id="'+id+'" type="'+type+'" value="'+esc(v)+'" '+attrs+'></label>',
  check=(id,label,on=false)=>'<label class="check"><input id="'+id+'" type="checkbox" '+(on?'checked':'')+'>'+esc(label)+'</label>',
  btn=(id,label,cl='')=>'<button id="'+id+'" class="'+cl+'">'+esc(label)+'</button>',
  title=(t,h)=>'<div><h1>'+esc(t)+'</h1><div class="small">'+esc(h)+'</div></div>',
  call=(id,fn)=>{$(id).onclick=guard(fn)}, change=(id,fn)=>{$(id).onchange=guard(fn)};
const M=window.M={sections:[],rows:[],selected:new Set(),cols:{},meta:null,numeric:[],hovered:null,revision:0};
const tabs=['Report','Data','Explore','Populations','Compare','Spatial','Figures'];
let activeTab='Report', scope='', qcFilter='', tool='box', left={},right={}, panels=[], spatialForm=null, tableLimit=80, report={}, lastRun=null;
let timer, views=[], fileQueue=[], pageSerial=0, busyDepth=0, selectionLabel='', hiddenTimer;
function toast(t){clearTimeout(timer);$('notice').textContent=String(t);$('notice').hidden=false;timer=setTimeout(()=>$('notice').hidden=true,6500)}
function error(e){const msg=e.message||String(e);if($('dialog').open){$('problem').hidden=false;$('problem').textContent=msg;$('problem').scrollIntoView({block:'nearest'})}else toast(msg)}
function guard(fn){return async (...a)=>{try{return await fn(...a)}catch(e){error(e)}}}
async function api(obj){
 const resp=await fetch('api',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(obj)});
 const data=await resp.json(); if(!resp.ok)throw Error(data.error||'Request failed');return data;
}
async function busy(msg,fn){
 const d=$('dialog'), b=$('progress'),progress=b.querySelector('progress');if(busyDepth)return;
 busyDepth++;(d.open?d:document.body).append(b);b.hidden=false;$('activity').textContent=msg;progress.removeAttribute('value');
 const poll=setInterval(async()=>{try{let p=await (await fetch('progress')).json();if(p.text){$('activity').textContent=p.text;progress.value=p.done/p.total}}catch{}},600);
 try{return await fn()}finally{clearInterval(poll);b.hidden=true;document.body.append(b);busyDepth--}
}
function modal(name,html,wide=false){
 $('dialog').className=wide?'wide':'';$('dialog').querySelector('h2').textContent=name;
 $('form').innerHTML=html+'<div class="warning" id="problem" hidden></div>';if(!$('dialog').open)$('dialog').showModal();
}
function closeModal(){if($('dialog').open)$('dialog').close()}
function download({download,name}){const a=document.createElement('a');a.href='file/'+download;a.download=name;a.click()}
function rawFile(f){return new Promise((resolve,reject)=>{if(!f)return reject(Error('Choose a file first.'));let r=new FileReader();r.onload=()=>resolve({name:f.name,data:r.result.split(',')[1]});r.onerror=()=>reject(Error('File read failed.'));r.readAsDataURL(f)})}
function chosen(ids){return ids==='all'?M.sections.map(s=>s.id):[M.meta.id]}
function activeOnly(){return [M.meta.id]}
function chooseTarget(){return sel('targetScope','Apply to',[['one','Current section'],['all','All sections']],'one')}
async function data(id){
 const obj=await api({action:'data',id}), c=Object.create(null);
 obj.columns.forEach((name,j)=>{c[name]=obj.data.map(r=>r[j])});return c
}
function resetPlots(){
 const columns=Object.keys(M.cols),numeric=M.numeric, first=(...args)=>args.find(c=>columns.includes(c));
 const x=first('CD45',numeric.find(c=>c!=='CellID'),'CellID'),y=first('ECAD',numeric.find(c=>c!==x&&c!=='CellID'),x);
 const region=first('ROI',...columns.filter(k=>k.startsWith('ROI_')))||'';
 const marker=first('CD45p',...binaries())||x;
 left={kind:M.meta.x&&M.meta.y?'map':'hist',marker,mode:binaries().includes(marker)?8:1,roi:region,dot_color:'#008677',palette:'viridis',dot_size:2,preview:50000,x,y,log:'raw'};
 const ux=first('UMAP1','UMAP_1','UMAP_0','UMAP0','tSNE1','tSNE_1','tSNE_0');
 const uy=first('UMAP2','UMAP_2','tSNE2','tSNE_2');
 right={kind:ux&&uy?'embedding':'scatter',x:ux&&uy?ux:x,y:ux&&uy?uy:y,marker:x,color:first('Cluster','Phenotype','CD45p')||'',mode:1,roi:region,log:'raw',dot_size:2,palette:'viridis',preview:50000};
}
function binaries(){return M.numeric.filter(c=>c!=='CellID'&&M.cols[c].some(v=>v!=null)&&M.cols[c].every(v=>v==null||v===1||v===0))}
function markers(){return M.numeric.filter(c=>c!=='CellID'&&![M.meta.x,M.meta.y].includes(c)&& !/^ROI_|^frame_/.test(c))}
function setRows(){
 M.rows=M.cols.CellID.map((_,i)=>i).filter(i=>(!scope||M.cols[scope]?.[i]===1)&&(!qcFilter||M.cols.QC_Status?.[i]===qcFilter));
 M.revision++;M.selected=new Set();selectionLabel='';tableLimit=80
}
async function sync(state,id,reset=false,beforeRender=null){
 if(Object.hasOwn(state,'advanced'))M.advanced=state.advanced;
 if(reset||Object.hasOwn(state,'advanced'))M.patientResults=null;
 if(reset||!state.sections.length||state.ifm===null||M.sections.some(x=>!state.sections.some(y=>y.id===x.id)))M.ifm=null;
 if(state.ifm)M.ifm=state.ifm;
 M.sections=state.sections;report=state.reports||{};
 const next=M.sections.find(s=>s.id===(id||state.active||M.meta?.id))||M.sections[0],old=M.meta;
 M.meta=next;
 if(next){
  M.cols=await data(next.id);M.numeric=Object.keys(M.cols).filter(k=>typeof M.cols[k].find(v=>v!=null)==='number');
  if(old?.id!==next.id||reset){scope=qcFilter='';resetPlots();spatialForm=null}
  if(!M.cols[scope])scope='';if(!M.cols.QC_Status)qcFilter='';
  setRows()
 }else{M.cols={};M.rows=[];M.selected=new Set();activeTab='Data'}
 if(beforeRender)beforeRender();
 closeModal();render();if(state.note)toast(state.note)
}
async function action(payload,text='Updating data…'){
 await busy(text,async()=>{const state=await api(payload);if(state.download){download(state);return}await sync(state,state.active,payload.action==='load')})
}
function draw(){
 if(!M.meta)return;
 for(const [canvas,spec] of views)if(canvas.isConnected)window.drawChart(canvas,spec)
}
function hover(index){M.hovered=index;draw();if($('cursor'))$('cursor').textContent=index==null?'':('Cell '+M.cols.CellID[index]+'  ·  '+[left.marker,right.x,right.y].filter(k=>k&&M.cols[k]).map(k=>k+' '+display(M.cols[k][index])).join('  ·  '))}
function select(indices,label=''){
 M.selected=new Set(indices);selectionLabel=label;tableLimit=80;
 if($('selected'))$('selected').textContent=fmt(M.selected.size)+' selected';
 if($('saveSel'))$('saveSel').disabled=!M.selected.size;
 if($('tableArea'))cellTable();
 rail();draw()
}
function scopeChange(){setRows();render()}
function rail(){
 const s=M.meta,side=$('rail'),prev=side.scrollTop;
 if(!s){side.innerHTML='<h3>No tables loaded</h3>';return}
 const bins=binaries(),calls=bins.filter(k=>!k.startsWith('ROI')&&!k.startsWith('QC_')&&k!=='tied'&&!/^Group\d/.test(k)),rois=bins.filter(k=>k.startsWith('ROI_'));
 let list=(names)=>names.map(c=>'<button class="railItem '+(c===selectionLabel?'picked':'')+'" data-call="'+esc(c)+'"><span>'+esc(c.replace(/^ROI_/,''))+'</span><span>'+fmt(M.rows.reduce((n,i)=>n+(M.cols[c][i]===1),0))+'</span></button>').join('');
 side.innerHTML='<div class="split"><div class="cap">Sections · '+M.sections.length+'</div>'+btn('railAdd','+ Import','mini flat')+'</div><div class="list">'+M.sections.map(m=>'<button data-sec="'+esc(m.id)+'" class="railItem '+(s.id===m.id?'active':'')+'"><span>'+esc(m.slideName)+'<br><small>'+esc(m.dataset)+' / '+esc(m.section)+'</small></span><span>'+fmt(m.n)+'</span></button>').join('')+'</div>'+
 btn('manage','Manage datasets','full flat')+'<hr><div class="cap">Analysis scope</div><div class="stack">'+sel('scope','Population',[['','All cells'],...bins],scope)+(M.cols.QC_Status?sel('qcFilter','Quality',[['','All QC statuses'],'Pass','Review','Fail'],qcFilter):'')+'</div><hr><div class="cap">Populations</div><div class="list">'+list([...new Set([...s.populations,...calls])])+'</div>'+btn('popNav','+ New population','full flat')+(rois.length?'<hr><div class="cap">Regions</div><div class="list">'+list(rois)+'</div>':'')+'<hr>'+btn('qcOpen','Quality control','full')+'<div class="tiny" style="margin:14px 5px">Local session · v2.4.0<br>'+fmt(M.rows.length)+' of '+fmt(s.n)+' cells in scope</div>';
 side.scrollTop=prev;
 side.querySelectorAll('[data-sec]').forEach(b=>b.onclick=guard(()=>busy('Opening table…',()=>sync({sections:M.sections,reports:report},b.dataset.sec))));
 side.querySelectorAll('[data-call]').forEach(b=>b.onclick=()=>{let k=b.dataset.call;select(M.rows.filter(i=>M.cols[k][i]===1),k)});
 change('scope',()=>{scope=val('scope');scopeChange()});if($('qcFilter'))change('qcFilter',()=>{qcFilter=val('qcFilter');scopeChange()});
 call('manage',()=>go('Data'));call('railAdd',importDlg);call('qcOpen',qcDlg);call('popNav',()=>go('Populations'))
}
function go(tab){$('notice').hidden=true;activeTab=tab;render()}
function render(){
 pageSerial++;views=[];M.hovered=null;
 $('tabs').innerHTML=tabs.map(t=>'<button data-tab="'+t+'" '+(!M.meta&&t!=='Data'&&t!=='Report'?'disabled':'')+' class="'+(t===activeTab?'on':'')+'">'+t+(t==='Figures'&&panels.length?' ('+panels.length+')':'')+'</button>').join('');
 $('tabs').firstElementChild.dataset.count=window.reportAdditions?.length||'';
 $('tabs').querySelectorAll('button').forEach((b,i)=>b.onclick=guard(async()=>{
  if(activeTab==='Report')await projectReports.remember();
  go(tabs[i])
 }));
 $('export').disabled=!M.meta;
 const host=$('workspace');host.innerHTML='';
 const reporting=activeTab==='Report';document.body.classList.toggle('reporting',reporting);$('export').hidden=reporting;
 if(reporting){window.renderCohort(host);return}
 rail();
 if(M.meta?.stale)host.innerHTML='<p class="warning">Data or settings changed. Rerun spatial analysis before using derived results.</p>';
 const view=document.createElement('div');host.append(view);
 ({Data:renderData,Explore:explore,Populations:populationTab,Compare:window.renderCompare,Spatial:spatialTab,Figures:figureTab})[activeTab](view);
}
// Export the same cells and figure settings through both destinations.
function figurePanel(spec,ids){
 return {id:M.meta.id,spec:JSON.parse(JSON.stringify(spec)),
  ids:ids===undefined?(M.rows.length<M.meta.n?M.rows.map(i=>M.cols.CellID[i]):null):ids};
}
function add(spec,ids){
 panels.push(figurePanel(spec,ids));
 $('tabs').lastElementChild.textContent='Figures ('+panels.length+')';toast('Panel '+panels.length+' added to Figures')
}
Object.assign(M,{data,toast,select,hover,add});

// Generate the spec on click, so the last edit and current scope always travel together.
function reportButton(id,subject){
 return '<button id="'+id+'" type="button" title="'+esc(subject)+'" class="mini">Add to report</button>';
}
function bindReport(id,title,build){
 const button=$(id);
 if(!button)return;
 call(id,async()=>{
  if(busyDepth)return;
  if($('dialog').open)$('problem').hidden=true;
  button.disabled=true;
  try{
   const spec=build();
   if(await window.addToReport(structuredClone(spec),title)===false)return;
   // The global toast is behind the native dialog while a result is open.
   if($('dialog').open){
    button.textContent='Added';
    setTimeout(()=>{button.textContent='Add to report'},2000);
   }
  }finally{button.disabled=false}
 })
}
function reportPlot(spec,ids){
 const panel=figurePanel(spec,ids);
 if(panel.ids&&!panel.ids.length)throw Error('Choose a scope containing cells.');
 return {type:'figure',panels:[panel],style:{cols:1,letters:false}};
}
function reportRunOptions(id,ids){
 const current=ids.includes(M.meta.id);
 if(ids.length<2||!current)return '';
 return sel(id,'Report scope',[['current','Current section'],['all','Full batch']],'current');
}
function reportRun(type,id){
 return val(id)==='current'?{type,id:M.meta.id}:{type};
}
const modes=['Intensity · automatic','Positive / negative','Positive density','Categories','Category percentages','Four groups','Raw intensity','Dots + contours','Category labels','Contours','Density + contours','Category colors','Dots + ROI','Contours + ROI'];
function plotHtml(k,spec){
 const map=spec.kind==='map',hist=spec.kind==='hist',names=Object.keys(M.cols);
 const types=[['map','Cell map'],['scatter','Scatter'],['embedding','UMAP / t-SNE'],['hist','Histogram'],['density','Density']];
 const opts=map?sel(k+'marker','Column',names,spec.marker)+sel(k+'mode','Display',modes.map((v,i)=>[i+1,v]),spec.mode):
 hist?sel(k+'marker','Measurement',M.numeric,spec.marker)+sel(k+'log','Scale',['raw','ln','asinh'],spec.log):
 sel(k+'x','X axis',M.numeric,spec.x)+sel(k+'y','Y axis',M.numeric,spec.y)+(spec.kind==='density'?'':sel(k+'color','Color by',[['','Uniform'],...names],spec.color));
 return '<div class="panel"><div class="row charthead">'+sel(k+'kind','',types,spec.kind)+'<div class="grow"></div>'+btn(k+'settings','Style','mini')+btn(k+'pin','+ Figure','mini flat')+reportButton(k+'Report','Add this plot using all cells in the current scope')+'</div><div class="controlrow">'+opts+'</div><div class="plot"><canvas aria-label="'+(map?'Cell map':esc(spec.kind))+'" id="'+k+'canvas"></canvas></div><div class="plotLegend" id="'+k+'legend"></div></div>'
}
function plotEvents(k,spec){
 const canvas=$(k+'canvas');spec.tool=tool;views.push([canvas,spec]);
 for(const prop of ['kind','marker','mode','x','y','color','log']){
  if(!$(k+prop))continue;
  change(k+prop,()=>{
   spec[prop]=prop==='mode'?Number(val(k+prop)):val(k+prop);
   if(prop==='kind'&&spec.kind==='embedding'){
    let pair=[['UMAP1','UMAP2'],['tSNE1','tSNE2'],['UMAP_0','UMAP_1'],['UMAP_1','UMAP_2'],['tSNE_0','tSNE_1']].find(x=>M.cols[x[0]]&&M.cols[x[1]]);
    if(pair)[spec.x,spec.y]=pair;spec.log='raw'
   }
   if(prop==='kind'&&spec.kind==='scatter'){spec.x=left.marker==='CD45p'?'CD45':markers()[0]||'CellID';spec.y=M.cols.ECAD?'ECAD':markers()[1]||spec.x}
   if(prop==='kind'&&spec.kind==='map'){spec.marker=left.marker;spec.mode=left.mode}
   if(prop==='marker'&&spec.kind==='map')spec.mode=binaries().includes(spec.marker)?2:M.numeric.includes(spec.marker)&&new Set(M.cols[spec.marker]).size>50?1:12;
   if(prop==='mode'&&[2,3,8,10,11,13,14].includes(spec.mode)&&!binaries().includes(spec.marker))spec.marker=binaries()[0]||spec.marker;
   if(prop==='mode'&&spec.mode===6&&M.cols.Quadrant)spec.marker='Quadrant';
   if(['x','y','kind'].includes(prop)){delete spec.gate_x;delete spec.gate_y}
   render()
  })
 }
 const names={map:'Cell map',scatter:'Scatter plot',embedding:'Cell embedding',hist:'Distribution',density:'Density plot'};
 bindReport(k+'Report',names[spec.kind],()=>reportPlot(spec));
 call(k+'pin',()=>add(spec));call(k+'settings',()=>styleDlg(spec));
 const leg=$(k+'legend');if(spec.kind==='map'){
  leg.textContent=(M.meta.um_per_unit?'Calibrated · '+M.meta.um_per_unit+' µm/unit':'Coordinates in pixels')+'   ·   Y down';
  if(binaries().includes(spec.marker)){let n=M.rows.filter(i=>M.cols[spec.marker][i]===1).length;
   leg.textContent+='   ·   '+fmt(n)+' positive'}
 }else leg.textContent='Drag to select  ·  Scroll to zoom  ·  Double-click to reset';
}
function styleDlg(s){
 modal('Plot style','<div class="two">'+input('dot','Point size',s.dot_size,'number','min="0.1" step="0.5"')+input('hue','Point color',s.dot_color||'#097e73','color')+sel('ramp','Palette',['viridis','jet','blue','teal'],s.palette)+sel('sampling','Preview limit',[[50000,'50,000'],[100000,'100,000'],[0,'All cells']],s.preview)+sel('scaling','Axis scale',['raw','asinh','ln'],s.log)+sel('membership','ROI membership',[['','None'],...M.numeric],s.roi)+'</div><div class="small">Sampling affects points only. Counts and exports use all cells in scope.</div>'+btn('applyStyle','Apply','primary'));
 call('applyStyle',()=>{Object.assign(s,{dot_size:Math.max(.2,num('dot')),dot_color:val('hue'),palette:val('ramp'),preview:num('sampling'),log:val('scaling'),roi:val('membership')});closeModal();render()})
}
function display(x){return x==null?'—':typeof x==='number'?String(+x.toFixed(4)):String(x)}
function cellTable(){
 let rows=M.selected.size?Array.from(M.selected):M.rows;
 const cols=[...new Set(['CellID',left.marker,right.x,right.y,right.color,'Region','ClusterID','final_topics',...M.meta.columns])].filter(k=>k&&M.cols[k]);
 $('tableArea').innerHTML='<div class="split"><h3>'+(M.selected.size?'Selected cells':'Measurements')+'  <small>· '+fmt(rows.length)+'</small></h3><div class="row">'+btn('loadMore','Show more','mini')+btn('cellCSV','Download CSV','mini flat')+'</div></div><div class="tablebox celltable"><table><thead><tr>'+cols.map(c=>'<th>'+esc(c)+'</th>').join('')+'</tr></thead><tbody>'+rows.slice(0,tableLimit).map(i=>'<tr data-i="'+i+'">'+cols.map(c=>'<td>'+esc(display(M.cols[c][i]))+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
 $('loadMore').disabled=rows.length<=tableLimit;call('loadMore',()=>{tableLimit+=100;cellTable()});
 call('cellCSV',()=>action({action:'export',mode:'cells',ids_sections:activeOnly(),ids:rows.map(i=>M.cols.CellID[i])},'Writing CSV…'));
 $('tableArea').querySelector('tbody').onclick=e=>{let i=e.target.closest('tr')?.dataset.i;if(i!=null)select([+i])}
}
function explore(h){
 h.innerHTML='<div class="bar">'+title(M.meta.slideName,fmt(M.rows.length)+' cells in scope  ·  '+M.meta.dataset+' / '+M.meta.section)+'<div class="row"><div class="tools">'+['box','lasso','pan'].map(t=>btn(t,t[0].toUpperCase()+t.slice(1),tool===t?'onbtn':'')).join('')+'</div>'+btn('advanced','Analyze')+btn('gates','Set gates')+btn('saveSel','Save selection','primary')+'</div></div>'+
 '<div class="stack"><div class="two">'+plotHtml('l',left)+plotHtml('r',right)+'</div><div class="split"><div class="row"><b id="selected">'+fmt(M.selected.size)+' selected</b>'+btn('clearSel','Clear','flat mini')+'</div><span class="small" id="cursor"></span></div><div id="tableArea" class="panel"></div></div>';
 plotEvents('l',left);plotEvents('r',right);
 for(let t of ['box','lasso','pan'])call(t,()=>{tool=t;render()});
 call('clearSel',()=>select([]));call('advanced',advancedDlg);call('gates',gateDlg);call('saveSel',saveSelection);$('saveSel').disabled=!M.selected.size;cellTable();requestAnimationFrame(draw)
}
window.addEventListener('resize',()=>{clearTimeout(hiddenTimer);hiddenTimer=setTimeout(draw,80)});
