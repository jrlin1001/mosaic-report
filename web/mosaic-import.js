'use strict';

// Files are staged in bounded pieces on the local server. Relative paths serve only
// to group the exports. The server never opens a path supplied by a manifest.
window.mosaicImport = (after = null, raw = false, profile = false, update = null) => {
  const labels={rules:'Gate rules',thresholds:'Gate table',membership:'ROI membership',geometry:'ROI geometry',qc:'QC calls'};
  const report=Boolean(update)||Boolean(after)&&!profile;
  modal(update?'Add a batch to this cohort':raw?'Import single-cell tables':'Import Mosaic Data',
    '<div id="mdCurrent" class="stack">'+(update?
    '<p>Choose the new cell tables, folder or Mosaic Data ZIP. Check the patient links, marker names and duplicates before updating the report.</p>':raw?
    '<p>Choose a combined table or a batch of tables. Use one row per cell and a cell ID unique within each physical section.</p>':
    '<p>Choose a folder, ZIP or files from the same export. Include All cells or Export merged CSV for every section.</p>')+
    '<div class="row">'+btn('mdFolderPick','Choose folder','primary')+btn('mdFilePick','Choose files or ZIP')+'</div>'+
    '<input hidden id="mdFolder" type="file" webkitdirectory multiple><input hidden id="mdFiles" type="file" multiple accept=".zip,.csv,.tsv,.json,.geojson,.xlsx">'+
    '<div class="small">Keep each slide’s exports in its own folder when filenames repeat. A manifest is optional. Cell IDs are matched separately within each section.</div>'+
    '<div id="mdReview" class="stack"></div></div><div class="stack" id="mdUpdate" hidden></div>',true);
  let token=null, units='';
  $('dialog').addEventListener('close',()=>{
    if(token)api({action:'mosaic_cancel',token}).catch(()=>{});
  },{once:true});
  const pick=async el=>{
    const files=Array.from(el.files).filter(f=>/\.(csv|tsv|xlsx|json|geojson|zip)$/i.test(f.name)&&!f.name.startsWith('.'));
    if(!files.length)throw Error('Select the cell tables and their accompanying exports.');
    $('mdReview').replaceChildren();$('problem').hidden=true;
    el.value='';
    await busy('Reading Mosaic Data exports…',async()=>{
      token=(await api({action:'mosaic_begin'})).token;
      for(const [i,f] of files.entries()){
        $('activity').textContent='Reading file '+(i+1)+' of '+files.length;
        const size=6*1024*1024;
        for(let offset=0;offset<Math.max(f.size,1);offset+=size){
          const piece=await rawFile(f.slice(offset,offset+size));
          await api({action:'mosaic_chunk',token,name:f.webkitRelativePath||f.name,data:piece.data,offset});
        }
      }
      if(raw)match(await api({action:'mosaic_headers',token}));
      else review(await api({action:'mosaic_scan',token}));
    });
  };
  for(const id of ['mdFiles','mdFolder']){
    call(id==='mdFiles'?'mdFilePick':'mdFolderPick',()=>$(id).click());
    change(id,()=>pick($(id)));
  }
  function match({headers,mapping}){
    const fields={id_column:'Cell ID',slideName:'Slide',section:'Section / field',patient:'Patient code',
      sample:'Specimen',cohort:'Group',response:'Response',timepoint:'Visit',batch:'Batch',source:'Source',dataset:'Dataset',x:'X position',y:'Y position'};
    const control=k=>sel('mdMap_'+k,fields[k],[['',mapping[k]?'Auto · '+mapping[k]:'Auto / optional'],...headers],'');
    const all=Object.keys(fields);
    $('mdReview').innerHTML='<h3>Match columns</h3>'+
      '<p class="small">Auto reads each file separately. Override a match to use that column in every cell table. Use consistent patient codes across slides. You can fill in missing patient codes next.</p>'+
      '<div class="three">'+all.slice(0,6).map(control).join('')+'</div>'+
      '<details><summary>Visits, response, source and coordinates</summary><div class="three">'+all.slice(6).map(control).join('')+
      sel('mdUnitsAll','Coordinate units',[['','From files or uncalibrated pixels'],['um','Micrometers'],['px','Pixels']],'')+
      '</div><p class="small">Response takes priority over group. For multiple fields per slide, map section or field above so neighborhoods remain separate.</p></details>'+
      '<div class="row right">'+btn('mdScan','Review sections','primary')+'</div>';
    call('mdScan',async()=>{
      const overrides=Object.fromEntries(all.map(k=>[k,val('mdMap_'+k)]).filter(([,v])=>v));
      units=val('mdUnitsAll');
      $('problem').hidden=true;
      await busy('Linking sections to patients…',async()=>review(await api({action:'mosaic_scan',token,mapping:overrides})));
    });
  }
  function review(plan){
    const list=plan.rows,keys=Object.keys(labels).filter(k=>plan.choices[k].length);
    const detail=(r,i)=>{
      const v=r.meta;
      return '<div class="md-row">'+
        '<div class="md-file"><b>'+(i+1)+'</b> '+esc(r.file)+'</div>'+
        '<div class="four">'+input('mdSlide'+i,'Slide',v.slideName)+input('mdSection'+i,'Section',v.section)+
        input('mdPatient'+i,'Patient code',v.patient||'')+input('mdGroup'+i,'Group or response',v.response||v.cohort||'')+'</div>'+
        '<details class="md-settings"><summary>Section details'+(keys.length?' · '+keys.filter(k=>r[k]).map(k=>labels[k]).join(', '):'')+'</summary>'+
        '<div class="three">'+input('mdSample'+i,'Specimen',v.sample||'')+input('mdVisit'+i,'Visit',v.timepoint||'')+input('mdBatch'+i,'Batch',v.batch||'')+
        sel('mdUnits'+i,'Coordinate units',[['px','Pixels'],['um','Micrometers']],units||v.units||'px')+input('mdScale'+i,'µm per pixel',v.um_per_unit||'','number','min="0" step="any"')+
        (update?'':sel('mdRole'+i,'LDA role',[['train','Train and apply'],['apply','Apply only']],v.role||'train'))+
        keys.map(k=>sel('md'+k+i,labels[k],[['','None'],...plan.choices[k]],r[k])).join('')+
        (plan.choices.thresholds.length?'<div id="mdGateRow'+i+'"></div>':'')+'</div></details></div>';
    };
    $('mdReview').innerHTML='<div class="tip"><b>'+list.length+' section'+(list.length===1?'':'s')+'</b> · Review file assignments below. '+(profile?'Choose a physical section after importing. Patient codes are optional.':'Reuse the same patient code for repeated specimens. Blank groups allow descriptive reports.')+'</div>'+
      (plan.ignored.length?'<details><summary>'+plan.ignored.length+' files outside the import</summary><div class="small">'+plan.ignored.map(esc).join('<br>')+'</div></details>':'')+
      (keys.includes('thresholds')?sel('mdCutoffs','Apply recorded cutoffs using',[['cycif','CyCIF · greater than exp(cutoff)'],['ln','Natural log · at least exp(cutoff)'],['raw','Raw · at least cutoff']],'cycif')+
      '<div class="small">Gate tables do not store comparison operators. Check the scale. Existing calls and JSON rules must agree.</div>':'')+
      '<div class="md-sections">'+list.map(detail).join('')+'</div>'+
      '<div id="mdLoose" class="warning" hidden></div>'+
      (!profile&&list.some(r=>!r.meta.patient)?check('mdBySlide','Use slide IDs for missing patient codes. I confirm one distinct patient per slide.',false):'')+
      '<details '+(raw&&M.sections.some(m=>!m.demo)?'open':'')+'><summary>Batch settings</summary><div class="two">'+input('mdCal','µm per pixel for uncalibrated sections','','number','min="0" step="any"')+
      (update?'':check('mdReplace','Replace cell workspace',M.sections.every(m=>m.demo)))+'</div></details>'+
      '<div class="row right">'+(raw?btn('mdRemap','Change mapping','flat'):'')+btn('mdImport',update?'Review update':after?'Import and continue':'Import sections','primary')+'</div>';
    if(raw)call('mdRemap',async()=>match(await api({action:'mosaic_headers',token})));
    const assignments=()=>{
      const used=new Set(list.flatMap((r,i)=>keys.map(k=>val('md'+k+i))));
      const left=keys.flatMap(k=>plan.choices[k].filter(v=>!used.has(v)));
      $('mdLoose').hidden=!left.length;
      $('mdLoose').innerHTML=left.length?'Check the files under Section details.<br>'+left.map(esc).join('<br>')+check('mdSkip','Skip these unmatched files',false):'';
    };
    list.forEach((r,i)=>{
      const setGate=()=>{
        const names=plan.slides[val('mdthresholds'+i)]||[];
        const selected=r.meta.gate_slide||val('mdSlide'+i);
        $('mdGateRow'+i).innerHTML=names.length?sel('mdGate'+i,'Gate table slide',[['','Match slide name'],...names],selected):'';
      };
      if(keys.includes('thresholds'))setGate();
      keys.forEach(k=>change('md'+k+i,()=>{if(k==='thresholds')setGate();assignments()}));
    });
    assignments();
    if(!$('mdLoose').hidden)document.querySelectorAll('.md-settings').forEach(el=>el.open=true);
    call('mdImport',async()=>{
      const replace=checked('mdReplace');
      if(replace&&M.sections.some(s=>!s.demo)&&!confirm('Replace the current cell workspace? Export unsaved changes first.'))return;
      const rows=list.map((row,i)=>({
        meta:{slideName:val('mdSlide'+i),section:val('mdSection'+i),patient:val('mdPatient'+i),
          response:row.meta.response?val('mdGroup'+i):'',cohort:row.meta.response?row.meta.cohort||'':val('mdGroup'+i),sample:val('mdSample'+i),timepoint:val('mdVisit'+i),
          batch:val('mdBatch'+i),units:val('mdUnits'+i),um_per_unit:val('mdScale'+i),role:update?'apply':val('mdRole'+i),gate_slide:val('mdGate'+i)||val('mdSlide'+i)},
        ...Object.fromEntries(keys.map(k=>[k,val('md'+k+i)]))
      }));
      $('problem').hidden=true;
      await busy('Matching cells and checking gating, regions and QC…',async()=>{
        const request={token,rows,scale:val('mdCutoffs')||'cycif',report,
            replace,slide_patient:checked('mdBySlide'),allow_unused:checked('mdSkip'),scale_um:val('mdCal')};
        if(update)return window.reviewUpdate(request,update,()=>{token=null});
        const state=await api({action:'mosaic_load',...request});
        token=null;
        if(replace){panels=[];lastRun=null}
        await sync(state,state.active,true);
      });
      if(after)await after();
    });
  }
};
