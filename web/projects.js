'use strict';
// Project files are local snapshots. The server owns the tables and generated
// files. The browser stores only structured settings and references to them.
(()=>{
 const extension='.mosaic-report',chunk=4*1024**2;
 let projectName='',stale=new Set();
 function setName(name=''){
  projectName=name.replace(/\.mosaic-report$/i,'');
  document.title=projectName?projectName+' · Mosaic Report':'Mosaic Report';
  $('project').title=projectName||'Open or save a project'
 }
 function confirmReplace(){
  const work=projectName||M.sections.some(s=>!s.demo||s.logs.length)||M.selected.size||panels.length||
   M.advanced||M.ifm||lastRun||projectReports.hasWork();
  return !work||confirm('Replace the current workspace? Changes since your last project download will be lost.')
 }
 async function save(name){
  name=name.trim().replace(/\.mosaic-report$/i,'');
  if(!name)throw Error('Enter a project name.');
  await busy('Saving project…',async()=>{
   const ui={version:1,active:M.meta?.id||null,tab:activeTab,scope,qcFilter,
    selected:Array.from(M.selected),selectionLabel,left,right,tool,panels,spatialForm,lastRun,patientResults:M.patientResults,
    figures:projectFigures.snapshot(),...await projectReports.snapshot()};
   const file=await api({action:'project_save',name,ui});
   download(file);setName(file.name);closeModal();
   toast('Downloading '+file.name+'. Keep the project file private.')
  })
 }
 async function replace({state,ui={},name,tutorial,stale:changed=[]}){
  if(!Array.isArray(state?.sections)||!ui||typeof ui!=='object'||(name&&ui.version!==1))
   throw Error('This project is incomplete or incompatible.');
  stale=new Set(changed);
  // Restore after loading the active table and before drawing a single view.
  // New projects use the same path with empty settings.
  await sync(state,ui.active,true,()=>{
   scope=M.meta&&M.cols[ui.scope]?ui.scope:'';
   qcFilter=M.meta&&M.cols.QC_Status&&['Pass','Review','Fail'].includes(ui.qcFilter)?ui.qcFilter:'';
   if(M.meta){
    setRows();
    const selected=new Set(Array.isArray(ui.selected)?ui.selected:[]);
    M.selected=new Set(M.rows.filter(i=>selected.has(i)));
    if(ui.left?.kind)left=ui.left;
    if(ui.right?.kind)right=ui.right
   }else{M.numeric=[];left={};right={}}
   selectionLabel=ui.selectionLabel||'';
   tool=['box','lasso','pan'].includes(ui.tool)?ui.tool:'box';
   M.patientResults=Array.isArray(ui.patientResults)?ui.patientResults:null;
   fileQueue=[];panels=Array.isArray(ui.panels)?ui.panels:[];
   spatialForm=ui.spatialForm||null;lastRun=ui.lastRun||null;
   projectFigures.reopen(ui.figures||{});
   projectReports.reopen(ui,tutorial);
   activeTab=tabs.includes(ui.tab)&&(M.meta||ui.tab==='Data')?ui.tab:'Report';
   setName(name)
  });
  $('workspace').scrollTop=0;
  const warning=stale.size?' Inputs changed for '+stale.size+(stale.size===1?' saved run.':' saved runs.')+' Check previews before sharing.':'';
  toast(name?'Opened '+projectName+'.'+warning:'New project started.')
 }
 async function open(file){
  if(!file)return;
  if(!file.name.toLowerCase().endsWith(extension)||!file.size)throw Error('Choose a .mosaic-report project file.');
  if(file.size>2*1024**3)throw Error('Choose a project file of at most 2 GiB.');
  if(!confirmReplace())return;
  await busy('Opening project…',async()=>{
   const {token}=await api({action:'project_begin'});
   try{
    for(let offset=0;offset<file.size;offset+=chunk){
     const {data}=await rawFile(file.slice(offset,offset+chunk));
     await api({action:'project_chunk',token,offset,data})
    }
    await replace(await api({action:'project_open',token}))
   }catch(e){
    await api({action:'project_cancel',token}).catch(()=>{});
    throw e
   }
  })
 }
 window.projectStatus=async id=>{
  const box=$('projectStale');
  const update=()=>{
   box.hidden=!stale.has(id);
   box.textContent=box.hidden?'':'Inputs changed. This preview shows saved results. Rebuild the report before sharing it.'
  };
  update();
  try{
   const status=await api({action:'project_status',runs:[id]});
   if(!box.isConnected)return;
   if(status.stale.includes(id))stale.add(id);else stale.delete(id);
   update()
  }catch{
   if(box.isConnected&&box.hidden){
    box.hidden=false;
    box.textContent='Could not verify the inputs for this preview. Check the report before sharing it.'
   }
  }
 };
 call('project',()=>{
  modal('Project',
   input('projectName','Project name',projectName||'Untitled','text','autocomplete="off" maxlength="80"')+
   '<div class="small">Save downloads a new .mosaic-report file with your data, settings, drafts, reports and tutorial progress. Open it to continue later.</div>'+
   '<div class="warning">Keep projects private. Files can contain raw cell data, original labels and patient identifiers.</div>'+
   '<div class="split"><div class="row">'+btn('projectNew','New','flat')+btn('projectOpen','Open…')+
   '<input id="projectFile" hidden type="file" accept=".mosaic-report" aria-label="Open project"></div>'+
   '<div class="row">'+btn('projectSaveAs','Save as…')+btn('projectSave','Save','primary')+'</div></div>');
  call('projectSave',()=>save(val('projectName')));
  call('projectSaveAs',()=>{
   const name=prompt('Save a copy as',val('projectName')+' copy');
   if(name!==null)return save(name)
  });
  call('projectOpen',()=>$('projectFile').click());
  change('projectFile',()=>{
   const file=$('projectFile').files[0];
   $('projectFile').value='';
   return open(file)
  });
  call('projectNew',()=>{
   if(confirmReplace())return busy('Starting a new project…',async()=>replace(await api({action:'project_new'})))
  })
 })
})();
