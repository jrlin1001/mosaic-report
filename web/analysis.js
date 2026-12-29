'use strict';
function renderData(h){
 const slides=new Set(M.sections.map(m=>JSON.stringify([m.dataset,m.slideName]))),datasets=new Set(M.sections.map(s=>s.dataset));
 h.innerHTML='<div class="bar">'+title('Data','One table per physical section or core. Analysis stays on this computer.')+'<div class="row">'+btn('demo','Exemplar batch')+btn('import','Import tables','primary')+'</div></div>'+
 '<div class="stack"><div class="four">'+[['Datasets',datasets.size],['Slides',slides.size],['Sections',M.sections.length],['Cells',M.sections.reduce((a,s)=>a+s.n,0)]].map(([k,n])=>'<div class="panel"><div class="cap">'+k+'</div><div class="metric">'+fmt(n)+'</div></div>').join('')+'</div>'+
 '<div class="panel"><div class="split"><h3>Batch manifest</h3>'+btn('csvManifest','Save manifest','mini')+'</div><p class="small">Select a section to explore it. Set the physical scale and LDA training role under Edit.</p>'+
 '<div class="tablebox"><table><thead><tr>'+['Dataset','Slide / section','Cells','Patient','Cohort','X and Y','µm per unit','LDA role',''].map(c=>'<th>'+c+'</th>').join('')+'</tr></thead><tbody>'+
 M.sections.map(s=>'<tr '+(s.id===M.meta.id?'class="selected"':'')+'><td>'+esc(s.dataset)+'</td><td><button class="flat" data-open="'+s.id+'">'+esc(s.slideName)+' / '+esc(s.section)+'</button></td><td>'+fmt(s.n)+'</td><td>'+esc(s.patient||'—')+'</td><td>'+esc(s.cohort||'—')+'</td><td>'+esc(s.x&&s.y?s.x+', '+s.y:'Unmapped')+'</td><td>'+esc(s.um_per_unit||'Unknown')+'</td><td>'+esc(s.role)+'</td><td><button data-edit="'+s.id+'">Edit</button></td></tr>').join('')+'</tbody></table></div></div>'+
 (M.meta?'<div class="panel"><div class="bar"><h2>'+esc(M.meta.slideName)+'</h2><div class="row">'+btn('join','Join columns')+btn('roi','Import regions')+btn('dataQC','QC')+btn('openSec','Explore','primary')+'</div></div><p class="small">'+esc(M.meta.columns.length)+' columns  ·  '+esc(M.meta.columns.join(', '))+'</p>'+M.meta.logs.slice().reverse().map(t=>'<div class="tiny">'+esc(t)+'</div>').join('')+'</div>':'')+
 (M.sections.some(s=>s.demo)?'<div class="tip"><strong>Demo batch</strong> · Copies of MCMICRO Exemplar-001 repeat the original cell IDs and positions. Use them to test analysis and model reuse. They represent one field and one sample.</div>':'')+'</div>';
 call('demo',demoDlg);call('import',importDlg);
 call('csvManifest',()=>{
  const keys=['dataset','slideName','section','path','x','y','um_per_unit','role','units','patient','sample','cohort','timepoint'];
  const rows=[keys,...M.sections.map((m,i)=>keys.map(k=>k==='path'?'section-'+String(i+1).padStart(3,'0')+'.csv':m[k]))];
  const url=URL.createObjectURL(new Blob([rows.map(r=>r.map(t=>'"'+String(t??'').replaceAll('"','""')+'"').join(',')).join('\r\n')],{type:'text/csv'}));
  const a=document.createElement('a');a.href=url;a.download='manifest.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),5000)
 });
 h.querySelectorAll('[data-open]').forEach(b=>b.onclick=guard(async()=>{activeTab='Explore';await busy('Opening section…',()=>sync({sections:M.sections,reports:report},b.dataset.open))}));
 h.querySelectorAll('[data-edit]').forEach(b=>b.onclick=()=>editDlg(M.sections.find(s=>s.id===b.dataset.edit)));
 if(M.meta){call('join',()=>addDlg('join'));call('roi',()=>addDlg('roi'));call('dataQC',qcDlg);call('openSec',()=>go('Explore'))}
}
const fields={dataset:'Dataset',slideName:'Slide name',section:'Section or core',patient:'Patient ID',sample:'Sample ID',cohort:'Cohort',timepoint:'Time point',x:'X coordinate',y:'Y coordinate',um_per_unit:'µm per coordinate unit',role:'LDA role',units:'Coordinates'};
function editDlg(m){
 modal('Section details','<div class="two">'+Object.entries(fields).map(([k,t])=>k==='x'||k==='y'?sel('e'+k,t,[['','Auto'],...m.columns],m[k]):k==='role'?sel('erole',t,[['train','Train and apply'],['apply','Apply only']],m.role):k==='units'?sel('eunits',t,[['px','Pixels'],['um','Micrometers']],m.units):input('e'+k,t,m[k]||'')).join('')+'</div><div class="row">'+btn('remove','Remove section','warn')+'<div class="grow"></div>'+btn('saveMeta','Save changes','primary')+'</div>');
 call('saveMeta',()=>action({action:'edit',id:m.id,meta:Object.fromEntries(Object.keys(fields).map(k=>[k,val('e'+k)]))}));
 call('remove',async()=>{if(confirm('Remove this in-memory section and its unsaved results? Source files are unchanged.')){
  await action({action:'remove',ids_sections:[m.id]});panels=panels.filter(p=>p.id!==m.id)
 }})
}
async function loadFiles(payload){
 if(payload.replace&&M.sections.some(m=>!m.demo||m.logs.length)&&!confirm('Replace the current session? Export any results you want to keep first.'))return;
 await busy('Reading tables and validating cell IDs…',async()=>{let result=await api({action:'load',...payload});if(payload.replace){panels=[];lastRun=null}activeTab='Data';await sync(result,result.active,true)})
}
function demoDlg(){
 modal('Exemplar-001 batch','<p>Generate independent copies of the same measurements, gates, four ROIs and embedding. Train LDA on the first section and apply it to the remaining copies.</p>'+input('copies','Sections including the original',3,'number','min="1" max="30"')+'<div class="small">Replaces the current session. Copies retain cell IDs and use a shared demo patient ID.</div>'+btn('loadDemo','Load Exemplar batch','primary'));
 call('loadDemo',()=>loadFiles({copies:num('copies'),replace:true}))
}
function importDlg(){
 const onlyDemo=M.sections.every(s=>s.demo&&!s.logs.length);
 modal('Import cell tables','<div class="two">'+input('files','CSV or TSV tables','','file','multiple accept=".csv,.tsv"')+input('folder','Or choose a folder','','file','webkitdirectory multiple')+'</div>'+
 '<div id="fileStatus" class="tip">One table per coordinate frame. A folder with manifest.csv uses its file mappings.</div>'+
 input('manifest','Optional manifest CSV','','file','accept=".csv"')+
 '<div class="two">'+input('dataset','Default dataset','Imported')+input('idCol','ID column (blank for automatic detection)')+
 sel('units','Coordinate units',[['px','Pixels'],['um','Micrometers']],'px')+input('scale','µm per pixel (optional)','','number','min="0" step="any"')+'</div>'+
 '<details><summary>Manifest and column mapping</summary><p class="small">A manifest needs a path column. Optional fields include dataset, slideName, section, sample, patient, cohort, timepoint, role (train or apply), x, y, units (px or um), um_per_unit and id_column. Select all referenced files as well. The app reads only files you choose.</p></details>'+
 check('replace','Replace current session',onlyDemo)+btn('readFiles','Import','primary'),true);
 fileQueue=[];
 function gather(key){fileQueue=Array.from($(key).files).filter(f=>/\.(csv|tsv)$/i.test(f.name));$('fileStatus').textContent=fileQueue.length+' delimited files selected · '+fileQueue.slice(0,4).map(f=>f.name).join(', ')}
 change('files',()=>gather('files'));change('folder',()=>gather('folder'));
 call('readFiles',async()=>{
  const mf=$('manifest').files[0]||fileQueue.find(f=>f.name.toLowerCase()==='manifest.csv');
  const skip=f=>f===mf||f.name.toLowerCase()==='manifest.csv';
  const list=fileQueue.filter(f=>!skip(f));
  if(!list.length)throw Error('Choose at least one measurement table.');
  let rows=mf?(await api({action:'manifest',file:await rawFile(mf)})).rows:list.map(f=>({path:f.webkitRelativePath||f.name}));
  const files=[];
  for(const row of rows){
   const path=String(row.path||'').replaceAll('\\','/').replace(/^\.\//,'');
   let hits=list.filter(f=>[f.name,f.webkitRelativePath,f.webkitRelativePath?.split('/').slice(1).join('/')].filter(Boolean).includes(path));
   if(!hits.length&&path)hits=list.filter(f=>f.name===path.split('/').pop());
   if(hits.length!==1)throw Error('Choose one matching file for '+(path||'each manifest path')+'.');
   const meta={dataset:val('dataset'),units:val('units'),um_per_unit:val('scale'),id_column:val('idCol'),...row};
   files.push({...await rawFile(hits[0]),meta});
  }
  await loadFiles({files,replace:checked('replace')})
 })
}
function addDlg(kind){
 const join=kind==='join';
 modal(join?'Join by cell ID':'Import ROI geometry',input('attachment',join?'CSV or TSV for current section':'Mosaic ROI CSV, GeoJSON or QuPath GeoJSON','','file')+
 (join?input('joinKey','Cell ID column (optional)')+input('joinCols','Columns, comma-separated (blank for all new fields)'):'<div class="small">Use original coordinates matching this section. For a membership table, use Join columns instead.</div>')+
 '<div class="tip">'+esc(M.meta.slideName)+' · retains all '+fmt(M.meta.n)+' original rows</div>'+btn('attach','Add to section','primary'));
 call('attach',async()=>action({action:kind,file:await rawFile($('attachment').files[0]),ids_sections:activeOnly(),key:val('joinKey'),columns:val('joinCols').split(',').map(c=>c.trim()).filter(Boolean)}))
}
function exportDlg(){
 modal('Export data','<p class="small">Save before closing. Source files stay unchanged.</p>'+btn('exportBatch','Entire batch · ZIP','primary')+btn('exportOne','Current section · CSV')+btn('exportSelected','Selected cells · CSV')+btn('exportGates','Current gate rules · JSON')+
 '<div class="small">The batch includes augmented tables, a manifest, population definitions and the most recent spatial run. Export figures from the Figures tab.</div>');
 $('exportSelected').disabled=!M.selected.size;
 for(const [key,mode] of Object.entries({exportBatch:'all',exportOne:'cells',exportSelected:'cells',exportGates:'gates'})){
  call(key,async()=>{closeModal();await action({action:'export',mode,ids_sections:mode==='all'?chosen('all'):activeOnly(),ids:key==='exportSelected'?[...M.selected].map(i=>M.cols.CellID[i]):null},'Exporting data…')})
 }
}
function help(){
 modal('Mosaic Analyze · 0.1.0','<p>Open Data to import tables and edit section metadata. Select the section at left, or open it from Data.</p><p>In Explore, brush or lasso cells. Shift adds and Alt subtracts. Set a population filter separately to restrict the analysis scope.</p><p>Use Populations for gates, labels and phenotypes. Spatial runs on full sections unless a filter is chosen. Pin plots to Figures and save your exports before stopping.</p><p class="small">All measurements stay on your computer. The example gates and repeated fields demonstrate software behavior. The launcher is unsigned.</p>'+btn('stopServer','Stop local session','warn'));
 call('stopServer',async()=>{if(confirm('Stop now? Unsaved data in this session will be lost.')){await api({action:'quit'});closeModal();document.body.innerHTML='<div class="empty">Session closed. You can close this tab.</div>'}})
}
call('closeDialog',closeModal);call('export',exportDlg);call('help',help);
$('dialog').addEventListener('cancel',e=>{if(busyDepth)e.preventDefault()});
guard(async()=>busy('Opening Mosaic Analyze…',async()=>{
 let state=await api({action:'state'});
 if(!state.sections.length)state=await api({action:'load',copies:3,replace:true});
 await sync(state)
}))();
