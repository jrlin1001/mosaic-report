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
 function canReplaceDraft(){
  return !editor?.dirty||confirm('Discard the pending report edits? Cancel to keep the draft and choose Update report to save it as a new run.')
 }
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
  return '<div class="bar studio-top"><div><div class="cap">Mosaic Report · 2.5</div><h1>What would you like to report?</h1></div><a class="guide" href="tutorial" target="_blank" rel="noopener">Tutorial ↗</a></div>'+
   '<div class="mode-cards" role="group" aria-label="Report type">'+modes.map(([k,t,d,icon])=>
    '<button type="button" id="mode-'+k+'" data-mode="'+k+'" aria-pressed="'+(k===mode)+'"><svg viewBox="0 0 36 34" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true">'+icon+'</svg><strong>'+t+'</strong><span>'+d+'</span></button>').join('')+'</div>'+
   '<div class="panel demo-start bar"><div><h2>Guided tutorial</h2><p class="small">Generate a report from simulated cells and check it against ground truth. Your own data stay separate.</p></div>'+
   '<div class="row"><div>'+btn('demoMini','Try Mini','primary')+'<small>Built in · 4 patients</small></div>'+
   '<div><div class="row">'+btn('demoDownload','Download Standard','flat')+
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
 const templates={
  slide:['Single slide','Lead with the selected marker, slide map and available cell composition.'],
  roi:['ROI comparison','Highlight the first two regions and their differences within this section.'],
  overview:['Cohort overview','Summarize the cohort, QC and available marker or regional comparisons.'],
  response:['Treatment response','Prioritize between-group comparisons for your selected response groups.'],
  longitudinal:['Longitudinal study','Emphasize within-patient changes across paired visits.'],
  immune:['Immune microenvironment','Prioritize immune scores, spatial topics and interactions when available. Choose the analyses separately.'],
  custom:['Custom','Use Edit outline in the preview to choose sections, captions and page order.']
 };
 const formats=[['executive','Executive summary · 1–2 pages'],['scientific','Scientific report · up to 10 pages'],['complete','Comprehensive report · all pages']];
 const defaults=kind=>({template:['slide','roi'].includes(kind)?kind:'overview',format:'scientific'});
 // The layout never changes the study design, selected analyses or source tables.
 function publicationControls(kind,mode,holder,changed,legacy=!holder.publication){
  const keys=['slide','roi'].includes(kind)?[kind]:['overview',...(mode==='groups'?['response']:mode==='paired'?['longitudinal']:[]),'immune'];
  keys.push('custom');
  const spec=holder.publication;
  if(spec&&!keys.includes(spec.template))holder.publication={template:keys[0],format:spec.format};
  const choices=keys.map(key=>[key,templates[key][0]]);
  if(legacy)choices.unshift(['','Keep original layout']);
  $('publicationControls').innerHTML='<div class="two">'+sel('pubTemplate','Report template',choices,holder.publication?.template||'')+
   sel('pubFormat','PDF format',formats,holder.publication?.format||'scientific')+'</div><p class="small" id="pubHint"></p>';
  function hint(){
   const key=val('pubTemplate');
   $('pubFormat').disabled=!key;
   $('pubHint').textContent=key?templates[key][1]+' Added analyses and manual choices can extend the PDF.':'Choose a template to add findings and select figures automatically.';
  }
  function choose(){
   const template=val('pubTemplate');
   holder.publication=template?{template,format:val('pubFormat')}:null;
   hint();changed()
  }
  hint();change('pubTemplate',choose);change('pubFormat',choose)
 }
 function configurePublication(q){
  const kind=['slide','roi'].includes(q.mode)?q.mode:'cohort';
  publicationControls(kind,val('coMode')||q.mode,q,()=>{if(q.layout)q.reselect=true})
 }
 function setMode(k){mode=k}
 async function open(id,next,stored=null){
  await busy('Checking this section…',async()=>{
   const info=await api({action:'profile_inspect',id}),r=info.review;
   if(M.meta?.id!==id)await sync(await api({action:'state'}),id);
   const selected=r.markers.filter(m=>m.binary);
   const markers=(selected.length?selected:r.markers).map(m=>m.name);
   const initial={mode,markers,focus:markers[0],phenotype:r.phenotypes[0]||'',regions:info.choices.filter(o=>o.selected).map(o=>o.index),qc:r.qc===1,figures:false,preparation:{gates:[]},publication:defaults(mode)};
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
   '<div class="panel pub-form" id="publicationControls"></div>'+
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
  list();regions();read();configurePublication(q);
  for(const el of host.querySelectorAll('input:not([type=file]),select'))if(!el.onchange)el.onchange=read;
  change('profileSection',()=>open(val('profileSection'),next));
  for(const id of ['profileAll','profileNone'])bind(id,()=>{
   r.markers.forEach((_,i)=>{$('pm'+i).checked=id==='profileAll';if(id==='profileNone'&&$('pc'+i))$('pc'+i).value=''});read()
  });
  const run=async()=>{
   if(host.querySelector('input:invalid'))throw Error('Enter valid raw cutoffs.');
   read();
   if(roi&&q.regions.length<2)throw Error('Select at least two regions.');
   if(!canReplaceDraft())return;
   await busy('Generating a descriptive report…',async()=>{
    const {reselect,publication,...settings}=structuredClone(q);
    if(publication)settings.publication={template:publication.template,format:publication.format};
    const req={action:'profile_run',id:info.id,columns:info.columns,fingerprint:info.fingerprint,settings,layout:cleanLayout(q),reselect:!!reselect,...payload()};
    const e=await api(req);e.request=req;done(e)
   })
  };
  bind('profileRun',run);bind('profileBottom',run);bind('profileBack',back);
  bind('profileLoad',()=>$('profileFile').click());
  change('profileFile',async()=>{
   const v=JSON.parse(await $('profileFile').files[0].text());
   if(!['2.0.0','2.1.0','2.2.0','2.3.0','2.4.0','2.5.0'].includes(v.version)||v.kind!==q.mode||v.mode!==q.mode||!Array.isArray(v.regions)||!Array.isArray(v.markers)||!Array.isArray(v.preparation?.gates)||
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
  const ed=editor,rows=ed.rows,original=run.recipe.publication;
  if(!Object.hasOwn(ed,'publication'))ed.publication=original?{template:original.template,format:original.format}:null;
  const findings=run.publication?.findings||[];
  if(!ed.edits)ed.edits=findings.map(({id,text,visible})=>({id,text,visible:visible!==false}));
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
   for(const b of host.querySelectorAll('#coPDF,#coSettings,#coPlates,#coDataZip,#coUpdate,[data-csv]'))b.disabled=true
  }
  function jump(page){
   turn(page);host.querySelector('.co-pager').scrollIntoView({block:'start'})
  }
  function review(){
   if(!findings.length||ed.reselect)return;
   const panel=$('findingReview');
   panel.innerHTML='<h3>Review findings</h3>'+
    '<p class="small">Each draft comes from the indicated CSV data row, counting from 1 after the header. Edits are labeled in the PDF. Keep identifiers out of your text.</p>';
   if(!rows.some(row=>row.key==='findings'&&row.visible)){
    panel.insertAdjacentHTML('beforeend','<p class="small">Enable the findings section below to show these in the PDF.</p>')
   }
   findings.forEach((f,i)=>{
    const edit=ed.edits[i],item=document.createElement('div');
    const section=run.outline.find(r=>r.key===f.section&&r.pages);
    const table=run.tables?.find(t=>t.name===f.source);
    const originalText=f.original??f.text;
    item.className='finding-item';
    item.innerHTML='<div class="bar">'+check('findingShow'+i,[f.feature,f.scope].filter(Boolean).join(' · '),edit.visible)+
     '<div class="row"><small id="findingCount'+i+'"></small>'+btn('findingReset'+i,'Reset','mini flat')+'</div></div>'+
     '<textarea aria-label="Finding '+(i+1)+'" rows="2" id="findingText'+i+'" maxlength="220"></textarea>'+
     '<div class="row"><small>'+esc(f.source)+' · row '+esc(f.row)+'</small>'+
     (table?btn('findingCSV'+i,'Download source CSV','mini flat'):'')+
     (section?btn('findingPage'+i,'View section · p. '+(section.start+1),'mini flat'):'')+'</div>';
    panel.append(item);
    const field=$('findingText'+i);
    function status(){
     const changed=edit.text!==originalText;
     $('findingCount'+i).textContent=(changed?'Edited · ':'')+edit.text.length+'/220';
     $('findingReset'+i).disabled=!changed;
     field.disabled=!edit.visible
    }
    field.value=edit.text;
    field.oninput=()=>{edit.text=field.value;flag();status()};
    change('findingShow'+i,()=>{edit.visible=checked('findingShow'+i);flag();status()});
    bind('findingReset'+i,()=>{edit.text=field.value=originalText;flag();status()});
    if(section)bind('findingPage'+i,()=>jump(section.start));
    if(table)bind('findingCSV'+i,()=>download(table));
    status()
   })
  }
  function draw(open=true){
   const openLabel=findings.length?'Edit outline & findings':'Edit outline';
   editing.innerHTML='<div class="bar"><div class="row">'+btn('outlineEdit',open?'Close outline':openLabel,'mini')+
     (run.publication?'<span class="chip">'+esc(run.publication.title)+'</span>':'')+
     '<span class="small">'+rows.filter(r=>r.visible).length+' sections</span></div><div class="row">'+
     (['cells','slide','roi'].includes(run.recipe.kind)?btn('outlineAdd','+ Add analysis','flat mini'):'')+
     btn('outlineUpdate','Update report','primary')+'</div></div>'+
    '<div id="pendingNotice" class="warning" hidden>Draft changed. Update the report to replace the preview and downloads.</div>'+
    '<div id="outlineRows" '+(open?'':'hidden')+'><div class="pub-form" id="publicationControls"></div>'+
    (ed.reselect?'<div class="tip">Update the report to select figures and regenerate findings. Captions and added analyses stay in place. This resets manual section choices and finding edits.</div>':'')+
    '<div id="findingReview"></div>'+
    '<div class="bar"><h3>Report sections</h3>'+
    (ed.publication?btn('pubAuto',ed.reselect?'Undo automatic selection':'Reselect automatically','mini'):'')+'</div>'+
    '<div id="sectionList" '+(ed.reselect?'hidden':'')+'>'+
    '<p class="small">Uncheck sections to omit them from the PDF. Captions are exported verbatim. Keep identifiers out of them. Core data tables stay in the coded ZIP.</p>'+
    rows.map((b,i)=>'<div class="outline-line"><div>'+check('show'+i,b.title,b.visible)+
     (b.reason?'<small>'+(b.auto?esc(b.reason):'Manual selection')+(b.total>1?' · '+esc(b.pages)+' of '+esc(b.total)+' pages':'')+'</small>':'')+
     (b.auto&&b.pages>0&&b.pages<b.total?btn('expand'+i,'Include all pages','mini flat'):'')+'</div>'+
     '<input id="caption'+i+'" aria-label="Caption for '+esc(b.title)+'" placeholder="Optional caption" maxlength="140" value="'+esc(b.caption)+'">'+
     (b.pages?btn('jump'+i,'p. '+(b.start+1),'mini flat'):'<span></span>')+moves(i,rows.length)+'</div>').join('')+'</div></div>';
   $('outlineUpdate').hidden=!ed.dirty;if(ed.dirty)flag();
   publicationControls(run.recipe.kind, run.recipe.mode,ed,()=>{
    ed.reselect=ed.publication?.template!==original?.template||ed.publication?.format!==original?.format;
    flag();draw()
   },!original);
   if($('pubAuto'))bind('pubAuto',()=>{
    if(ed.reselect)ed.publication=original?{template:original.template,format:original.format}:null;
    ed.reselect=!ed.reselect;flag();draw()
   });
   review();
   bind('outlineEdit',()=>draw(!open));
   if($('outlineAdd'))bind('outlineAdd',()=>{
    modal('Add an analysis','<p>Open a tool, select <b>Add to report</b> beside the result, then return to Report. Added results keep their original cells, filters and cutoffs.</p><div class="stack">'+
    [['Explore','Cell maps, densities and embeddings'],['Populations','Gates, labels and QC'],['Compare','Groups, distributions and patient tests'],['Spatial','Neighborhoods, clusters, LDA and IFM'],['Figures','Custom figures, volcano, forest and bubble plots'],['Data','Advanced analyses and interactions']].map(([k,d])=>btn('go'+k,k+' · '+d)).join('')+'</div>');
    for(const k of ['Explore','Populations','Compare','Spatial','Figures','Data'])call('go'+k,()=>{closeModal();go(k)})
   });
   rows.forEach((b,i)=>{
    change('show'+i,()=>{b.visible=checked('show'+i);b.auto=false;flag();draw()});
    if($('expand'+i))bind('expand'+i,()=>{b.visible=true;b.auto=false;flag();draw()});
    $('caption'+i).oninput=()=>{b.caption=val('caption'+i);flag()};
    if($('jump'+i))bind('jump'+i,()=>jump(b.start))
   });
   bindMoves(editing,rows,()=>{flag();draw()});
   bind('outlineUpdate',async()=>{
    const layout=rows.map(({key,caption,visible,auto})=>({key,caption,visible,auto:!!auto}));
    if(!ed.reselect&&!layout.some(x=>x.visible))throw Error('Select a section to include.');
    if(!ed.reselect&&ed.edits.some(e=>e.visible&&!e.text.trim()))throw Error('Enter a finding, reset its text or uncheck it.');
    await busy('Updating the report…',async()=>{
     const req=run.request?{...run.request,action:'profile_run',layout,...payload()}:
      {action:'report_revise',run:run.id,layout,...payload()};
     req.reselect=!!ed.reselect;
     if(ed.publication){
      req.publication={...ed.publication};
      if(!ed.reselect)req.publication.edits=ed.edits;
      if(run.request)req.settings={...run.request.settings,publication:ed.publication}
     }
     const e=await api(req);
     if(run.request)e.request=req;
     if(run.regionAliases)e.regionAliases=run.regionAliases;
     if(run.holdout)e.holdout=run.holdout;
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
 return {snapshot,reopen,home,selectMode,setMode,open,profile,outline,list,payload,reset,cleanLayout,defaults,configurePublication,canReplaceDraft,
  mode:()=>mode,current:()=>draft,added:()=>items.length,restore:r=>{reset(r.added);mode=r.request?r.recipe.kind:'cohort'}}
})();
