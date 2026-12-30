'use strict';

// The same four stages appear on the start page and with live pre-filter counts.
window.cellPath = s => {
 const pictures=[
  '<g fill="currentColor" stroke="none">'+[[5,8],[15,5],[19,15],[8,18],[29,8],[27,24],[4,28],[16,28]].map(([x,y])=>'<circle cx="'+x+'" cy="'+y+'" r="2.7"/>').join('')+'</g>',
  '<path d="M2 11l15-8 15 8-15 8z M2 17l15 8 15-8 M2 23l15 8 15-8"/>',
  '<circle cx="18" cy="10" r="5"/><path d="M8 30v-3a10 10 0 0120 0v3 M9 8a4 4 0 000 8 M27 8a4 4 0 010 8 M2 27q0-7 6-7 M34 27q0-7-6-7"/>',
  '<path d="M4 3v27h29 M12 10v12 M9 16h6 M21 6v11 M18 11h6 M30 13v14 M27 21h6"/>'
 ];
 const steps=s?[[fmt(s.cells)+' cells','Before filtering'],[fmt(s.sections)+' sections',fmt(s.slides)+' slides'],
   [fmt(s.patients)+' patients',fmt(s.review.repeats)+' with repeats'],[fmt(s.review.groups.length)+' groups',fmt(s.review.paired)+' with ≥2 visits']]:
  [['Cells','Import measurements'],['Sections','Check QC and regions'],['Patients','Combine repeats'],['Cohort','Compare and export']];
 return '<ol class="cell-path">'+steps.map(([name,note],i)=>'<li><svg aria-hidden="true" viewBox="0 0 36 34" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'+pictures[i]+'</svg><div><b>'+name+'</b><small>'+note+'</small></div></li>').join('')+'</ol>';
};

window.cellPreparation = (host,s,q,bind,advance) => {
 const review=s.review, rules=q.preparation?.gates||[];
 const items=review.markers, include=new Set(q.markers);
 const groups=review.groups.map(g=>'<span><b>'+esc(g.label)+'</b> · '+fmt(g.patients)+' patients · '+fmt(g.sections)+' sections · '+fmt(g.cells)+' cells</span>').join('');
 const options=s.mosaic.rois?.length?s.mosaic.rois.map(r=>[r.value,r.label]):review.rois;
 function row(item,i){
  const name=item.name, gate=rules.find(g=>g.marker===name);
  const fixed=item.binary||s.fields.some(f=>f.toLowerCase()===(name+'p').toLowerCase());
  return '<tr><td>'+check('pick'+i,name,include.has(name))+'</td><td>'+(item.binary?'% positive':'Mean')+'</td><td>'+fmt(item.measured)+' · '+fmt(item.complete)+'/'+fmt(s.sections)+'</td><td>'+
   (fixed?'<span class="small">'+(item.binary?'Existing call':'Gate already supplied')+'</span>':
    '<div class="prep-cut"><select id="op'+i+'" aria-label="'+esc(name)+' comparison">'+opt([['>=','≥'],['>','>']],gate?.op||'>=')+'</select>'+
    '<input id="cut'+i+'" data-marker="'+esc(name)+'" aria-label="'+esc(name)+' raw cutoff" placeholder="Optional" type="number" step="any" value="'+esc(gate?.threshold)+'"></div>')+'</td></tr>';
 }
 host.innerHTML='<div class="bar">'+title('Prepare cells','Check the patient links and choose what to measure.')+
   btn('coContinue','Compare patients →','primary')+'</div>'+cellPath(s)+
   (s.simulation&&!s.mosaic?.sections?'<div class="tip"><b>Simulated study</b> · The example uses a cutoff of 500 on six simulated channels. CD8a is also measured as a mean. Slide 1 and slide 2 belong to one patient.</div>':'')+
   '<div class="panel stack">'+(groups?'<div class="co-picks">'+groups+'</div>':'<p>No groups supplied. Use descriptive summaries or paired visits.</p>')+
   '<div class="two"><div>'+(review.qc?check('prepQC','Require QC_Pass = 1',q.qc)+'<p class="small">'+fmt(review.passed)+' of '+fmt(review.assessed)+' assessed cells pass QC.</p>':'<span class="small">No complete QC flags. All cells enter the analysis.</span>')+
   '</div>'+(options.length?sel('prepROI','Main report ROI',[['','Whole tissue only'],...options],q.roi):'<span class="small">No ROI supplied. Analysis covers whole sections.</span>')+'</div>'+
   (s.regional?.options?.length?'<p class="small">To compare corresponding regions across slides, select Compare patients and enable Compare regions across slides.</p>':'')+
   (review.warnings.length?'<div class="warning">'+review.warnings.map(esc).join(' ')+'</div>':'')+
   '<details><summary>Check patient assignments locally</summary><div class="tablebox"><table><thead><tr><th>Slide</th><th>Section</th><th>Patient</th><th>Specimen</th><th>Group</th><th>Visit</th></tr></thead><tbody>'+
   M.sections.map(m=>'<tr>'+[m.slideName,m.section,m.patient,m.sample,m.response||m.cohort,m.timepoint].map(v=>'<td>'+esc(v||'—')+'</td>').join('')+'</tr>').join('')+
   '</tbody></table></div><p class="small">To correct a link or add QC calls, edit the section in Data and select Prepare report.</p>'+btn('prepEdit','Open Data','flat')+'</details></div>'+
   '<div class="panel stack"><div class="bar"><h2>Measurements</h2><div class="row">'+btn('prepAll','Select all','mini')+btn('prepNone','Clear selection','mini')+'</div></div>'+
   '<p class="small">Check a marker to include its mean or existing positive fraction. Enter a raw cutoff to add a positive fraction independently. Leave cutoffs blank to skip gating. Only this report uses these cutoffs.</p>'+
   (items.length?'<div class="tablebox"><table><thead><tr><th>Include</th><th>Statistic</th><th>Cells · complete sections</th><th>Add % positive</th></tr></thead><tbody>'+items.map(row).join('')+'</tbody></table></div>':
   '<p>No marker columns were recognized. Review your mapping or enter other numeric fields in the next step.</p>')+
   '<div class="small" id="prepSummary" aria-live="polite"></div></div>'+
   '<details class="panel"><summary>Optional modules and requirements</summary><div class="stack"><p>Spatial LDA uses gates or counts. '+fmt(review.calibrated)+' of '+fmt(s.sections)+' sections have calibrated coordinates. Cell interactions also need phenotypes ('+review.graph+' sections ready).</p>'+
   '<p>IFM prototypes require tumor center and invasive margin labels plus binary gates. With the imported gates and default labels, '+fmt(review.ifm1.sections)+' sections support IFM1 and '+fmt(review.ifm2.sections)+' support IFM2. You can assign new gates in the next step.</p></div></details>'+
   '<div class="row right">'+btn('prepNext','Compare patients →','primary')+'</div>';
 const selected=()=>items.filter((_,i)=>checked('pick'+i)).map(r=>r.name);
 function update(){
  const n=items.filter((_,i)=>val('cut'+i)!=='').length;
  $('prepSummary').textContent=selected().length+' measurements selected · '+n+' added gates';
 }
 host.oninput=update;update();
 for(const id of ['prepAll','prepNone'])bind(id,()=>{
  items.forEach((_,i)=>{$('pick'+i).checked=id==='prepAll';if(id==='prepNone'&&$('cut'+i))$('cut'+i).value=''});update()
 });
 bind('prepEdit',()=>go('Data'));
 return (saveOnly=false)=>{
  const gates=[];
  items.forEach(({name},i)=>{
   const cut=$('cut'+i);
   if(!cut)return;
   if(!cut.validity.valid)throw Error('Enter a valid cutoff for '+name+'.');
   if(cut.value!=='')gates.push({marker:name,threshold:num('cut'+i),op:val('op'+i)});
  });
  const added=gates.map(r=>r.marker+'p'), picked=selected(), roi=val('prepROI');
  const old=rules.map(g=>g.marker+'p');
  const keep=q.markers.filter(k=>!old.includes(k)&&!items.some(m=>m.name===k));
  const markers=[...new Set([...picked,...keep,...added])];
  const vocabulary=markers.filter(k=>added.includes(k)||review.gates.includes(k));
  if(roi!==q.roi||!roi)q.scopes=roi?['Whole','InsideROI','OutsideROI']:['Whole'];
  if(!q.lda||!q.lda_markers.length||gates.some(g=>!old.includes(g.marker+'p'))||old.some(k=>!added.includes(k)))q.lda_markers=vocabulary;
  Object.assign(q,{markers,roi,qc:checked('prepQC'),preparation:{gates}});
  if(!saveOnly)advance()
 };
};

window.showPatientTrace = (host,r) => {
 const box=document.createElement('details');
 box.className='panel co-trace';
 box.innerHTML='<summary>Trace a result from sections to patients</summary><div class="stack small">Loading coded results…</div>';
 host.querySelector('.co-view').before(box);
 const view=box.lastElementChild;
 let serial=0;
 async function load(index,offset=0){
  const current=++serial;
  try{
   const t=await api({action:'cohort_trace',run:r.id,index,offset});
   if(current!==serial||!box.isConnected)return;
   if(!t.choices.length){box.remove();return}
   const show=n=>n==null?'—':Number(n).toLocaleString('en-US',{maximumFractionDigits:3})+(t.units==='percent'?'%':'');
   const repeat=t.repeat==='weighted'?'Weighted by eligible cells':'Equal weights within each patient';
   const part=p=>esc(t.level==='specimen'?p.sample:p.slide+' / '+p.section)+' · '+(p.numerator!=null?fmt(p.numerator)+' / '+fmt(p.denominator)+' = ':'')+show(p.value);
   const chosen=t.choices.map((c,i)=>[i,c.feature+' · '+c.scope+' · '+c.set]);
   const end=t.offset+t.patients.length;
   view.innerHTML=sel('traceChoice','Measurement · region · analysis set',chosen,t.index)+
    '<div class="co-picks">'+t.groups.map(g=>'<span><b>'+esc(g.group)+' · '+show(g.mean)+'</b> · '+fmt(g.n)+' patients</span>').join('')+'</div>'+
    '<p class="small">'+repeat+'. Only eligible patients appear below. Each patient contributes once per arm.</p>'+
    '<div class="tablebox"><table><thead><tr><th>Patient</th><th>'+(t.mode==='paired'?'Visit':'Group')+'</th><th>'+(t.level==='specimen'?'Specimen':'Slide / section')+' · value</th><th>Patient value</th></tr></thead><tbody>'+
    t.patients.map(p=>'<tr><td>'+esc(p.patient)+'</td><td>'+esc(p.group)+'</td><td>'+p.parts.map(part).join('<br>')+'</td><td><b>'+show(p.value)+'</b></td></tr>').join('')+'</tbody></table></div>'+
    '<div class="row">'+btn('traceBack','Previous','mini')+'<span>'+(t.offset+1)+'–'+end+' of '+t.total+' rows</span>'+btn('traceMore','Next','mini')+'</div>';
   change('traceChoice',()=>load(num('traceChoice')));
   $('traceBack').disabled=!t.offset;$('traceMore').disabled=end>=t.total;
   call('traceBack',()=>load(t.index,t.offset-t.limit));call('traceMore',()=>load(t.index,end));
  }catch(e){if(current===serial)view.textContent=e.message}
 }
 box.ontoggle=()=>{if(box.open&&!serial)load()};
};
