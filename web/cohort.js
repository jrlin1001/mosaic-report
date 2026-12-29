'use strict';
// Report drafts and completed runs live in this browser tab only.
(() => {
 const stepNames=['Cohort','Comparisons','Preview & export'];
 const types={demo:'Synthetic study',summary:'Slide summaries',cells:'Cell workspace'};
 const families={gate:'Single gates',double:'Co-expression',mean:'Means',topic:'Spatial LDA',ifm:'IFM scores',pair:'Directional scores',graph:'Graph interactions'};
 const scopes={Whole:'Whole tissue',InsideROI:'Inside ROI',OutsideROI:'Outside ROI'};
 const state={step:0,study:null,cfg:{},history:[],selected:null,prior:'',page:0,model:null,files:[]};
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
  state.study=study;state.model=null;state.prior='';
  state.cfg={mode:copies?'descriptive':modes,a:values.includes('R')?'R':values[0],b:values.includes('NR')?'NR':values[1],
   timepoint:'',repeat:'equal',min_cells:1,primary:'',sensitivity:false,
   scopes:kind==='summary'?study.regions:Object.keys(scopes),families:Object.keys(families),
   markers:study.mosaic?.sections?gates:gates.slice(0,32),
   roi:study.mosaic?.rois?.[0]?.value||first(['ROI','ROI_ID']),qc:study.mosaic?.qc===study.sections,graph:syn,
   phenotype:first(['Phenotype','Cluster','phenotype']),distance:30,permutations:99,
   lda:syn,topics:syn?4:16,window:syn?100:200,lda_markers:copies?fields.filter(c=>/^Group\d+$/.test(c)):gates.filter(k=>!/.+p[A-Z].*p$/.test(k)),
   ifm:syn,ifm_config:{model:'both',regions:'column',column:first(['IFM_Region','CT_IM','Compartment','Region']),ct:'1',im:'2',method:'median',markers:{}},
   volcano:false,figures:false};
  if(state.cfg.a===state.cfg.b)state.cfg.b=values.find(x=>x!==state.cfg.a);
 }
 async function inspect(kind,files=[]){
  await busy('Checking the cohort and matching tissue regions…',async()=>{
   setup(await api({action:'cohort_inspect',kind,files}));goStep(1)
  })
 }
 function cohort(host){
  const demo=M.sections.length&&M.sections.every(s=>s.demo);
  host.innerHTML='<div class="co-intro"><div class="cap">Cohort reporting · 1.1</div><h1>Start a cohort report</h1>'+
   '<p>Compare patient groups or paired visits. Review the figures before saving a PDF.</p></div>'+
   '<div class="panel stack co-import"><div class="bar"><div><h2>Mosaic Data batch</h2><div class="small">Read all cells, gates, ROI membership or geometry and QC together. Choose a folder, files or ZIP.</div></div>'+btn('coBatch','Import Mosaic Data','primary')+'</div></div>'+
   '<div class="panel stack co-import"><div class="bar"><div><h2>Import slide summaries</h2><div class="small">Choose a coded study ZIP, regional CSVs or a portable MAT summary.</div></div>'+btn('coPick','Choose files')+'</div>'+
   '<input hidden type="file" id="coFiles" multiple accept=".csv,.mat,.zip"><div id="coFileList"></div>'+
   group('coFormat','Which files can I use?',
   '<p class="small">Choose the original coded study ZIP, or use Whole.csv, InsideROI.csv and OutsideROI.csv or assign a scope to each CSV. Include slideName, patient_id, GroupCount, Response and mean_&lt;gate&gt;p or mean_topicN. A scope column overrides the file role. Use source, batch and timepoint to split the analysis. A matching Cohort.mat can add directional scores. Convert v7.3 workspaces to portable summaries first.</p>',false)+'</div>'+
   '<div class="co-paths"><div class="panel stack"><div class="cap">Cell-level analysis</div><h2>Use cell tables</h2>'+
   '<p>Bring in a batch manifest, gates and region labels. Run spatial LDA or score immune compartments.</p>'+
   '<div class="row">'+btn('coData','Import cells')+(M.sections.length?btn('coUse',demo?'Use Exemplar copies':'Use '+fmt(M.sections.length)+' sections','flat'):'')+'</div></div>'+
   '<div class="panel stack co-demo"><div class="cap">Example · simulated</div><h2>Try the full workflow</h2><p>12 synthetic patients from two sources with marker gates, coordinates and tumor compartments.</p>'+
   '<div class="row">'+btn('coDemo','Try synthetic study')+'</div></div></div>'+
   '<p class="co-private">Local session · Reports use coded labels. Review small groups and feature names before sharing. Export runs before closing.</p>';
  bind('coBatch',()=>mosaicImport(()=>inspect('cells')));
  bind('coDemo',()=>inspect('demo'));
  bind('coData',()=>{go('Data');importDlg()});
  if($('coUse'))bind('coUse',()=>inspect('cells'));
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
  const s=state.study,q=state.cfg,summary=s.kind==='summary', cols=s.fields.map(k=>[k,k]),f=q.ifm_config||{};
  const modes=[['descriptive','Descriptive only']];
  if(!s.copies&&labels('timepoint').length>1)modes.unshift(['paired','Paired visits']);
  if(!s.copies&&labels('group').length>1)modes.unshift(['groups','Independent groups']);
  const features=Object.entries(families).filter(([k])=>s.features.some(v=>v.startsWith(k+':')));
  const regionCols=[['','No regional split'],...cols],m=s.mosaic;
  const roiOptions=m?.rois?.length?[['','No regional split'],...m.rois.map(r=>[r.value,r.label])]:regionCols;
  const native=m?.sections?'<div class="co-mosaic"><b>Mosaic Data</b> · '+m.gates.length+' gates · '+m.areas+' ROI labels · '+
    (m.qc?fmt(m.passed)+' of '+fmt(m.checked)+' cells passed QC':'No QC filter supplied')+
    '<div class="small">Review the QC switch and region below. ROI names stay local. The union counts overlapping cells once.</div>'+
    (m.areas?'<details><summary>ROI codes for exported tables</summary><div class="small">'+m.rois.slice(1).map(r=>esc(r.label)).join('<br>')+'</div></details>':'')+'</div>':'';
  const models=sel('coIFMModel','Score',[['both','IFM1 and IFM2'],'IFM1','IFM2',['custom','Custom']],f.model)+
   sel('coIFMMethod','Cutoffs',[['median','Cohort medians'],['orion','Orion CRC reference'],['frozen','Saved reference']],f.method)+
   sel('coIFMCol','CT / IM labels',[['','Choose column'],...cols],f.column)+
   input('coCT','Tumor center value',f.ct||1)+input('coIM','Invasive margin value',f.im||2);
  const extra=summary?picks('families',features,q.families)+'<p class="small">Only recorded measurements are available. Summary tables cannot train LDA or reconstruct IFM compartments.</p>':
   '<div class="two">'+sel('coROI','ROI membership (> 0 inside)',roiOptions,q.roi)+
   '<div class="co-pad">'+check('coQC','Require QC_Pass = 1',q.qc)+'</div></div>'+
   input('coMarkers','Markers and gates · comma separated',q.markers.join(', '))+
   '<div class="co-modules">'+check('coLDA','Spatial LDA',q.lda)+check('coIFM','Immune scores',q.ifm)+check('coGraph','Cell interactions',q.graph)+'</div>'+
   group('coLDAFields','Spatial LDA · prototype',input('coVocabulary','Ordered gates or counts',q.lda_markers.join(', '))+
   '<div class="three">'+input('coTopics','Topics',q.topics,'number','min="2" max="64"')+input('coWindow','Window (µm)',q.window,'number')+file('coFitted','Saved model (optional)','.npz')+'</div>'+
   '<span class="small">Without a saved model, only training sections fit the shared topics. Set roles in Data. Applying an existing model requires the same features in the same order.</span>')+
   group('coIFMFields','IFM1 and IFM2 · prototype','<div class="three">'+models+'</div>'+
   '<div class="small">Use confirmed tumor center (CT) and invasive margin (IM) labels. A tumor ROI and its complement do not define these compartments. Score one point for each of four fractions strictly above its reference cutoff.</div>'+
   '<div class="three" id="coStandard">'+modelKeys.map((k,i)=>sel('coIFMGate'+i,k,[['','Auto'],...cols],f.markers?.[k])).join('')+'</div>'+
   '<div class="two" id="coCustom">'+[0,1,2,3].map(i=>sel('coTerm'+i,'Call '+(i+1),cols,f.terms?.[i]?.marker)+sel('coComp'+i,'Region',['CT','IM'],f.terms?.[i]?.region)).join('')+'</div>'+
   file('coRef','Saved reference.json for frozen cutoffs','.json'))+
   group('coGraphFields','Interaction settings','<div class="three">'+sel('coPheno','Phenotype',regionCols,q.phenotype)+input('coDistance','Maximum edge (µm)',q.distance,'number')+input('coPerm','Permutations',q.permutations,'number')+'</div><p class="small">Delaunay contacts and shuffled labels stay within each section and region.</p>');
  host.innerHTML='<div class="bar">'+title('Design the comparison',types[s.kind]+' · Counts before filtering')+'<div class="row">'+btn('coTemplate','Load recipe')+btn('coRun','Generate report','primary')+'</div></div>'+
   '<input type="file" id="coJSON" accept=".json" hidden>'+metrics(s)+native+
   (s.copies?'<p class="warning">Copies of one Exemplar field support descriptive summaries only.</p>':'')+
   (s.warnings.length?'<div class="warning">'+s.warnings.map(esc).join(' ')+'</div>':'')+
   '<div class="panel stack"><h2>Patient groups</h2><div class="co-arms">'+sel('coMode','Comparison',modes,q.mode)+'<div id="coArms"></div></div>'+
   '<div class="three">'+sel('coRepeat','Repeated specimens',[['equal','Mean of sections'],['weighted','Weight by eligible cells'],['reject','Require one specimen']],q.repeat)+
   input('coMin','Minimum cells per measurement',q.min_cells,'number','min="1"')+sel('coSource','Primary source',[['','All sources'],...labels('source')],q.primary)+'</div>'+
   (labels('source').length>1?check('coSensitivity','Compare each source with the pooled cohort',q.sensitivity):'')+
   '<div class="small">Patients carry equal weight. Effects are A minus B. Group and source names shown here are local. Check their coded labels after loading a recipe.</div></div>'+
   '<div class="panel stack"><h2>Measurements</h2>'+picks('scopes',Object.entries(scopes).filter(([k])=>!summary||s.regions.includes(k)),q.scopes)+extra+'</div>'+
   '<div class="panel stack"><h2>Output</h2><div class="row">'+check('coVolcano','Volcano plots',q.volcano)+check('coFigures','Separate PDF, PNG and JPG figures',q.figures)+'</div>'+
   sel('coPrev','Compare against a previous run',[['','No previous run'],...state.history.filter(r=>r.recipe.kind===s.kind).map(r=>[r.id,'Run '+r.id+' · '+r.created])],state.prior)+
   '<p class="small">The PDF may include unlabeled patient dots. Check small groups and feature labels before sharing. Detailed CSVs and fitted models are separate.</p></div>'+
   '<div class="row right">'+btn('coBack','Change input','flat')+btn('coBottom','Generate report','primary')+'</div>';
  arms();change('coMode',arms);
  if(!summary){
   const toggle=()=>{
    $('coStandard').hidden=val('coIFMModel')==='custom';$('coCustom').hidden=!$('coStandard').hidden;
    $('coRef').closest('label').hidden=val('coIFMMethod')!=='frozen';
    for(const k of ['LDA','IFM','Graph'])$('co'+k+'Fields').parentElement.hidden=!checked('co'+k)
   };
   toggle();for(const id of ['coIFMModel','coIFMMethod','coLDA','coIFM','coGraph'])change(id,toggle)
  }
  bind('coBack',()=>goStep(0));bind('coTemplate',()=>$('coJSON').click());
  $('coJSON').onchange=async()=>{
   try{
    let cfg=JSON.parse(await $('coJSON').files[0].text());
    if(!['1.0.0','1.1.0'].includes(cfg.version)||cfg.kind!==s.kind||!Array.isArray(cfg.scopes)||!Array.isArray(cfg.families))throw Error('Select a version 1.0 or 1.1 recipe from this input type.');
    const orig=state.cfg;
    try{state.cfg={...orig,...cfg};state.model=null;goStep(1)}catch(e){state.cfg=orig;goStep(1);throw Error('This recipe could not be loaded.')}
    toast('Review group labels, ROI codes, source roles and model inputs before running.')
   }catch(e){fail(e)}
  };
  bind('coRun',generate);bind('coBottom',generate)
 }
 async function generate(){
  const s=state.study,q=state.cfg;
  const cfg={mode:val('coMode'),a:val('coA'),b:val('coB'),timepoint:val('coVisit'),repeat:val('coRepeat'),
   primary:val('coSource'),sensitivity:checked('coSensitivity'),min_cells:num('coMin'),scopes:checkedValues('scopes'),
   volcano:checked('coVolcano'),figures:checked('coFigures')};
  state.prior=val('coPrev');
  if(s.kind==='summary')cfg.families=checkedValues('families');
  else{
   const list=id=>val(id).split(',').map(s=>s.trim()).filter(Boolean);
   Object.assign(cfg,{markers:list('coMarkers'),roi:val('coROI'),qc:checked('coQC'),lda:checked('coLDA'),
    ifm:checked('coIFM'),graph:checked('coGraph'),topics:num('coTopics'),window:num('coWindow'),
    lda_markers:list('coVocabulary'),phenotype:val('coPheno'),distance:num('coDistance'),permutations:num('coPerm')});
   if(cfg.lda&&$('coFitted').files.length)state.model=await rawFile($('coFitted').files[0]);
   if(cfg.lda&&q.usesFrozenLDA&&!state.model)throw Error('This recipe uses frozen topics. Attach fitted.npz to reproduce it.');
   if(cfg.ifm){
    const f={model:val('coIFMModel'),regions:'column',column:val('coIFMCol'),ct:val('coCT'),im:val('coIM'),method:val('coIFMMethod')};
    if(!f.column)throw Error('Choose a compartment column in IFM settings, or disable immune scoring.');
    if(f.model==='custom')f.terms=[0,1,2,3].map(i=>({marker:val('coTerm'+i),region:val('coComp'+i)}));
    else f.markers=Object.fromEntries(modelKeys.map((k,i)=>[k,val('coIFMGate'+i)]).filter(([,v])=>v));
    if(f.method==='frozen'){
     const source=$('coRef').files[0];f.reference=source?JSON.parse(await source.text()):q.ifm_config?.reference;
     if(!f.reference)throw Error('Select reference.json for frozen IFM scores.')
    }
    cfg.ifm_config=f
   }
  }
  await busy('Generating cohort report…',async()=>{
   const entry=await api({action:'cohort_run',settings:cfg,token:s.token,previous:state.prior,
    lda_model:cfg.lda?state.model?.data:null});
   state.history.unshift(entry);state.selected=entry.id;state.page=0;
   state.cfg={...q,...entry.recipe};goStep(2)
  })
 }
 function preview(host){
  const r=run();
  host.innerHTML='<div class="bar">'+title('Report preview',types[r.recipe.kind]+' · Run '+r.id+' · '+r.tests+' results')+
   '<div class="row">'+btn('coSettings','Recipe')+btn('coDataZip','Coded tables')+(r.figures?btn('coPlates','Figures'):'')+
   btn('coPDF','Save PDF','primary')+'</div></div>'+
   '<div class="co-view"><div class="co-plate"><div class="co-pager">'+btn('coPrevPage','‹ Previous','flat')+
   '<select aria-label="Page" id="coPage">'+opt(r.pages.map((v,i)=>[i,'Page '+(i+1)+' of '+r.pages.length]),state.page)+'</select>'+
   btn('coNextPage','Next ›','flat')+'</div><img id="coPreview" alt="Current report page"></div>'+
   '<div class="stack"><div class="panel stack"><h2>Included in this run</h2>'+
   r.counts.map(c=>'<div><b>'+esc(c.group)+'</b><br>'+fmt(c.patients)+' patients · '+fmt(c.slides)+' slides<br><span class="small">'+fmt(c.cells)+' cells</span></div>').join('')+
   '<div class="small">'+esc(r.created)+'</div></div>'+
   r.changes.map(t=>'<div class="tip">'+esc(t)+'</div>').join('')+
   r.warnings.map(t=>'<div class="warning">'+esc(t)+'</div>').join('')+
   '<div class="panel stack"><h3>Before sharing</h3><p class="small">Review labels, patient dots and small groups in the PDF. Keep the ZIP private. Coded values may still be linkable.</p>'+
   btn('coEdit','Back to comparisons')+btn('coNew','Choose another cohort','flat')+'</div></div></div>';
  window.renderCsvDownloads(host,r);
  const turn=i=>{
   if(i<0||i>=r.pages.length)return;
   state.page=i;$('coPreview').src='file/'+r.pages[i];$('coPage').value=String(i);
   $('coPrevPage').disabled=i===0;$('coNextPage').disabled=i===r.pages.length-1
  };
  turn(state.page);bind('coPrevPage',()=>turn(state.page-1));bind('coNextPage',()=>turn(state.page+1));change('coPage',()=>turn(num('coPage')));
  for(const [id,key] of [['coPDF','report'],['coSettings','settings'],['coDataZip','data'],['coPlates','figures']])
   if($(id))bind(id,()=>download(r[key]));
  bind('coEdit',()=>goStep(1));bind('coNew',()=>goStep(0))
 }
 window.renderCohort=host=>{
  const h=state.history;
  $('rail').innerHTML='<div class="cap">Report workflow</div><div class="co-steps">'+
   stepNames.map((t,i)=>'<button class="railItem '+(state.step===i?'active':'')+'" data-step="'+i+'" '+(i===1&&!state.study||i===2&&!run()?'disabled':'')+'><b>'+(i+1)+'</b>'+esc(t)+'</button>').join('')+'</div><hr>'+
   '<div class="cap">Session runs</div>'+(h.length?h.map(r=>'<button class="railItem '+(r===run()&&state.step===2?'active':'')+'" data-run="'+r.id+'"><span>'+esc(types[r.recipe.kind])+'<br><small>'+r.id+' · '+r.pages.length+' pages</small></span></button>').join(''):'<p class="small">Completed reports appear here until you close the session.</p>')+
   '<hr><p class="tiny">Mosaic Report 1.1.0<br>Local analysis · Research use</p>';
  $('rail').querySelectorAll('[data-step]').forEach(el=>el.onclick=()=>goStep(Number(el.dataset.step)));
  $('rail').querySelectorAll('[data-run]').forEach(el=>el.onclick=()=>{state.selected=el.dataset.run;state.page=0;goStep(2)});
  host.innerHTML='<section class="co-shell"><div hidden id="coError" class="warning" role="alert"></div><div id="coBody" class="stack"></div></section>';
  [cohort,comparisons,preview][state.step]($('coBody'))
 }
})();
