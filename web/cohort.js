'use strict';
// Keep editable report state in the tab until the user saves a local project.
(() => {
 const stepNames=['Import','Prepare cells','Compare patients','Report & tables'];
 const types={slide:'Single slide',roi:'Compare ROIs',demo:'Synthetic study',summary:'Slide summaries',cells:'Cell workspace'};
 const families={gate:'Single gates',double:'Co-expression',mean:'Means',topic:'Spatial LDA',ifm:'IFM scores',pair:'Directional scores',graph:'Graph interactions'};
 const scopes={Whole:'Whole tissue',InsideROI:'Inside ROI',OutsideROI:'Outside ROI'};
 const initialState=()=>({step:0,study:null,cfg:{},token:null,history:[],selected:null,prior:'',page:0,model:null,holdout:null,files:[]});
 const state=initialState();
 let readRegions=null;
 const run=()=>state.history.find(r=>r.id===state.selected);
 const modelKeys=['CD3','CD8','SMA','CD45','PD-L1','CD4'];
 const labels=k=>state.study.labels[k].map(({value,label})=>[value,value===label?value:label+' · '+value]);
 const prefix={group:'Group',timepoint:'Visit'};
 const checkedValues=name=>Array.from(document.querySelectorAll('[data-choose="'+name+'"]:checked')).map(e=>e.value);
 const picks=(name,items,values)=>'<div class="co-picks">'+items.map(([k,label])=>
     '<label class="check"><input type="checkbox" data-choose="'+name+'" value="'+esc(k)+'" '+(values.includes(k)?'checked':'')+'>'+esc(label)+'</label>').join('')+'</div>';
 const file=(id,label,accept)=>input(id,label,'','file','accept="'+accept+'"');
 const group=(k,t,html,open)=>'<details class="co-options" '+(open?'open':'')+'><summary>'+esc(t)+'</summary><div class="stack" id="'+k+'">'+html+'</div></details>';
 function goStep(i){
  state.step=i;render();$('workspace').scrollTop=0;
 }
 function fail(e){
  const block=$('coError');
  if(!block)return error(e);
  block.textContent=e.message||String(e);block.hidden=false;block.scrollIntoView({block:'nearest'})
 }
 const bind=(key,fn)=>call(key,async()=>{try{await fn()}catch(e){fail(e)}});
 function setup(study){
  const {kind,fields,gates,copies}=study, syn=kind==='demo';
  const keys=k=>study.labels[k].map(v=>v.value);
  const groups=keys('group'),times=keys('timepoint');
  const modes=groups.length>1?'groups':times.length>1?'paired':'descriptive';
  const values=modes==='paired'?times:groups;
  const first=items=>items.find(v=>fields.includes(v))||'';
  studio.setMode('cohort');state.study=study;state.holdout=null;state.token=null;state.model=null;state.prior='';
  state.cfg={mode:copies?'descriptive':modes,a:values.includes('R')?'R':values[0],b:values.includes('NR')?'NR':values[1],
   timepoint:'',repeat:'equal',min_cells:1,primary:'',sensitivity:false,
   scopes:kind==='summary'?study.regions:Object.keys(scopes),families:Object.keys(families),
   markers:study.mosaic?.sections?gates:gates.slice(0,32),
   roi:study.mosaic?.rois?.[0]?.value||first(['ROI','ROI_ID']),qc:study.mosaic?.qc===study.sections,graph:syn,
   phenotype:first(['Phenotype','Cluster','phenotype']),distance:30,permutations:99,
   lda:syn,topics:syn?4:16,window:syn?100:200,lda_markers:copies?fields.filter(c=>/^Group\d+$/.test(c)):gates.filter(k=>!study.joint_gates?.includes(k)),
   ifm:syn,ifm_config:{model:'both',regions:'column',column:first(['IFM_Region','CT_IM','Compartment','Region']),ct:'1',im:'2',method:'median',markers:{}},
   volcano:false,figures:false,publication:studio.defaults('cohort')};
  if(state.cfg.a===state.cfg.b)state.cfg.b=values.find(x=>x!==state.cfg.a);
 }
 async function inspect(kind,files=[],prepare=false,{rawExample=false}={}){
  await busy('Checking the cohort and matching tissue regions…',async()=>{
   setup(await api({action:'cohort_inspect',kind,files}));
   const s=state.study,q=state.cfg;
   if(s.review){
    const picked=s.review.markers.filter(m=>m.binary);
    if(!q.markers.length)q.markers=(picked.length?picked:s.review.markers).slice(0,32).map(m=>m.name);
    if(!q.lda_markers.length)q.lda_markers=s.review.gates.slice();
    q.qc=s.review.qc===s.sections;
    if(!q.roi)q.scopes=['Whole'];
    // The guided table and ordinary CSVs share the same batch importer.
    // Apply example thresholds only when the user chose Try raw example.
    if(rawExample&&s.simulation){
     s.rawExample=true;
     q.markers=['CD8a'];
     q.preparation={gates:s.review.markers.filter(m=>['CD3e','CD8a','CD4','PD_L1','SMA','CD45'].includes(m.name)&&!s.fields.includes(m.name+'p')).map(m=>({marker:m.name,op:'>=',threshold:500}))};
     q.topics=4;q.window=80;
    }
   }
   goStep(prepare?1:2)
  })
 }
 function cohort(host){
  host.innerHTML=studio.home()+'<div id="coExtras" class="stack">'+
   '<div class="panel stack co-import"><div class="bar"><div><h2>Import slide summaries</h2><div class="small">Choose a coded study ZIP, regional CSVs or a portable MAT summary.</div></div>'+btn('coPick','Choose files')+'</div>'+
   '<input hidden type="file" id="coFiles" multiple accept=".csv,.mat,.zip"><div id="coFileList"></div>'+
   group('coFormat','Which files can I use?',
   '<p class="small">Choose the original coded study ZIP, or use Whole.csv, InsideROI.csv and OutsideROI.csv or assign a scope to each CSV. Include slideName, patient_id, GroupCount, Response and mean_&lt;gate&gt;p or mean_topicN. A scope column overrides the file role. Use source, batch and timepoint to split the analysis. A matching Cohort.mat can add directional scores. Convert v7.3 workspaces to portable summaries first.</p>',false)+'</div>'+
   '<div class="panel co-demo stack"><h2>Other cohort examples</h2><p class="small">Use the editable raw example or start with prepared immune scores and spatial topics.</p>'+
   '<div class="row">'+btn('coWalk','Try raw example')+btn('coExampleCSV','Example CSV','flat')+btn('coDemo','Try prepared IFM and LDA','flat')+'</div></div>'+
   '</div><p class="co-private">Local session · Reports use coded labels. Review small groups and feature names before sharing. Use Project → Save before closing.</p>';
  studio.list();
  bind('demoMini',()=>startDemo());
  bind('demoDownload',()=>busy('Preparing the simulated Standard ZIP…',async()=>download(await api({action:'demo_download'}))));
  bind('demoStandard',()=>$('demoFile').click());
  change('demoFile',async()=>{
   const file=$('demoFile').files[0];
   $('demoFile').value='';
   if(file)await startDemo(file).catch(fail)
  });
  document.querySelectorAll('[data-mode]').forEach(b=>b.onclick=()=>{studio.selectMode(b.dataset.mode);rail()});
  const visit=(prep=true)=>studio.mode()==='cohort'?inspect('cells',[],prep):studio.open(M.meta.id,()=>goStep(4));
  const importing=raw=>mosaicImport(()=>visit(raw),raw,studio.mode()!=='cohort');
  bind('coBatch',()=>importing(false));
  bind('coData',()=>importing(true));
  bind('coDemo',()=>{if(!studio.canReplaceDraft())return;studio.reset();return inspect('demo')});
  studio.selectMode(studio.mode());
  bind('coExampleCSV',async()=>download(await api({action:'cell_example_csv'})));
  bind('coWalk',async()=>{
   if(M.sections.some(s=>!s.demo)&&!confirm('Replace the current cell workspace with simulated cells? Export unsaved changes first.'))return;
   await busy('Loading the simulated single-cell table…',async()=>{
    const loaded=await api({action:'cell_example'});
    panels=[];lastRun=null;
    await sync(loaded,loaded.active,true);
   });
   await inspect('cells',[],true,{rawExample:true});
  });
  if($('coUse'))bind('coUse',()=>visit());
  bind('coPick',()=>$('coFiles').click());
  $('coFiles').onchange=()=>{
   state.files=Array.from($('coFiles').files);
   $('coFileList').innerHTML=state.files.map((f,i)=>{
    const n=f.name.toLowerCase(),scope=/otherregion|outsideroi/.test(n)?'OutsideROI':/tumorregion|insideroi/.test(n)?'InsideROI':'Whole';
    return '<div class="co-file"><span>'+esc(f.name)+'</span>'+(/\.zip$/.test(n)?'Coded study':/\.mat$/.test(n)?'MAT summary':sel('coScope'+i,'',Object.entries(scopes),scope))+'</div>'
   }).join('')+(state.files.length?'<div class="row right">'+btn('coRead','Check cohort','primary')+'</div>':'');
   if(state.files.length)bind('coRead',async()=>inspect('summary',await Promise.all(state.files.map(async(f,i)=>({...await rawFile(f),scope:val('coScope'+i)})))))
  }
 }
 function metrics(s){
  return '<div class="co-metrics">'+[['Patients',s.patients],['Samples',s.samples],['Slides',s.slides],['Cells',s.cells]].map(([t,v])=>'<span><b>'+fmt(v)+'</b>'+t+'</span>').join('')+'</div>'
 }
 function arms(){
  const cfg=state.cfg,mode=val('coMode'),k=mode==='paired'?'timepoint':'group',pairs=labels(k);
  let a=pairs.some(x=>x[0]===cfg.a)?cfg.a:pairs[0]?.[0];
  let b=pairs.some(x=>x[0]===cfg.b)&&cfg.b!==a?cfg.b:pairs.find(x=>x[0]!==a)?.[0];
  $('coArms').innerHTML=(mode==='descriptive'?'':sel('coA',prefix[k]+' A',pairs,a)+sel('coB',prefix[k]+' B',pairs,b))+
   (mode!=='paired'&&labels('timepoint').length?sel('coVisit','Visit',[['','All visits'],...labels('timepoint')],cfg.timepoint):'');
 }
 function comparisons(host){
  const s=state.study,q=state.cfg,summary=s.kind==='summary', f=q.ifm_config||{};
  const rules=q.preparation?.gates||[], cols=[...s.fields,...rules.map(r=>r.marker+'p')].map(k=>[k,k]);
  const modes=[['descriptive','Descriptive only']];
  if(!s.copies&&labels('timepoint').length>1)modes.unshift(['paired','Paired visits']);
  if(!s.copies&&labels('group').length>1)modes.unshift(['groups','Independent groups']);
  const features=Object.entries(families).filter(([k])=>s.features.some(v=>v.startsWith(k+':')));
  const regionCols=[['','No regional split'],...cols],m=s.mosaic;
  const roiOptions=m?.rois?.length?[['','No regional split'],...m.rois.map(r=>[r.value,r.label])]:regionCols;
  const native=m?.sections?'<div class="co-mosaic"><b>'+(s.simulation?'Simulated study':'Imported cells')+'</b> · '+m.gates.length+' supplied gates · '+rules.length+' added gates · '+fmt(m.areas)+' ROI labels · '+
    (m.qc?fmt(m.passed)+' of '+fmt(m.checked)+' cells passed QC':'No QC filter supplied')+
    '<div class="small">Review the QC switch and region below. ROI names stay local. The union counts overlapping cells once.</div>'+
    (m.areas?'<details><summary>ROI codes for exported tables</summary><div class="small">'+m.rois.slice(1).map(r=>esc(r.label)).join('<br>')+'</div></details>':'')+'</div>':'';
  const models=sel('coIFMModel','Score',[['both','IFM1 and IFM2'],'IFM1','IFM2',['custom','Custom']],f.model)+
   sel('coIFMMethod','Cutoffs',[['median','Cohort medians'],['orion','Orion CRC reference'],['frozen','Saved reference']],f.method)+
   sel('coIFMCol','CT / IM labels',[['','Choose column'],...cols],f.column)+
   input('coCT','Tumor center value',f.ct||1)+input('coIM','Invasive margin value',f.im||2);
  const extra=summary?picks('families',features,q.families)+'<p class="small">Only recorded measurements are available. Summary tables cannot train LDA or reconstruct IFM compartments.</p>':
   '<div class="two">'+sel('coROI','Main report ROI (> 0 inside)',roiOptions,q.roi)+
   '<div class="co-pad">'+check('coQC','Require QC_Pass = 1',q.qc)+'</div></div>'+
   input('coMarkers','Markers and gates · comma separated',q.markers.join(', '))+
   '<div class="co-modules">'+check('coLDA','Spatial LDA',q.lda)+check('coIFM','Immune scores',q.ifm)+check('coGraph','Cell interactions',q.graph)+'</div>'+
   group('coLDAFields','Spatial LDA · prototype',input('coVocabulary','Ordered gates or counts',q.lda_markers.join(', '))+
   '<div class="three">'+input('coTopics','Topics',q.topics,'number','min="2" max="64"')+input('coWindow','Window (µm)',q.window,'number')+file('coFitted','Saved model (optional)','.npz')+'</div>'+
   '<span class="small">'+(state.model?'A fitted model is loaded. Select a new file to replace it. ':'')+'Without a saved model, only training sections fit the shared topics. Set roles in Data. Applying an existing model requires the same features in the same order.</span>')+
   group('coIFMFields','IFM1 and IFM2 · prototype','<div class="three">'+models+'</div>'+
   '<div class="small">Use confirmed tumor center (CT) and invasive margin (IM) labels. A tumor ROI and its complement do not define these compartments. Score one point for each of four fractions strictly above its reference cutoff.</div>'+
   '<div class="three" id="coStandard">'+modelKeys.map((k,i)=>sel('coIFMGate'+i,k,[['','Auto'],...cols],f.markers?.[k])).join('')+'</div>'+
   '<div class="two" id="coCustom">'+[0,1,2,3].map(i=>sel('coTerm'+i,'Call '+(i+1),cols,f.terms?.[i]?.marker)+sel('coComp'+i,'Region',['CT','IM'],f.terms?.[i]?.region)).join('')+'</div>'+
   file('coRef',f.reference?'Frozen cutoffs loaded · choose a replacement (optional)':'Saved reference.json for frozen cutoffs','.json'))+
   group('coGraphFields','Interaction settings','<div class="three">'+sel('coPheno','Phenotype',regionCols,q.phenotype)+input('coDistance','Maximum edge (µm)',q.distance,'number')+input('coPerm','Permutations',q.permutations,'number')+'</div><p class="small">Delaunay contacts and shuffled labels stay within each section and region.</p>');
  host.innerHTML='<div class="bar">'+title('Design the comparison',types[s.kind]+' · Counts before filtering')+'<div class="row">'+btn('coTemplate','Load recipe')+btn('coRun','Generate report','primary')+'</div></div>'+
   '<input type="file" id="coJSON" accept=".json" hidden>'+metrics(s)+native+
   '<div class="panel pub-form" id="publicationControls"></div>'+
   (s.review?'<div class="row">'+btn('coRevisit','Review cells and cutoffs','flat')+'<span class="small">'+s.review.repeats+' patients with repeated sections · '+s.review.paired+' with multiple visits</span></div>':'')+
   (state.holdout?'<div class="tip row"><span>Generate this initial report, then choose Add a batch and select the held-out ZIP.</span>'+btn('practiceZIP','Held-out ZIP','mini')+'</div>':'')+
   (rules.length?'<div class="small">Report gates · '+rules.map(r=>esc(r.marker+' '+r.op+' '+r.threshold)).join(' · ')+'</div>':'')+
   (s.copies?'<p class="warning">Copies of one Exemplar field support descriptive summaries only.</p>':'')+
   (s.warnings.length?'<div class="warning">'+s.warnings.map(esc).join(' ')+'</div>':'')+
   '<div class="panel stack"><h2>Patient groups</h2><div class="co-arms">'+sel('coMode','Comparison',modes,q.mode)+'<div id="coArms"></div></div>'+
   '<div class="three">'+sel('coRepeat','Repeated specimens',[['equal','Mean of sections'],['weighted','Weight by eligible cells'],['reject','Require one specimen']],q.repeat)+
   input('coMin','Minimum cells per measurement',q.min_cells,'number','min="1"')+sel('coSource','Primary source',[['','All sources'],...labels('source')],q.primary)+'</div>'+
   (labels('source').length>1?check('coSensitivity','Compare each source with the pooled cohort',q.sensitivity):'')+
   '<div class="small">Patients carry equal weight. Effects are A minus B. Group and source names shown here are local. Check their coded labels after loading a recipe.</div></div>'+
   '<div class="panel stack"><h2>Measurements</h2>'+picks('scopes',Object.entries(scopes).filter(([k])=>!summary||s.regions.includes(k)),q.scopes)+extra+'</div>'+
   (s.kind==='cells'?'<div id="regionPanel" class="panel stack"></div><div id="addedList"></div>':'')+
   '<div class="panel stack"><h2>Output</h2><div class="row">'+check('coVolcano','Volcano plots',q.volcano)+check('coFigures','Separate PDF, PNG and JPG figures',q.figures)+'</div>'+
   sel('coPrev','Compare against a previous run',[['','No previous run'],...state.history.filter(r=>r.recipe.kind===s.kind).map(r=>[r.id,'Run '+esc(r.id)+' · '+r.created])],state.prior)+
   '<p class="small">The PDF may include unlabeled patient dots. Check small groups and feature labels before sharing. Detailed CSVs and fitted models are separate.</p></div>'+
   '<div class="row right">'+btn('coBack','Change input','flat')+btn('coBottom','Generate report','primary')+'</div>';
  if($('practiceZIP'))bind('practiceZIP',()=>download(state.holdout));
  readRegions=$('regionPanel')?window.regionEditor($('regionPanel'),s,q):null;
  studio.list();arms();studio.configurePublication(q);
  change('coMode',()=>{arms();studio.configurePublication(q)});
  if(!summary){
   const toggle=()=>{
    $('coStandard').hidden=val('coIFMModel')==='custom';$('coCustom').hidden=!$('coStandard').hidden;
    $('coRef').closest('label').hidden=val('coIFMMethod')!=='frozen';
    for(const k of ['LDA','IFM','Graph'])$('co'+k+'Fields').parentElement.hidden=!checked('co'+k)
   };
   toggle();for(const id of ['coIFMModel','coIFMMethod','coLDA','coIFM','coGraph'])change(id,toggle)
  }
  if($('coRevisit'))bind('coRevisit',()=>generate(true));
  bind('coBack',()=>goStep(0));bind('coTemplate',()=>$('coJSON').click());
  $('coJSON').onchange=async()=>{
   try{
    let cfg=JSON.parse(await $('coJSON').files[0].text());
    if(!['1.0.0','1.1.0','1.2.0','2.0.0','2.1.0','2.2.0','2.3.0','2.4.0','2.5.0'].includes(cfg.version)||cfg.kind!==s.kind||!Array.isArray(cfg.scopes)||!Array.isArray(cfg.families))throw Error('Select a compatible v1 or v2 recipe from this input type.');
    const orig=state.cfg;
    try{state.cfg={...orig,preparation:null,regional:null,publication:null,layout:[],...cfg,reselect:false,regionalDraft:null,regionAliases:{},reviewRegions:!!cfg.regional};state.model=null;goStep(2)}catch(e){state.cfg=orig;goStep(2);throw Error('This recipe could not be loaded.')}
    toast('Check group and ROI codes, roles and models. Re-add any saved analyses.')
   }catch(e){fail(e)}
  };
  bind('coRun',generate);bind('coBottom',generate)
 }
 async function generate(back=false,saveOnly=false){
  const s=state.study,q=state.cfg;
  const cfg={mode:val('coMode'),a:val('coA'),b:val('coB'),timepoint:val('coVisit'),repeat:val('coRepeat'),
   primary:val('coSource'),sensitivity:checked('coSensitivity'),min_cells:num('coMin'),scopes:checkedValues('scopes'),
   volcano:checked('coVolcano'),figures:checked('coFigures')};
  if(q.publication)cfg.publication={template:q.publication.template,format:q.publication.format};
  state.prior=val('coPrev');
  if(s.kind==='summary')cfg.families=checkedValues('families');
  else{
   const list=id=>val(id).split(',').map(s=>s.trim()).filter(Boolean);
   if(q.preparation?.gates.length)cfg.preparation=q.preparation;
   Object.assign(cfg,{markers:list('coMarkers'),roi:val('coROI'),qc:checked('coQC'),lda:checked('coLDA'),
    ifm:checked('coIFM'),graph:checked('coGraph'),topics:num('coTopics'),window:num('coWindow'),
    lda_markers:list('coVocabulary'),phenotype:val('coPheno'),distance:num('coDistance'),permutations:num('coPerm')});
   if(readRegions)cfg.regional=readRegions(back);
   if(cfg.lda&&$('coFitted').files.length)state.model=await rawFile($('coFitted').files[0]);
   if(!back&&cfg.lda&&q.usesFrozenLDA&&!state.model)throw Error('This recipe uses frozen topics. Attach fitted.npz to reproduce it.');
   if(cfg.ifm){
    const f={model:val('coIFMModel'),regions:'column',column:val('coIFMCol'),ct:val('coCT'),im:val('coIM'),method:val('coIFMMethod')};
    if(!back&&!f.column)throw Error('Choose a compartment column in IFM settings, or disable immune scoring.');
    if(f.model==='custom')f.terms=[0,1,2,3].map(i=>({marker:val('coTerm'+i),region:val('coComp'+i)}));
    else f.markers=Object.fromEntries(modelKeys.map((k,i)=>[k,val('coIFMGate'+i)]).filter(([,v])=>v));
    if(f.method==='frozen'){
     const source=$('coRef').files[0];f.reference=source?JSON.parse(await source.text()):q.ifm_config?.reference;
     if(!back&&!f.reference)throw Error('Select reference.json for frozen IFM scores.')
    }
    cfg.ifm_config=f
   }
  }
  if(back){Object.assign(q,cfg);if(!saveOnly)goStep(1);return}
  if(!studio.canReplaceDraft())return;
  await busy('Generating cohort report…',async()=>{
   const entry=await api({action:'cohort_run',settings:cfg,token:s.token,previous:state.prior,
    ...(s.kind==='cells'?studio.payload():{}),layout:studio.cleanLayout(q),reselect:!!q.reselect,
    lda_model:cfg.lda?state.model?.data:null});
   q.regional=cfg.regional||null;
   if(q.regional)entry.regionAliases=q.regionAliases||{};
   if(state.holdout)entry.holdout=state.holdout;
   finish(entry)
  })
 }
 function selectRun(entry){
  state.history.unshift(entry);state.selected=entry.id;state.token=entry.id;state.page=0;
  if(!entry.request)state.cfg={...state.cfg,publication:null,...entry.recipe,reselect:false};
  studio.reset(entry.added)
 }
 function finish(entry){selectRun(entry);goStep(3)}
 function profile(host){
  studio.profile(host,bind,()=>goStep(4),()=>goStep(0),finish)
 }
 function updateCohort(r){
  mosaicImport(null,false,false,{run:r,done:async result=>{
   const {study,entry,model}=result;
   setup(study);
   state.model=model||null;
   state.prior=r.id;
   if(r.regionAliases&&entry.recipe.regional){
    const used=new Set(entry.recipe.regional.mappings.map(a=>a.category));
    entry.regionAliases=Object.fromEntries(Object.entries(r.regionAliases).filter(([k])=>used.has(k)));
    state.cfg.regionAliases=entry.regionAliases
   }
   await sync(result.state,M.meta?.id,true,()=>{
    selectRun(entry);state.step=3;activeTab='Report'
   });
   $('workspace').scrollTop=0;
   toast('Cohort updated. Use Project → Save as to keep both project versions.')
  }})
 }
 function preview(host){
  const r=run(),append=r.recipe.kind==='cells'&&M.sections.length&&!M.sections.some(m=>m.demo);
  const key=Object.entries(r.regionAliases||{});
  host.innerHTML='<div class="bar">'+title('Report preview',types[r.recipe.kind]+' · Run '+r.id+' · '+r.tests+' results')+
   '<div class="row">'+btn('coSettings','Recipe')+btn('coDataZip','Coded tables')+(r.figures?btn('coPlates','Figures'):'')+
   btn('coPDF','Save PDF','primary')+'</div></div>'+
   '<div class="warning" role="alert" id="projectStale" hidden></div>'+
   (append?'<div class="panel bar co-update"><div><h2>Update this cohort</h2><p class="small">'+
    (r.holdout?'Choose the held-out ZIP to practice. ':'')+'Review patient matches and reuse the saved analysis settings.</p></div><div class="row">'+
    (r.holdout?btn('practiceZIP','Held-out ZIP','flat'):'')+btn('coUpdate','Add a batch')+'</div></div>':'')+
   '<div class="co-view"><div class="co-plate"><div class="co-pager">'+btn('coPrevPage','‹ Previous','flat')+
   '<select aria-label="Page" id="coPage">'+opt(r.pages.map((v,i)=>[i,'Page '+(i+1)+' of '+r.pages.length]),state.page)+'</select>'+
   btn('coNextPage','Next ›','flat')+'</div><img id="coPreview" alt="Current report page"></div>'+
   '<div class="stack"><div class="panel stack"><h2>Included in this run</h2>'+
   (r.request?'<div><b>'+fmt(r.eligible)+' / '+fmt(r.total)+'</b> eligible cells'+(r.regions?' · '+fmt(r.regions)+' ROIs':'')+'</div>':'')+
   r.counts.map(c=>'<div><b>'+esc(c.group)+'</b><br>'+fmt(c.patients)+' patients · '+fmt(c.slides)+' slides<br><span class="small">'+fmt(c.cells)+' cells</span></div>').join('')+
   (r.local&&(r.local.regions.length||r.local.classes.length)?'<details><summary>Local label key</summary><p class="small">'+[...r.local.regions.map((v,i)=>'ROI '+(i+1)+' · '+esc(v)),...r.local.classes.map((v,i)=>'Class '+(i+1)+' · '+esc(v))].join('<br>')+'</p></details>':'')+
   (key.length?'<details><summary>Local region names</summary><p class="small">'+key.map(([k,v])=>esc(k)+' · '+esc(v)).join('<br>')+'</p></details>':'')+
   '<div class="small">'+esc(r.created)+'</div></div>'+
   r.changes.map(t=>'<div class="tip">'+esc(t)+'</div>').join('')+
   r.warnings.map(t=>'<div class="warning">'+esc(t)+'</div>').join('')+
   '<div class="panel stack"><h3>Before sharing</h3><p class="small">Review labels, patient dots and small groups in the PDF. Keep the ZIP private. Coded values may still be linkable.</p>'+
   btn('coEdit',r.request?'Edit measurements':'Back to comparisons')+btn('coNew','New report','flat')+'</div></div></div>';
  if(append)bind('coUpdate',()=>updateCohort(r));
  if($('practiceZIP'))bind('practiceZIP',()=>download(r.holdout));
  projectStatus(r.id);
  window.renderCsvDownloads(host,r);if(!r.request)window.showPatientTrace(host,r);
  const turn=i=>{
   if(i<0||i>=r.pages.length)return;
   state.page=i;$('coPreview').src='file/'+r.pages[i];$('coPage').value=String(i);
   $('coPrevPage').disabled=i===0;$('coNextPage').disabled=i===r.pages.length-1
  };
  turn(state.page);bind('coPrevPage',()=>turn(state.page-1));bind('coNextPage',()=>turn(state.page+1));change('coPage',()=>turn(num('coPage')));
  for(const [id,key] of [['coPDF','report'],['coSettings','settings'],['coDataZip','data'],['coPlates','figures']])
   if($(id))bind(id,()=>download(r[key]));
  studio.outline(host,r,bind,finish,turn);
  $('coEdit').hidden=!r.request&&state.token!==r.id;
  bind('coEdit',()=>r.request?studio.open(r.section,()=>goStep(4),structuredClone(r.recipe)):goStep(2));
  bind('coNew',()=>{if(!studio.canReplaceDraft())return;studio.reset();state.study=null;state.token=null;goStep(0)})
 }
 // Tutorial runs live in an isolated workspace. Keep their files, labels and
 // history separate from the user's data and draft.
 let demo=null;
 const lessons=[['slide','Single slide'],['roi','Compare ROIs'],['cohort','Cohort']];
 const contrasts=[['center','Baseline · center'],['margin','Baseline · margin'],['paired','Paired visits · center']];
 const lessonKey=()=>demo.mode==='cohort'?demo.contrast:demo.mode;
 async function startDemo(file){
  const size=file?'Standard':'Mini';
  if(file&&(!/\.zip$/i.test(file.name)||!file.size||file.size>64*1024**2))
   throw Error('Choose the original Standard ZIP from Download Standard. For your own data, use Import Mosaic Data.');
  await busy(file?'Opening Standard locally. Checking 52 sections can take a few minutes…':'Opening the built-in Mini tutorial…',async()=>{
   let token;
   try{
    if(file){
     token=(await api({action:'mosaic_begin'})).token;
     const chunk=4*1024**2;
     for(let offset=0;offset<file.size;offset+=chunk){
      const {data}=await rawFile(file.slice(offset,offset+chunk));
      await api({action:'mosaic_chunk',name:file.name,data,offset,token})
     }
    }
    const study=await api({action:'demo_open',size,token});
    demo={study,mode:studio.mode(),contrast:'center',results:new Map()};
    goStep(5)
   }catch(e){
    if(token)await api({action:'mosaic_cancel',token}).catch(()=>{});
    throw e
   }
  })
 }
 async function practice(holdout){
  if(!studio.canReplaceDraft())return;
  if(!confirm('Replace the cell workspace with these simulated sections and leave the guided tutorial? Save the current project first to keep your data and tutorial progress.'))return;
  await busy('Preparing the editable cohort…',async()=>{
   const loaded=await api({action:'demo_copy',token:demo.study.token,holdout});
   demo=null;studio.reset();panels=[];lastRun=null;state.step=0;
   await sync(loaded,loaded.active,true);
   const study=await api({action:'cohort_inspect',kind:'cells'});
   setup(study);
   const code=(type,key)=>study.labels[type].find(v=>v.label===key)?.value;
   const mappings=study.regional.options.map(o=>({code:o.code,
    category:['Tumor center','Invasive margin'].includes(o.category)?o.category:''}));
   Object.assign(state.cfg,loaded.tutorial_settings,{
    mode:'groups',a:code('group','A'),b:code('group','B'),timepoint:code('timepoint','T0'),
    scopes:['Whole'],roi:'',regional:{focus:'CD8ap',mappings}
   });
   state.model={name:'fitted.npz',data:loaded.tutorial_lda};
   state.holdout=loaded.holdout||null;
   if(state.holdout)download(state.holdout);
   goStep(2)
  })
 }
 async function leaveDemo(){
  if(!demo)return;
  const token=demo.study.token;
  demo=null;
  goStep(0);
  await api({action:'demo_close',token})
 }
 function demoRail(){
  $('rail').innerHTML='<div class="cap">'+esc(demo.study.size)+' tutorial</div><div class="co-steps demo-lessons">'+
   lessons.map(([mode,label],i)=>{
    const selected=demo.mode===mode,done=(mode==='cohort'?contrasts.map(c=>c[0]):[mode]).some(k=>demo.results.get(k)?.validation?.passed);
    return '<button id="demo-'+mode+'" class="railItem '+(selected?'active':'')+'" aria-pressed="'+selected+'"><b>'+(i+1)+'</b>'+label+
     (done?'<strong aria-label="Passed">✓</strong>':'')+'</button>'
   }).join('')+'</div><hr><p class="small">Choose any step, generate its report and compare the results with the simulated data.</p>'+
   '<hr><p class="tiny">Your cell workspace and previous reports are separate from this tutorial.</p>';
  for(const [mode] of lessons)bind('demo-'+mode,()=>{demo.mode=mode;goStep(5)})
 }
 function demoView(host){
  const {study,mode,contrast,results}=demo;
  const key=lessonKey(),current=results.get(key),run=current?.run;
  const prompt={
   slide:['How many cells are CD8a positive?','Start with the first baseline section. Check how many cells pass QC, then find CD8ap in the marker table. Compare the cell map with the spatial LDA topics.'],
   roi:['How does CD8a positivity vary across regions?','Compare the center (ROI 1) with the margin (ROI 2). Lymphoid and vessel regions can overlap them. The union counts each cell once.'],
   center:['What does the whole section hide?','Compare groups A and B at baseline. Find the CD8a difference for the whole section and inside the center. Then switch to the margin.'],
   margin:['Does the difference reverse at the margin?','Compare group A minus B inside the margin with the same contrast in the center. Each patient has equal weight, including those with repeated sections.'],
   paired:['How did the center change at follow-up?','Compare follow-up minus baseline CD8a positivity. Only patients with both visits contribute to this change. Check the number of complete pairs.']
  }[key];
  const save=(id,item,name)=>bind(id,()=>download(typeof item==='string'?{download:item,name}:item));
  host.innerHTML='<div class="bar"><div><div class="cap">Guided tutorial · Simulated data</div>'+
   '<h1>'+esc(study.size)+' · '+lessons.find(l=>l[0]===mode)[1]+'</h1></div><div class="row">'+btn('demoInput','Input ZIP','flat')+btn('demoExit','Exit tutorial')+'</div></div>'+
   '<div class="demo-counts small">'+fmt(study.patients)+' patients · '+fmt(study.sections)+' sections · '+fmt(study.eligible)+' of '+fmt(study.cells)+' cells passed QC</div>'+
   '<section class="panel stack demo-task"><div class="bar"><div><h2>'+prompt[0]+'</h2><p>'+prompt[1]+'</p></div>'+
   (mode==='cohort'?sel('demoContrast','Comparison',contrasts,contrast):'')+'</div>'+
   (mode==='cohort'&&study.size==='Mini'?'<p class="small">Mini has only four patients. Use these comparisons to check the calculations. Ignore p-values and intervals.</p>':'')+
   '<div class="row">'+(run?btn('demoCheck','Check ground truth','primary')+btn('demoPDF','Save PDF')+btn('demoZip','Coded tables'):
    btn('demoRun','Generate report','primary'))+
   '<span class="small">QC on · Frozen IFM1, IFM2 and spatial LDA</span></div></section>'+
   '<div id="demoValidation" role="status" aria-live="polite"></div>'+
   '<details class="demo-tip"><summary>Try an editable cohort</summary><div class="stack">'+
   '<p class="small">Use the full study to compare the tumor center and margin. Or start with '+(study.size==='Mini'?2:16)+' patients and add '+(study.size==='Mini'?2:8)+' later. Both exercises replace the cell workspace. Save your project first. Ground-truth checks stay in the guided tutorial.</p>'+
   '<div class="row">'+btn('demoEdit','Compare regions across slides')+btn('demoHoldout','Practice adding a batch')+'</div></div></details>';
  bind('demoEdit',()=>practice(false));bind('demoHoldout',()=>practice(true));
  save('demoInput',study.download,'Mosaic-'+study.size+'.zip');
  bind('demoExit',leaveDemo);
  if(mode==='cohort')change('demoContrast',()=>{demo.contrast=val('demoContrast');goStep(5)});
  if(!run){
   bind('demoRun',()=>busy('Generating the report with immune scores and spatial LDA…',async()=>{
    const entry=await api({action:'demo_run',token:study.token,mode,contrast});
    results.set(key,{run:entry,page:0});
    goStep(5)
   }));
   return
  }
  save('demoPDF',run.report);save('demoZip',run.data);
  const showChecks=()=>{
   const {passed,checks,note,download:csv}=current.validation;
   $('demoValidation').innerHTML='<section class="panel stack" id="demoResult" data-passed="'+(passed===true)+'"><div class="bar"><h2>'+
    (passed?'All checks passed':'Check the differences')+' · '+checks.filter(c=>c.passed).length+' of '+checks.length+'</h2>'+btn('demoCSV','Validation CSV')+'</div>'+
    '<div class="tablebox"><table aria-label="Ground truth checks"><thead><tr><th>Measurement</th><th>Expected</th><th>Observed</th><th>Result</th></tr></thead><tbody>'+
    checks.map(c=>'<tr><td>'+esc(c.label)+'</td><td>'+esc(c.expected)+'</td><td>'+esc(c.observed)+'</td><td class="'+(c.passed?'':'warn')+'">'+(c.passed?'Pass':'Fail')+'</td></tr>').join('')+
    '</tbody></table></div><p class="small">'+esc(note)+'</p></section>';
   save('demoCSV',csv,'Mosaic-'+study.size+'-'+key+'-validation.csv')
  };
  if(current.validation)showChecks();
  bind('demoCheck',()=>busy('Comparing report tables with ground truth…',async()=>{
   current.validation=await api({action:'demo_validate',token:study.token,run:run.id});
   showChecks();demoRail();$('demoResult').scrollIntoView({block:'nearest'})
  }));
  host.insertAdjacentHTML('beforeend','<div class="co-view"><div class="co-plate"><div class="co-pager">'+btn('demoPrev','‹ Previous','flat')+
   '<select aria-label="Page" id="demoPage">'+opt(run.pages.map((_,i)=>[i,'Page '+(i+1)+' of '+run.pages.length]),current.page)+'</select>'+
   btn('demoNext','Next ›','flat')+'</div><img id="demoPreview" alt="Tutorial report page"></div>'+
   '<div class="stack"><div class="panel stack"><h2>Reading the report</h2><p class="small">'+
   (mode==='cohort'?'IFM scores pool eligible cells by specimen. For gate percentages, repeated sections carry equal weight within each patient and visit.':
    'The maps, IFM scores and spatial LDA summary describe the selected section only. The cohort report includes repeat sections.')+
   '</p><p class="small">Choose Check ground truth to compare the exported measurements with the reference for this exercise.</p></div></div></div>');
  const turn=i=>{
   current.page=i;
   $('demoPage').value=String(i);
   $('demoPreview').src='file/'+run.pages[i];
   $('demoPrev').disabled=i===0;
   $('demoNext').disabled=i===run.pages.length-1
  };
  turn(current.page);
  bind('demoPrev',()=>turn(current.page-1));bind('demoNext',()=>turn(current.page+1));
  change('demoPage',()=>turn(num('demoPage')));
  window.renderCsvDownloads(host,run)
 }
 window.prepareWorkspace=async()=>{go('Report');await leaveDemo();await inspect('cells',[],true)};
 let savePreparation=null;
 function prepare(host){
  savePreparation=cellPreparation(host,state.study,state.cfg,bind,()=>goStep(2));
  bind('coContinue',savePreparation);bind('prepNext',savePreparation)
 }
 function rail(){
  if(state.step===5)return demoRail();
  const h=state.history;
  $('rail').innerHTML='<div class="cap">Report workflow</div><div class="co-steps">'+
   (studio.mode()==='cohort'?stepNames.map((t,i)=>[i,t]):[[0,'Start'],[4,'Measurements'],[3,'Report & tables']]).map(([i,t],n)=>'<button class="railItem '+(state.step===i?'active':'')+'" data-step="'+i+'" '+(i===4&&(!studio.current()||studio.current().q.mode!==studio.mode())||i===1&&!state.study?.review||i===2&&!state.study||i===3&&!run()?'disabled':'')+'><b>'+(n+1)+'</b>'+esc(i===0?'Start':t)+'</button>').join('')+'</div><hr>'+
   '<div class="cap">Session runs</div>'+(h.length?h.map(r=>'<button class="railItem '+(r===run()&&state.step===3?'active':'')+'" data-run="'+esc(r.id)+'"><span>'+esc(types[r.recipe.kind])+'<br><small>'+esc(r.id)+' · '+r.pages.length+' pages</small></span></button>').join(''):'<p class="small">Completed reports appear here. Save the project to keep them.</p>')+
   '<hr><p class="tiny">Mosaic Report 2.5.0<br>Local analysis · Research use</p>';
  $('rail').querySelectorAll('[data-step]').forEach(el=>el.onclick=async()=>{
   const i=Number(el.dataset.step);
   if(i===state.step)return;
   if(i===3)studio.setMode(run().request?run().recipe.kind:'cohort');
   try{
    if(i===2&&state.step===1)return savePreparation();
    if(i===1&&state.step===2)return await generate(true);
    await projectReports.remember();
    goStep(i);
   }catch(e){fail(e)}
  });
  $('rail').querySelectorAll('[data-run]').forEach(el=>el.onclick=()=>{
   if(state.selected===el.dataset.run){
    if(state.step!==3){studio.setMode(run().request?run().recipe.kind:'cohort');goStep(3)}
    return
   }
   if(!studio.canReplaceDraft())return;
   state.selected=el.dataset.run;state.page=0;studio.restore(run());goStep(3)
  });
 }
 window.projectReports={
  hasWork:()=>!!(state.step||state.study||state.history.length||studio.current()||studio.added()||demo),
  async remember(){
   // Read unfinished input fields without navigating or launching a report.
   if(state.step===1&&$('prepNext'))savePreparation(true);
   if(state.step===2&&$('coMode'))await generate(true,true)
  },
  async snapshot(){
   await this.remember();
   const {files,...cohort}=state; // Native file pickers have no portable handles.
   return {cohort,studio:studio.snapshot(),demo:demo&&{
    mode:demo.mode,contrast:demo.contrast,
    pages:Object.fromEntries(Array.from(demo.results,([key,r])=>[key,r.page]))
   }}
  },
  reopen(ui,tutorial){
   const saved=ui.cohort||{},page=(n,r)=>Number.isInteger(n)&&n>=0&&n<r.pages.length?n:0;
   Object.assign(state,initialState());
   for(const k of Object.keys(state))if(k!=='files'&&Object.hasOwn(saved,k))state[k]=saved[k];
   savePreparation=null;readRegions=null;
   studio.reopen(ui.studio||{});
   demo=null;
   if(tutorial){
    const d=ui.demo||{};
    demo={study:tutorial.study,mode:lessons.some(([k])=>k===d.mode)?d.mode:'slide',
     contrast:contrasts.some(([k])=>k===d.contrast)?d.contrast:'center',results:new Map(tutorial.results)};
    for(const [key,entry] of demo.results)entry.page=page(d.pages?.[key],entry.run)
   }
   if(run())state.page=page(state.page,run());
   if(!Number.isInteger(state.step)||![true,state.study?.review,state.study,run(),studio.current(),demo][state.step])state.step=0
  }
 };
 window.renderCohort=host=>{
  rail();
  host.innerHTML='<section class="co-shell"><div hidden id="coError" class="warning" role="alert"></div><div id="coBody" class="stack"></div></section>';
  [cohort,prepare,comparisons,preview,profile,demoView][state.step]($('coBody'))
 }
})();
