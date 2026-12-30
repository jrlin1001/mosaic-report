'use strict';

// The upload is only a proposal until the user approves the preview. Alias
// edits invalidate that preview and require another server-side check.
window.reviewUpdate=async(payload,update,complete)=>{
 let staged=null,dirty=false;
 const before=$('mdCurrent'),box=$('mdUpdate'),dialog=$('dialog');
 const dispose=()=>{
  const token=staged?.token;
  staged=null;
  if(token)api({action:'update_cancel',token}).catch(()=>{})
 };
 const previous=r=>[r.slide,r.section,r.sample,r.timepoint,r.batch].filter(Boolean).map(esc).join(' · ');
 function sections(items){
  return '<details><summary>Review patient and specimen matches · '+items.length+' incoming sections</summary>'+
   '<div class="tablebox"><table aria-label="Patient and specimen matches"><thead><tr>'+
   '<th>Status</th><th>Patient</th><th>New slide · section · specimen · visit · batch</th><th>Already loaded</th></tr></thead><tbody>'+
   items.map(r=>'<tr><td>'+esc(r.status)+'</td><td>'+esc(r.patient)+'</td><td>'+previous(r)+'</td><td>'+
    ((r.previous||[]).map(previous).join('<br>')||'—')+'</td></tr>').join('')+
   '</tbody></table></div><p class="small">These labels stay local. Use Back to files to correct the patient, specimen or slide assignment.</p></details>'
 }
 async function review(aliases={}){
  $('problem').hidden=true;
  const reply=await api({...payload,action:'update_preview',run:update.run.id,aliases});
  if(!dialog.open){
   if(reply.token)await api({action:'update_cancel',token:reply.token}).catch(()=>{});
   return
  }
  staged=reply;dirty=false;
  before.hidden=true;box.hidden=false;
  const p=staged,requiresConfirm=!!(p.overlap_patients||p.overlap_samples);
  const markers=p.markers||[], regions=p.regional||[];
  const local=update.run.regionAliases||{};
  const details=[
   ['New patients',p.new_patients],['New specimens',p.new_samples],['Returning patients',p.overlap_patients],
   ['Existing specimens',p.overlap_samples],['Exact duplicates skipped',p.skipped]
  ];
  const messages=(list,css)=>list?.length?'<div class="'+css+'">'+list.map(esc).join('<br>')+'</div>':'';
  box.innerHTML='<div class="bar"><h3>Review the batch</h3><a class="small" href="tutorial#update" target="_blank" rel="noopener">Update guide ↗</a></div>'+
   '<div class="co-picks">'+details.map(([key,value])=>'<div><b>'+fmt(value)+'</b> '+key+'</div>').join('')+'</div>'+
   messages(p.errors,'warning')+messages(p.warnings,'tip')+sections(p.rows||[])+
   '<div class="small">Using run '+esc(update.run.id)+' · '+fmt(p.gates)+' saved gates'+
   ((p.frozen||[]).length?' · '+p.frozen.map(esc).join(' · '):'')+'. Existing reports remain available under Session runs.</div>'+
   (markers.length?'<section class="stack"><h3>Match marker names</h3><div class="small">Map equivalent measurements only. Leave a name unchanged for a new marker.</div>'+
    '<div class="two md-aliases">'+markers.map((m,i)=>sel('upAlias'+i,m.source,[['','Keep incoming name'],...p.targets],m.target||'')).join('')+'</div>'+
    '<div class="row">'+btn('upRefresh','Review mappings')+'<span id="upDirty" class="small" role="status" hidden>Check these changes before updating.</span></div></section>':'')+
   (regions.length?'<section class="stack"><h3>New region labels</h3><div class="two">'+
    regions.map((r,i)=>sel('upRegion'+i,r.label,[['','Exclude'],...p.categories.map(k=>[k,local[k]?k+' · '+local[k]:k])],r.category||'')).join('')+'</div></section>':'')+
   (requiresConfirm?check('upConfirm','I reviewed repeated patient and specimen codes and confirm these links.',false):'')+
   '<div class="row right">'+btn('upBack','Back to files','flat')+btn('upApply','Append and update report','primary')+'</div>';
  function validity(){
   $('upApply').disabled=dirty||p.errors?.length>0||!p.token||(requiresConfirm&&!checked('upConfirm'));
   if($('upDirty'))$('upDirty').hidden=!dirty
  }
  validity();
  if(requiresConfirm)change('upConfirm',validity);
  markers.forEach((_,i)=>change('upAlias'+i,()=>{dirty=true;validity()}));
  if(markers.length)call('upRefresh',()=>busy('Checking the updated marker assignments…',()=>review(
   Object.fromEntries(markers.map((m,i)=>[m.source,val('upAlias'+i)]))
  )));
  call('upBack',()=>{
   dispose();dialog.removeEventListener('close',dispose);
   box.replaceChildren();box.hidden=true;before.hidden=false;
   $('problem').hidden=true;dialog.scrollTop=0
  });
  call('upApply',()=>busy('Checking prior measurements and generating the updated report…',async()=>{
   if($('upApply').disabled||dirty)return;
   $('problem').hidden=true;
   const result=await api({action:'update_apply',token:p.token,confirm_repeats:checked('upConfirm'),
    regions:Object.fromEntries(regions.map((r,i)=>[r.code,val('upRegion'+i)]))});
   staged=null;dialog.removeEventListener('close',dispose);complete();
   await update.done(result)
  }));
  dialog.scrollTop=0
 }
 await review();
 if(staged)dialog.addEventListener('close',dispose,{once:true})
};
