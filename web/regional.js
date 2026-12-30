'use strict';

// Only neutral ROI and section codes enter the recipe. Source labels and any
// local names for custom categories stay in the editor and private project.
window.regionEditor=(host,study,q)=>{
 const info=study.regional;
 if(!info?.options?.length){
  host.innerHTML=(q.regional?check('coRegional','Compare regions across slides',true):'')+
   '<p class="small">To compare equivalent regions across slides, import ROI memberships or compartment labels with the cell tables.</p>';
  return saveOnly=>{
   if(!checked('coRegional'))return null;
   if(!saveOnly)throw Error('Inspect the loaded cells again or turn off Compare regions across slides.');
   return q.regional
  }
 }
 const {options,categories,sections}=info;
 const saved=q.regional||q.regionalDraft;
 const global=new Map(),overrides=new Map(),known=new Map(sections.map(s=>[s.code,s]));
 const defaults=options.map(o=>({code:o.code,category:o.category||''}));
 const byCode=new Map(options.map(o=>[o.code,o])),byIndex=new Map(sections.map(s=>[s.index,s]));
 const aliases={...q.regionAliases};
 let mismatched=false;
 for(const row of saved?.mappings||defaults){
  const o=byCode.get(row.code),s=known.get(row.section);
  if(!o||(row.category&&!categories.includes(row.category))||(row.section&&!o.sections.includes(s?.index))){
   mismatched=true;continue
  }
  if(row.section){
   if(!overrides.has(row.section))overrides.set(row.section,new Map());
   overrides.get(row.section).set(row.code,row.category||'')
  }else global.set(row.code,row.category||'')
 }
 const needsReview=q.reviewRegions||mismatched;
 host.innerHTML='<div class="bar">'+check('coRegional','Compare regions across slides',!!q.regional)+
  '<a class="small" target="_blank" rel="noopener" href="tutorial#regions">Regional guide ↗</a></div>'+
  '<div class="stack" id="regionalFields" hidden>'+
  '<p class="small">Match equivalent regions across sections. Choose at least two categories. These extra pages compare each category with whole tissue, using the same QC and patient settings as the main report.</p>'+
  '<div class="two">'+sel('rgSection','Apply mappings to',[['','All sections'],...sections.map(s=>[s.code,s.label])],'')+
   sel('rgFocus','Marker for paired plots and heatmaps',[],'')+'</div>'+
  '<div class="tablebox rg-mapping"><table aria-label="Map ROIs to equivalent regions"><thead><tr><th>Source region</th><th>Sections</th><th>Report category</th></tr></thead><tbody id="rgMap"></tbody></table></div>'+
  '<div id="rgStatus" class="small" role="status"></div><div id="rgAliases" class="two" hidden></div>'+
  '<div id="rgExceptions"></div>'+
  '<p class="small">ROIs in one category are combined. Overlap between categories can include a cell in both. Missing regions are excluded from the corresponding comparison. Each patient contributes once per arm.</p>'+
  (needsReview?'<div class="warning">'+(mismatched?'Some mappings could not be restored. ':'')+'ROI codes can differ between projects. Check every assignment before running.'+
    check('rgConfirm','I reviewed the region mappings for these sections.',false)+'</div>':'')+'</div>';
 const name=k=>k&&aliases[k]?k+' · '+aliases[k]:k;
 function focus(preferred){
  const fields=val('coMarkers').split(',').map(t=>t.trim()).filter(Boolean);
  if(checked('coLDA')){
   for(let i=1;i<=Math.min(64,num('coTopics'));i++)fields.push('Topic '+i)
  }
  const selected=fields.includes(preferred)?preferred:'';
  $('rgFocus').innerHTML=opt([['','First available measurement'],...new Set(fields)],selected)
 }
 function status(){
  const coverage=new Map();
  for(const o of options)for(const i of o.sections){
   const s=byIndex.get(i);
   const c=overrides.get(s.code)?.get(o.code)??global.get(o.code);
   if(!c)continue;
   if(!coverage.has(c))coverage.set(c,new Set());
   coverage.get(c).add(s.code)
  }
  const used=categories.filter(k=>coverage.has(k));
  const notes=used.map(k=>k+' · '+coverage.get(k).size+'/'+sections.length);
  $('rgStatus').textContent=used.length<2?'Select at least two categories with data.':'Sections before filtering · '+notes.join('   ·   ');
  const custom=used.filter(k=>k.startsWith('Custom '));
  $('rgAliases').hidden=!custom.length;
  $('rgAliases').innerHTML=custom.map((k,i)=>input('rgAlias'+i,k+' · local name only',aliases[k]||'','text','maxlength="64"')).join('');
  custom.forEach((k,i)=>$('rgAlias'+i).oninput=()=>{aliases[k]=val('rgAlias'+i).trim()});
  const exceptions=[];
  for(const [sid,table] of overrides)for(const [code,category] of table)
   exceptions.push(esc(known.get(sid).label)+' · '+esc(byCode.get(code).label)+' → '+esc(category||'Exclude'));
  $('rgExceptions').innerHTML=exceptions.length?'<details><summary>'+exceptions.length+' section-specific assignments</summary><p class="small">'+exceptions.join('<br>')+'</p></details>':'';
  return used
 }
 function table(){
  const section=known.get(val('rgSection'));
  const visible=options.filter(o=>!section||o.sections.includes(section.index));
  const assignments=overrides.get(section?.code);
  $('rgMap').innerHTML=visible.map((o,i)=>{
   const choices=[['','Exclude'],...categories.map(k=>[k,name(k)])];
   if(section)choices.unshift(['*','Use all sections · '+(name(global.get(o.code))||'Exclude')]);
   const selected=section?(assignments?.get(o.code)??'*'):global.get(o.code)||'';
   return '<tr><td>'+esc(o.label)+' <small>· '+esc(o.code)+'</small></td><td>'+o.sections.length+' / '+sections.length+'</td><td>'+
    '<select id="rgCategory'+i+'" aria-label="Category for '+esc(o.label)+'">'+opt(choices,selected)+'</select></td></tr>'
  }).join('')||'<tr><td colspan="3">No eligible region labels in this section.</td></tr>';
  visible.forEach((o,i)=>change('rgCategory'+i,()=>{
   const v=val('rgCategory'+i);
   if(!section)global.set(o.code,v);
   else{
    if(!overrides.has(section.code))overrides.set(section.code,new Map());
    const local=overrides.get(section.code);
    if(v==='*')local.delete(o.code);else local.set(o.code,v)
   }
   status()
  }));
  status()
 }
 const toggle=()=>{$('regionalFields').hidden=!checked('coRegional')};
 toggle();focus(saved?.focus);table();
 change('coRegional',toggle);change('rgSection',table);
 for(const id of ['coMarkers','coTopics','coLDA'])$(id).addEventListener('change',()=>focus(val('rgFocus')));
 return saveOnly=>{
  const enabled=checked('coRegional'),mappings=[];
  for(const o of options)mappings.push({code:o.code,category:global.get(o.code)||''});
  for(const [section,table] of overrides)
   for(const [code,category] of table)mappings.push({section,code,category});
  const chosen=status();
  q.reviewRegions=needsReview&&!checked('rgConfirm');
  q.regionAliases=Object.fromEntries(chosen.filter(k=>k.startsWith('Custom ')&&aliases[k]).map(k=>[k,aliases[k]]));
  q.regionalDraft={mappings,focus:val('rgFocus')};
  if(!saveOnly&&enabled){
   if(chosen.length<2)throw Error('Choose at least two report categories under Compare regions across slides.');
   if(q.reviewRegions)throw Error('Review and confirm the region mappings for this cohort.')
  }
  return enabled?q.regionalDraft:null
 }
};
