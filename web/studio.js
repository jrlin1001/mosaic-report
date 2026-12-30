'use strict';
// The browser holds local labels and draft choices. Coded files are assembled on the local server.
window.reportAdditions=[];
window.studio=(()=>{
 const items=window.reportAdditions, archive=new Map(), modes=[
  ['slide','Single slide','Profile one section, its cells and markers.','<rect x="4" y="8" width="28" height="19" rx="2"/><path d="M11 8v19"/><circle cx="22" cy="17.5" r="5"/>'],
  ['roi','Compare ROIs','Compare named regions on the same section.','<circle cx="13" cy="17" r="10"/><circle cx="23" cy="17" r="10"/><path d="M17 13v8m3-8v8"/>'],
  ['cohort','Cohort','Combine sections by patient, group or visit.','<circle cx="18" cy="11" r="4"/><path d="M10 28v-2a8 8 0 0116 0v2M9 10a4 4 0 000 8M27 10a4 4 0 010 8M3 27q0-6 5-6M33 27q0-6-5-6"/>']
 ];
 let mode='slide',draft=null,editor=null;
 const badge=()=>{$('tabs').firstElementChild.dataset.count=items.length||''};
 function reset(ids=[]){
  items.length=0;for(const id of ids)if(archive.has(id))items.push(archive.get(id));badge();
  editor=null
 }
 window.addToReport=async(spec,title)=>{
  await busy('Saving the analysis and its source tables…',async()=>{
   const data=await api({action:'report_add',spec});
   archive.set(data.id,data);items.push(data);badge();
   toast((title||data.title)+' added. Open Report to review the outline.')
  });
  return true
 };
 function home(){
  return '<div class="bar studio-top"><div><div class="cap">Mosaic Report · 2.2</div><h1>What would you like to report?</h1></div><a class="guide" href="tutorial" target="_blank" rel="noopener">Tutorial ↗</a></div>'+
   '<div class="mode-cards" role="group" aria-label="Report type">'+modes.map(([k,t,d,icon])=>
    '<button type="button" id="mode-'+k+'" data-mode="'+k+'" aria-pressed="'+(k===mode)+'"><svg viewBox="0 0 36 34" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true">'+icon+'</svg><strong>'+t+'</strong><span>'+d+'</span></button>').join('')+'</div>'+
   '<div class="panel demo-start bar"><div><h2>Guided tutorial</h2><p class="small">Generate a report from simulated cells and check it against ground truth. Your own data stay separate.</p></div>'+
   '<div class="row"><div>'+btn('demoMini','Try Mini','primary')+'<small>Built in · 4 patients</small></div>'+
   '<div><div class="row"><a class="guide" id="demoDownload" target="_blank" rel="noopener noreferrer" href="https://github.com/jrlin1001/mosaic-report/releases/download/v2.2.0/Mosaic-Standard.zip">Download Standard</a>'+
   btn('demoStandard','Open Standard ZIP')+'</div><small>24 patients · 384,000 cells · 18 MB</small></div></div>'+
   '<input hidden type="file" id="demoFile" accept=".zip" aria-label="Standard demo ZIP"></div>'+
   '<div class="panel stack"><div class="bar"><div><h2>Start from cells</h2><p class="small">Import a CSV, TSV, folder or ZIP. Mosaic Data exports can include gates, QC and ROI files.</p></div>'+
   '<div class="row">'+btn('coData','Import cells','primary')+btn('coBatch','Import Mosaic Data')+'</div></div>'+
   (M.meta?'<div class="loaded bar"><div><b>'+esc(M.meta.slideName)+'</b> · '+fmt(M.meta.n)+' cells<p class="small">'+fmt(M.sections.length)+' sections loaded'+(M.sections.every(s=>s.demo)?' · Exemplar-001 and technical copies':'')+'</p></div>'+btn('coUse','Use loaded cells')+'</div>':'')+'</div>'+
   '<div id="addedList"></div>';
 }
 function selectMode(k){
  mode=k;
  document.querySelectorAll('[data-mode]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.mode===k)));
  if($('coExtras'))$('coExtras').hidden=k!=='cohort';
 }
 function list(){
  const box=$('addedList');if(!box)return;
  box.innerHTML=items.length?'<div class="panel stack"><h2>Added analyses · '+items.length+'</h2><div class="small">These retain their original cells, filters and gates. Check that they match this report.</div>'+
   items.map((a,i)=>'<div class="split"><a href="file/'+esc(a.preview)+'" target="_blank" rel="noopener">'+esc(a.title)+'</a><button data-takeout="'+i+'" class="flat mini">Remove</button></div>').join('')+'</div>':'';
  box.querySelectorAll('[data-takeout]').forEach(b=>b.onclick=()=>{items.splice(+b.dataset.takeout,1);badge();list()})
 }
 const payload=()=>({added:items.map(a=>a.id)});
 const cleanLayout=q=>(q.layout||[]).filter(k=>!k.key.startsWith('analysis_')||items.some(a=>'analysis_'+a.id===k.key));
 function setMode(k){mode=k}
 async function open(id,next,stored=null){
  await busy('Checking this section…',async()=>{
   const info=await api({action:'profile_inspect',id}),r=info.review;
   if(M.meta?.id!==id)await sync(await api({action:'state'}),id);
   const selected=r.markers.filter(m=>m.binary);
   const markers=(selected.length?selected:r.markers).map(m=>m.name);
   const initial={mode,markers,focus:markers[0],phenotype:r.phenotypes[0]||'',regions:info.choices.filter(o=>o.selected).map(o=>o.index),qc:r.qc===1,figures:false,preparation:{gates:[]}};
   draft={info,q:stored||initial};next();
  })
 }
 function profile(host,bind,next,back,done){
  const {info,q}=draft,r=info.review,roi=q.mode==='roi',meta=M.sections.find(s=>s.id===info.id),cols=info.columns;
  if(!meta){host.innerHTML='<p>The selected section is no longer loaded.</p>'+btn('profileBack','Choose input');bind('profileBack',back);return}
  const mp=r.markers.map(({name,binary},i)=>{
   const rule=q.preparation.gates.find(g=>g.marker===name);
   return '<tr><td>'+check('pm'+i,name,q.markers.includes(name))+'</td><td>'+(binary?'% positive':'Mean')+'</td><td>'+
   (binary?'Existing call':cols.some(c=>c.toLowerCase()===(name+'p').toLowerCase())?'Gate supplied':
    '<div class="prep-cut"><select aria-label="Operator for '+esc(name)+'" id="po'+i+'">'+opt([['>=','≥'],['>','>']],rule?.op||'>=')+'</select><input aria-label="Raw cutoff for '+esc(name)+'" id="pc'+i+'" type="number" step="any" value="'+esc(rule?.threshold)+'" placeholder="Optional"></div>')+'</td></tr>';
  }).join('');
  host.innerHTML='<div class="bar">'+title(roi?'Compare ROIs':'Single slide','Descriptive report · '+fmt(r.cells)+' cells before filtering')+'<div class="row">'+btn('profileLoad','Load recipe')+btn('profileRun','Generate report','primary')+'</div></div>'+
   '<input type="file" hidden id="profileFile" accept=".json">'+
   '<div class="panel stack"><div class="two">'+sel('profileSection','Slide / section',M.sections.map(m=>[m.id,m.slideName+' / '+m.section]),info.id)+'<div id="profileLead"></div></div>'+
   (r.qc?check('profileQC','Require QC_Pass = 1 · '+fmt(r.passed)+' passing cells',q.qc):'<p class="small">No complete QC flags. All cells enter the report.</p>')+'</div>'+
   (roi?'<div class="panel stack"><h2>Choose regions</h2><p class="small">Select two or more. The first minus the second is the main contrast. Use the arrows to change their order. Local names become numbered ROI codes in the PDF.</p><div id="roiChoices"></div></div>':'')+
   '<div class="panel stack"><div class="bar"><h2>Measurements</h2><div class="row">'+btn('profileAll','Select all','mini')+btn('profileNone','Clear','mini')+'</div></div>'+
   '<p class="small">Select existing calls or raw means. Enter a cutoff to add positivity without changing the cell table.</p>'+
   (mp?'<div class="tablebox"><table><thead><tr><th>Include</th><th>Statistic</th><th>Add % positive</th></tr></thead><tbody>'+mp+'</tbody></table></div>':'<p>No suitable measurements found. Check the data in the Data tab.</p>')+
   '<div class="two">'+sel('profileType','Cell composition',[['','Skip composition'],...r.phenotypes],q.phenotype)+'<div class="co-pad">'+check('profileFigures','Also save figures as PDF, PNG and JPG',q.figures)+'</div></div></div>'+
   '<div id="addedList"></div><div class="row right">'+btn('profileBack','Change input','flat')+btn('profileBottom','Generate report','primary')+'</div>';
  function read(){
   const markers=[],gates=[];
   r.markers.forEach((m,i)=>{
    if(checked('pm'+i))markers.push(m.name);
    if(val('pc'+i)!==''){gates.push({marker:m.name,threshold:num('pc'+i),op:val('po'+i)});markers.push(m.name+'p')}
   });
   if(!markers.includes(q.focus))q.focus=markers[0]||'';
   Object.assign(q,{markers,preparation:{gates},qc:checked('profileQC'),figures:checked('profileFigures'),phenotype:val('profileType')});
   $('profileLead').innerHTML=sel('profileFocus','Lead measurement',markers,q.focus);
   change('profileFocus',()=>{q.focus=val('profileFocus')})
  }
  function regions(){
   const box=$('roiChoices');if(!box)return;
   if(info.choices.length<2){
    box.innerHTML='<div class="warning">This section needs at least two region memberships. Import a membership or geometry file in Data → Import regions, then reopen this slide.</div>'+btn('moreRegions','Open Data');
    bind('moreRegions',()=>go('Data'));return
   }
   const ordered=[...q.regions,...info.choices.filter(o=>!q.regions.includes(o.index)).map(o=>o.index)];
   box.innerHTML=ordered.map((id,i)=>{
    if(!Number.isInteger(id)||!info.choices[id])throw Error('Invalid region selection.');
    const o=info.choices[id],on=q.regions.includes(id);
    return '<div class="roi-line">'+check('pr'+id,(on?'ROI '+(i+1)+' · ':'')+o.name,on)+'<small>'+fmt(o.n)+' cells</small>'+
     (on?moves(i,q.regions.length):'<span></span>')+'</div>'
   }).join('');
   info.choices.forEach(({index:id})=>change('pr'+id,()=>{
    if(checked('pr'+id))q.regions.push(id);else q.regions=q.regions.filter(k=>k!==id);regions()
   }));
   bindMoves(box,q.regions,regions)
  }
  list();regions();read();
  for(const el of host.querySelectorAll('input:not([type=file]),select'))if(!el.onchange)el.onchange=read;
  change('profileSection',()=>open(val('profileSection'),next));
  for(const id of ['profileAll','profileNone'])bind(id,()=>{
   r.markers.forEach((_,i)=>{$('pm'+i).checked=id==='profileAll';if(id==='profileNone'&&$('pc'+i))$('pc'+i).value=''});read()
  });
  const run=async()=>{
   if(host.querySelector('input:invalid'))throw Error('Enter valid raw cutoffs.');
   read();
   if(roi&&q.regions.length<2)throw Error('Select at least two regions.');
   await busy('Generating a descriptive report…',async()=>{
    const req={action:'profile_run',id:info.id,columns:info.columns,fingerprint:info.fingerprint,settings:structuredClone(q),layout:cleanLayout(q),...payload()};
    const e=await api(req);e.request=req;done(e)
   })
  };
  bind('profileRun',run);bind('profileBottom',run);bind('profileBack',back);
  bind('profileLoad',()=>$('profileFile').click());
  change('profileFile',async()=>{
   const v=JSON.parse(await $('profileFile').files[0].text());
   if(!['2.0.0','2.1.0','2.2.0'].includes(v.version)||v.kind!==q.mode||v.mode!==q.mode||!Array.isArray(v.regions)||!Array.isArray(v.markers)||!Array.isArray(v.preparation?.gates)||
    v.regions.some(i=>!Number.isInteger(i)||!info.choices[i])||new Set(v.regions).size!==v.regions.length||
    v.markers.some(n=>!r.markers.some(m=>m.name===n)&&!v.preparation.gates.some(g=>g.marker+'p'===n)))throw Error('Choose a compatible recipe for this mode and panel.');
   draft.q=v;next();toast('Check the numbered regions, gate thresholds and captions. Add any saved analyses again.')
  })
 }
 function moves(i,n){
  return '<span class="move-group"><button class="mini" aria-label="Move up" data-i="'+i+'" data-move="-1" '+(!i?'disabled':'')+'>↑</button><button class="mini" aria-label="Move down" data-i="'+i+'" data-move="1" '+(i===n-1?'disabled':'')+'>↓</button></span>'
 }
 function bindMoves(box,arr,redraw){
  box.querySelectorAll('[data-move]').forEach(b=>b.onclick=()=>{
   const i=+b.dataset.i;arr.splice(i+Number(b.dataset.move),0,arr.splice(i,1)[0]);redraw()
  })
 }
 function outline(host,run,bind,finish,turn){
  if(!editor||editor.id!==run.id)editor={id:run.id,rows:structuredClone(run.outline),dirty:false};
  const ed=editor,rows=ed.rows;
  const editing=document.createElement('section');
  editing.className='panel outline';
  host.querySelector('.co-view').before(editing);
  const extras=items.filter(a=>!rows.some(x=>x.key==='analysis_'+a.id));
  for(const item of extras){
   const i=rows.findIndex(x=>x.key==='methods');
   rows.splice(i<0?rows.length:i,0,{key:'analysis_'+item.id,title:item.title,visible:true,caption:'',pages:0});ed.dirty=true
  }
  function flag(){
   ed.dirty=true;
   $('outlineUpdate').hidden=false;$('pendingNotice').hidden=false;
   for(const b of host.querySelectorAll('#coPDF,#coSettings,#coPlates,#coDataZip,[data-csv]'))b.disabled=true
  }
  function draw(open=true){
   editing.innerHTML='<div class="bar"><div class="row">'+btn('outlineEdit',open?'Close outline':'Edit outline','mini')+
     '<span class="small">'+rows.filter(r=>r.visible).length+' sections</span></div><div class="row">'+
     (['cells','slide','roi'].includes(run.recipe.kind)?btn('outlineAdd','+ Add analysis','flat mini'):'')+
     btn('outlineUpdate','Update report','primary')+'</div></div>'+
    '<div id="pendingNotice" class="warning" hidden>Draft changed. Update the report to replace the preview and downloads.</div>'+
    '<div id="outlineRows" '+(open?'':'hidden')+'><p class="small">Uncheck sections to omit them from the PDF. Captions are exported verbatim. Keep identifiers out of them. Core data tables stay in the coded ZIP.</p>'+
    rows.map((b,i)=>'<div class="outline-line">'+check('show'+i,b.title,b.visible)+
     '<input id="caption'+i+'" aria-label="Caption for '+esc(b.title)+'" placeholder="Optional caption" maxlength="140" value="'+esc(b.caption)+'">'+
     (b.pages?btn('jump'+i,'p. '+(b.start+1),'mini flat'):'<span></span>')+moves(i,rows.length)+'</div>').join('')+'</div>';
   $('outlineUpdate').hidden=!ed.dirty;if(ed.dirty)flag();
   bind('outlineEdit',()=>draw(!open));
   if($('outlineAdd'))bind('outlineAdd',()=>{
    modal('Add an analysis','<p>Open a tool, select <b>Add to report</b> beside the result, then return to Report. Added results keep their original cells, filters and cutoffs.</p><div class="stack">'+
    [['Explore','Cell maps, densities and embeddings'],['Populations','Gates, labels and QC'],['Compare','Groups, distributions and patient tests'],['Spatial','Neighborhoods, clusters, LDA and IFM'],['Figures','Custom figures, volcano, forest and bubble plots'],['Data','Advanced analyses and interactions']].map(([k,d])=>btn('go'+k,k+' · '+d)).join('')+'</div>');
    for(const k of ['Explore','Populations','Compare','Spatial','Figures','Data'])call('go'+k,()=>{closeModal();go(k)})
   });
   rows.forEach((b,i)=>{
    change('show'+i,()=>{b.visible=checked('show'+i);flag();draw()});
    $('caption'+i).oninput=()=>{b.caption=val('caption'+i);flag()};
    if($('jump'+i))bind('jump'+i,()=>turn(b.start))
   });
   bindMoves(editing,rows,()=>{flag();draw()});
   bind('outlineUpdate',async()=>{
    const layout=rows.map(({key,caption,visible})=>({key,caption,visible}));
    if(!layout.some(x=>x.visible))throw Error('Select a section to include.');
    await busy('Updating the report…',async()=>{
     const req=run.request?{...run.request,action:'profile_run',layout,...payload()}:
      {action:'report_revise',run:run.id,layout,...payload()};
     const e=await api(req);
     if(run.request)e.request=req;
     reset(e.added);finish(e)
    })
   });
  }
  draw(ed.dirty);
 }
 function snapshot(){
  return {mode,draft,editor,archive:Array.from(archive.values()),added:items.map(a=>a.id)}
 }
 function reopen(saved={}){
  archive.clear();
  for(const a of saved.archive||[])archive.set(a.id,a);
  reset(saved.added);
  mode=modes.some(([k])=>k===saved.mode)?saved.mode:'slide';
  draft=saved.draft||null;
  editor=saved.editor||null
 }
 return {snapshot,reopen,home,selectMode,setMode,open,profile,outline,list,payload,reset,cleanLayout,
  mode:()=>mode,current:()=>draft,added:()=>items.length,restore:r=>{reset(r.added);mode=r.request?r.recipe.kind:'cohort'}}
})();
