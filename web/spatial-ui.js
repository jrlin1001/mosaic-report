// One spatial recipe per batch. Section-specific overrides never change the LDA vocabulary.
function spatialTab(host) {
  const methods = {area:'kNN areas',clusters:'Cell clusters',neighbors:'Neighborhoods',lda:'Spatial LDA'};
  const available = M.meta.columns, binary = binaries();
  const candidate = binary.filter(c=>!/^ROI|^Group\d|^QC_|^tied$/.test(c));
  const match = (...names)=>names.find(name=>available.includes(name)) || '';
  const groupFeatures = binary.filter(c=>/^Group\d+$/.test(c)).sort((a,b)=>+a.slice(5)-+b.slice(5));
  const area = match('CKp','panCKp','ECADp',candidate[0]);
  const cluster = match('CD20p','CD45p',candidate.find(x=>x!==area),area);
  const defaults = () => ({
    target:'all', selected:chosen('all'), filter:'', model:null, map:'', topic:1,
    settings:{
      methods:Object.keys(methods).filter(k=>M.meta.demo || (k==='area'?area:k==='lda'?candidate.length>1:cluster)),
      area_gate:area, k:25, cutoff:.5, border_um:100, area_name:'Region', save_dist:true,
      cluster_gate:cluster, link_um:50, size_cutoff:5, cluster_name:'ClusterID',
      source:cluster, target:area, phenotype:match('Phenotype','ClusterAnnotation','Cluster','CellType'),
      radius_um:20, neighbors_k:10, window_um:200, n_topics:16, seed:42,
      features:groupFeatures.length?groupFeatures:candidate.filter(c=>!c.endsWith('pECADp')), overrides:{}
    }
  });
  if (!spatialForm) {
    spatialForm=defaults();
    if (report.summary?.length && lastRun?.ids_sections?.includes(M.meta.id)) {
      spatialForm.settings=structuredClone(lastRun.settings);
      spatialForm.filter=lastRun.filter || '';
      spatialForm.model=lastRun.modelFile || null;
    }
  }
  const f=spatialForm, s=f.settings;
  const targetIds=()=>f.target==='picked'?f.selected.filter(id=>M.sections.some(a=>a.id===id)):chosen(f.target);
  const included=M.sections.filter(a=>targetIds().includes(a.id));
  const train=included.filter(a=>a.role==='train').length;
  const settingsFor=id=>({...s,...s.overrides[id]});
  const hasLda=s.methods.includes('lda'), reuse=hasLda && !!f.model;
  const current=(report.summary || []).find(row=>row.id===M.meta.id);
  const weights=report.topic_weights || [];
  const complete=report.ids || [];
  const skip=report.skipped || [];
  const names=[...new Set([...binary,...M.numeric.filter(c=>!['CellID',M.meta.x,M.meta.y].includes(c))])];
  const sectionName=a=>[a.dataset,a.slideName,a.section].join(' / ');
  const rows=(header,body)=>'<div class="tablebox"><table><thead><tr>'+header.map(c=>'<th>'+esc(c)+'</th>').join('')+
    '</tr></thead><tbody>'+body.join('')+'</tbody></table></div>';
  const nonempty=v=>v!=='' && v!=null && Number.isFinite(+v);
  const count=v=>nonempty(v)?fmt(v):'—';
  const pct=v=>nonempty(v)?(+v*100).toFixed(1)+'%':'—';
  const labels={area_gate:'Area marker or gate', k:'k (including self)', cutoff:'Positive fraction >',
    border_um:'Outer border < µm',area_name:'Area column',save_dist:'Keep TDist (µm)',
    cluster_gate:'Cluster marker or gate', link_um:'Link distance ≤ µm',size_cutoff:'Keep size > cells',
    cluster_name:'Cluster column', source:'Source gate', target:'Target gate',radius_um:'Radius in µm',
    neighbors_k:'k other cells',phenotype:'Phenotype column',window_um:'Window side in µm',n_topics:'Number of topics',seed:'Random seed'};
  const keys={
    area:['area_gate','area_name','k','cutoff','border_um','save_dist'],
    clusters:['cluster_gate','cluster_name','link_um','size_cutoff'],
    neighbors:['source','target','radius_um','neighbors_k','phenotype'],
    lda:['window_um','n_topics','seed']
  };
  const notes={
    area:'A marker above zero is positive. A cell enters the area (1) when its k-neighbor positive fraction exceeds the cutoff. Exterior cells with a distance above zero and below the border limit are border (2). Others are 0. TDist is −1 inside or if no area exists.',
    clusters:'Connect positive cells at or below the link distance. Keep each connected group strictly larger than the size cutoff. IDs restart in each section. Zero marks all other cells.',
    neighbors:'Measure source-to-target distances and calculate counts and fractions for all cells. Exclude the focal cell by ID. Distances with no other target and fractions for empty neighborhoods stay blank. Unlabeled cells contribute to the denominator.',
    lda:'Sum selected counts in four square grids offset by half a window. Fit one shared model on training sections and apply it to all included sections. Exclude zero-count windows from voting. Ties use the lowest topic ID.'
  };
  function control(key,value,cols,prefix='sp_') {
    const id=prefix+key;
    if (['area_gate','cluster_gate','source','target','phenotype'].includes(key)) {
      const choices=cols || (key==='phenotype'?available:names);
      return sel(id,labels[key],[['',key==='phenotype'?'None':'Choose a column'],...new Set([...choices,...(value?[value]:[])])],value);
    }
    if (key==='save_dist') return check(id,labels[key],value);
    if (key.endsWith('_name')) return input(id,labels[key],value);
    const integer=['k','neighbors_k','size_cutoff','seed','n_topics'].includes(key);
    const min=['cutoff','border_um','size_cutoff','seed'].includes(key)?0:integer?1:0.000001;
    return input(id,labels[key],value,'number','required min="'+min+'" step="'+(integer?'1':'any')+'"'+(key==='cutoff'?' max="1"':''));
  }
  function read(keys,prefix='sp_') {
    const values={};
    for(const key of keys){
      const field=$(prefix+key);
      if (!field.reportValidity()) throw Error('Check '+labels[key]+'.');
      values[key]=field.type==='checkbox'?field.checked:field.type==='number'?field.valueAsNumber:
        field.tagName==='SELECT'?field.value:field.value.trim();
      if (!values[key] && (key.endsWith('_name') || key.endsWith('_gate'))) throw Error('Choose '+labels[key].toLowerCase()+'.');
    }
    return values;
  }
  function configure(name) {
    const lda=name==='lda', selected=s.features.slice();
    const featureChoices=[...new Set([...selected,...names])];
    modal(methods[name],'<div class="small">'+esc(notes[name])+'</div><div class="'+(lda?'three':'two')+'">'+
      keys[name].map(k=>control(k,s[k])).join('')+'</div>'+
      (lda?sel('spFit','Model',[['fit','Fit on training sections'],['apply','Apply saved model to every section']],f.model?'apply':'fit')+
        '<div class="stack" id="spLoad"><label>Saved Mosaic model (.npz)<input type="file" id="spModelFile" accept=".npz"></label>'+
        '<div class="small">'+(f.model?esc(f.model.name)+' · ':'')+'Match the original window size, topic count and feature order.</div></div>'+
        '<div class="split"><b id="spFeatN"></b><div class="row">'+btn('spUseCalls','Gates','mini')+btn('spClear','Clear','mini')+'</div></div>'+
        '<div class="checklist">'+featureChoices.map((c,i)=>check('spFeat'+i,c,selected.includes(c))).join('')+'</div>'+
        '<label>Ordered features · one column per line<textarea id="spOrder" rows="4">'+esc(selected.join('\n'))+'</textarea></label>'+
        '<div class="tiny">Use binary calls or nonnegative integer counts. The order applies to every section.</div>':'')+
      '<div class="row right">'+btn('spCancel','Cancel')+btn('spApply','Save settings','primary')+'</div>',lda);
    call('spCancel',closeModal);
    if (lda) {
      const toggle=()=>$('spLoad').hidden=val('spFit')!=='apply';
      change('spFit',toggle);toggle();
      const refresh=()=>{
        $('spFeatN').textContent=selected.length+' LDA features';
        featureChoices.forEach((c,i)=>$('spFeat'+i).checked=selected.includes(c));
      };
      const set=arr=>{selected.splice(0,selected.length,...arr);$('spOrder').value=selected.join('\n');refresh()};
      featureChoices.forEach((c,i)=>change('spFeat'+i,()=>set(checked('spFeat'+i)?[...selected,c]:selected.filter(x=>x!==c))));
      $('spOrder').oninput=()=>{selected.splice(0,selected.length,...val('spOrder').split(/\r?\n/).map(x=>x.trim()).filter(Boolean));refresh()};
      call('spUseCalls',()=>set(candidate));call('spClear',()=>set([]));refresh();
    }
    call('spApply',async()=>{
      const next=read(keys[name]);
      if (name==='neighbors' && !!next.source!==!!next.target) throw Error('Select both a source and a target, or leave both blank.');
      if(lda){
        if(!selected.length || new Set(selected).size!==selected.length) throw Error('Choose distinct LDA feature columns.');
        const model=val('spFit')==='apply'?($('spModelFile').files[0]||f.model):null;
        if (val('spFit')==='apply' && !model) throw Error('Choose a fitted .npz model.');
        f.model=model instanceof File?await rawFile(model):model;next.features=selected;
      }
      Object.assign(s,next);closeModal();render()
    });
  }
  function setup(){
    const fields=['area_gate','k','cutoff','border_um','cluster_gate','link_um','size_cutoff','radius_um','neighbors_k','source','target','phenotype'];
    modal('Sections and LDA roles',
      '<div class="split"><span class="small">Train contributes to the shared model. Apply uses the model without refitting.</span>'+
      '<div class="row">'+btn('spAll','Select all','mini')+btn('spNone','Clear','mini')+'</div></div>'+
      '<div class="stack" style="max-height:55vh;overflow:auto">'+M.sections.map((a,i)=>{
        const cfg=settingsFor(a.id);
        return '<div class="panel stack"><div class="split">'+check('spInclude'+i,sectionName(a),targetIds().includes(a.id))+
          '<div class="row"><span class="small">'+fmt(a.n)+' cells · '+(a.um_per_unit?esc(a.um_per_unit)+' µm/unit':'uncalibrated')+'</span>'+
          sel('spRole'+i,'',[['train','Train'],['apply','Apply']],a.role)+'</div></div>'+
          '<details><summary>Section overrides'+(s.overrides[a.id]?' · customized':'')+'</summary>'+
          '<div class="three">'+fields.map(k=>control(k,cfg[k],a.columns,'spO'+i+'_')).join('')+'</div>'+
          '<div class="tiny">Only values that differ from the common settings are saved.</div></details></div>'
      }).join('')+'</div><div class="row right">'+btn('spClosePick','Cancel')+btn('spConfirmPick','Use sections','primary')+'</div>',true);
    const all=v=>M.sections.forEach((a,i)=>$('spInclude'+i).checked=v);
    call('spAll',()=>all(true));call('spNone',()=>all(false));call('spClosePick',closeModal);
    call('spConfirmPick',async()=>{
      const selected=[], edits=[], overrides={};
      M.sections.forEach((a,i)=>{
        if (checked('spInclude'+i))selected.push(a.id);
        const role=val('spRole'+i);
        if (role!==a.role)edits.push({action:'edit',id:a.id,meta:{role}});
        const values=read(fields.filter(k=>!k.endsWith('_gate') || val('spO'+i+'_'+k)), 'spO'+i+'_');
        for(const k of fields)if(k in values && values[k]!==s[k])(overrides[a.id]??={})[k]=values[k];
      });
      if (!selected.length)throw Error('Select one or more sections.');
      f.selected=selected;f.target=selected.length===M.sections.length?'all':'picked';s.overrides=overrides;
      if (edits.length) await busy('Saving LDA roles…',async()=>{
        let result;for(const edit of edits) result=await api(edit);
        await sync(result,M.meta.id)
      });
      else {closeModal();render()}
    })
  }
  const details={
    area:(s.area_gate||'Choose a gate')+'  ·  k = '+s.k+'  ·  > '+pct(s.cutoff)+'  ·  '+s.border_um+' µm border',
    clusters:(s.cluster_gate||'Choose a gate')+'  ·  ≤ '+s.link_um+' µm  ·  > '+s.size_cutoff+' cells',
    neighbors:(s.source&&s.target?s.source+' → '+s.target:s.phenotype||'All cells')+'  ·  '+s.radius_um+' µm  ·  k = '+s.neighbors_k,
    lda:s.features.length+' features  ·  '+s.window_um+' µm  ·  '+s.n_topics+' topics'
  };
  const maps=[], seen=new Set();
  function mapChoice(column, label, mode){
    if (column && M.cols[column] && !seen.has(column) && M.cols[column].some(x=>x!=null)){
      maps.push([column,label,mode]);seen.add(column)
    }
  }
  if(current && complete.includes(M.meta.id)){
    if(nonempty(current.n_topics))mapChoice('final_topics','Spatial topics',12);
    mapChoice(current.area_name,'kNN areas',5);
    mapChoice(current.cluster_name,'Cell clusters',12);
    for(const [col,label] of [['NearestTarget_um','Target distance (µm)'],['RadiusCount','Neighbors in radius'],
        ['RadiusTargetFraction','Target fraction · radius'],['KNNTargetFraction','Target fraction · kNN'],['vote_count','LDA vote support']])
      mapChoice(col,label,7);
  }
  const activeSettings=settingsFor(M.meta.id);
  for(const name of [activeSettings.area_gate,activeSettings.cluster_gate,...binary.slice(0,2)])
    mapChoice(name,name,binary.includes(name)?8:7);
  const selectedMap=maps.find(v=>v[0]===f.map)||maps[0];
  const plot=selectedMap && M.meta.x && M.meta.y ? {kind:'map',marker:selectedMap[0],mode:selectedMap[2],palette:'viridis',
    dot_color:'#008677',dot_size:1.6,preview:50000,tool:'box',log:'raw',x:M.meta.x,y:M.meta.y} : null;
  function results(){
    if (!report.summary?.length)return '';
    const summary=rows(['Section','Status','Cells','Area','Border','Clusters','Within radius','Tied votes'],report.summary.map(a=>
      '<tr><td>'+esc(sectionName(a))+'</td><td>'+esc(a.status)+'</td><td>'+count(a.cells)+'</td><td>'+count(a.area_cells)+
      '</td><td>'+count(a.border_cells)+'</td><td>'+count(a.clusters)+'</td><td>'+pct(a.fraction_within)+'</td><td>'+count(a.tied)+'</td></tr>'));
    const problems=skip.length?'<div class="warning"><div class="split"><b>'+skip.length+' skipped steps</b>'+
      btn('spatialRetry','Retry batch','mini')+'</div><div class="scroll">'+skip.map(a=>'<div>'+esc(sectionName(a)+' · '+a.method+' · '+a.reason)+'</div>').join('')+
      '</div>Correct the inputs, then retry using the settings above.</div>':'';
    return '<section class="panel stack" id="spatialResults"><div class="split"><h2>Latest batch <span class="chip">'+complete.length+
      ' of '+report.summary.length+' sections</span></h2><div class="row">'+(weights.length?btn('spatialModel','Save model'):'')+
      (complete.length?reportRunOptions('spReportScope',complete)+reportButton('spatialReport','Add completed analyses from the latest spatial run'):'')+
      btn('spatialExport','Export batch','primary')+'</div></div>'+problems+'<div id="spatialSummary">'+summary+'</div>'+
      (report.neighbors?.some(n=>n.source)?'<div class="tiny">Within radius uses source cells with a valid nearest target. Each section is analyzed independently.</div>':'')+
      (weights.length?topicResults():'')+'</section>';
  }
  function topicResults(){
    const cols=Object.keys(weights[0]).filter(n=>n.startsWith('topic_'));
    if(!cols.includes('topic_'+f.topic))f.topic=1;
    const probs=weights.map(a=>'<tr><td>'+esc(a.feature)+'</td>'+cols.map(key=>{
      const p=+a[key],v=Math.min(1,p/.25);
      return '<td title="'+esc(a.feature+' · '+key+' · '+p.toPrecision(4))+'" style="background:rgba(0,119,109,'+v+');color:'+
        (v>.65?'white':'#1e3a50')+';padding:6px">'+p.toFixed(2)+'</td>'
    }).join('')+'</tr>');
    return '<details><summary>Topic weights · '+weights.length+' features × '+cols.length+' topics</summary>'+
      rows(['Feature',...cols.map(k=>k.slice(6))],probs)+'<div class="tiny">Feature probability given topic. Color saturates at 0.25.</div></details>'+
      '<div class="row">'+btn('spatialHeatmap','+ Topic heatmap')+sel('spTopic','',cols.map(k=>[k.slice(6),'Topic '+k.slice(6)]),f.topic)+
      btn('spatialWords','+ Word cloud')+'<span class="small" id="spLeaders"></span></div>';
  }
  const missing=included.filter(a=>!a.x||!a.y||!a.um_per_unit);
  host.innerHTML='<div class="bar">'+title('Spatial analysis','Run the same analysis across sections. Neighborhoods stay inside each section.')+
    '<div class="row">'+btn('ifmOpen','Immune scores')+btn('spReset','Reset settings','flat')+btn('runSpatial','Run analysis','primary')+'</div></div>'+
    '<div class="stack"><div class="panel stack"><div class="controlrow">'+sel('spTarget','Sections',
      [['all','All sections ('+M.sections.length+')'],['one','Current section'],['picked','Custom selection']],f.target)+
      sel('spFilter','Analyze cells',[['','All cells'],...new Set([...binary,...(f.filter?[f.filter]:[])])],f.filter)+
      btn('spSections','Sections & roles')+'</div><div class="split"><div class="small">'+included.length+' sections · '+
      fmt(included.reduce((n,a)=>n+a.n,0))+' cells before filtering'+(hasLda?(reuse?' · Saved model · '+esc(f.model.name):
      ' · '+train+' train / '+(included.length-train)+' apply'):'')+' · '+Object.keys(s.overrides).length+' overrides</div>'+
      '<span class="tiny">Batch filter is independent of the sidebar.</span></div>'+
      (missing.length?'<div class="warning">Set coordinates and µm/unit in Data for '+missing.length+' section(s). '+btn('spData','Manage data','flat mini')+'</div>':'')+
      '</div><div class="two" style="align-items:stretch"><section class="panel stack"><div class="split"><h3>Methods</h3>'+
      btn('spToggle',s.methods.length===4?'Clear all':'Select all','flat mini')+'</div>'+
      Object.entries(methods).map(([k,label])=>'<div class="split" style="border-top:1px solid var(--line);padding-top:12px"><div class="grow" style="min-width:0">'+
        check('spMethod_'+k,label,s.methods.includes(k))+'<div class="small" style="margin:4px 0 0 22px;overflow-wrap:anywhere">'+esc(details[k])+
        '</div></div>'+btn('spEdit_'+k,'Settings','mini')+'</div>').join('')+
      '<div class="tip">Area kNN includes the cell itself. Neighborhoods exclude it. Distances are measured in µm.</div></section>'+
      '<section class="panel stack"><div class="split"><h3>'+esc(M.meta.slideName)+'</h3>'+
      (plot?sel('spMap','',maps.map(([id,label])=>[id,label]),selectedMap[0]):'')+'</div>'+
      (plot?'<div class="plot" style="height:clamp(210px,30vh,370px)"><canvas id="spMapCanvas" aria-label="Spatial coordinates"></canvas></div>'+
        '<div class="split"><span class="tiny">Preview · '+fmt(M.rows.length)+' cells in sidebar scope</span><div class="row">'+
        btn('spatialExplore','Explore','mini')+btn('spatialPin','+ Figure','mini flat')+reportButton('spMapReport','Add the current spatial map using the sidebar scope')+'</div></div>':
       '<div class="empty">Choose calibrated coordinates and a gate to preview a cell map.</div>')+
      '</section></div><div class="warning" id="spFailure" hidden></div>'+results()+'</div>';
  function refresh(){render()}
  change('spTarget',()=>{
    if(val('spTarget')==='picked'){$('spTarget').value=f.target;setup();return}
    f.target=val('spTarget');refresh();
  });
  change('spFilter',()=>{f.filter=val('spFilter')});
  call('spSections',setup);
  call('ifmOpen',()=>immuneDialog(targetIds(),f.filter));
  if ($('spData')) call('spData',()=>go('Data'));
  call('spReset',()=>{spatialForm=defaults();refresh()});
  call('spToggle',()=>{s.methods=s.methods.length===4?[]:Object.keys(methods);refresh()});
  for(const key of Object.keys(methods)){
    change('spMethod_'+key,()=>{s.methods=Object.keys(methods).filter(k=>checked('spMethod_'+k));refresh()});
    call('spEdit_'+key,()=>configure(key));
  }
  async function run(){
    try{
      const ids=targetIds();
      if(!ids.length || !s.methods.length) throw Error('Select sections and at least one method.');
      if(hasLda && !reuse && !train) throw Error('Set at least one section to Train or choose a saved model in Spatial LDA settings.');
      if(hasLda && !s.features.length)throw Error('Choose counts or gate columns in Spatial LDA settings.');
      if(f.filter && included.some(a=>!a.columns.includes(f.filter)))throw Error('The cell filter must be available in all included sections.');
      const settings=structuredClone(s);
      const payload={action:'run',ids_sections:ids,settings,filter:f.filter};
      if(reuse)payload.model=f.model;
      f.map='';
      await action(payload,'Preparing '+ids.length+' sections…');
      lastRun={ids_sections:ids,settings,filter:f.filter,modelFile:reuse?f.model:null};
      $('spatialResults')?.scrollIntoView({block:'nearest'});
    }catch(err){
      if(!$('spFailure'))throw err;
      $('spFailure').hidden=false;
      $('spFailure').innerHTML='<div class="split"><span>'+esc(err.message)+'</span>'+btn('spTryAgain','Retry','mini')+'</div>';
      call('spTryAgain',run);$('spFailure').scrollIntoView({block:'nearest'});
    }
  }
  call('runSpatial',run);
  if($('spatialRetry')) call('spatialRetry',run);
  if(plot){
    views.push([$('spMapCanvas'),plot]);requestAnimationFrame(draw);
    change('spMap',()=>{f.map=val('spMap');refresh()});
    call('spatialExplore',()=>{Object.assign(left,plot);go('Explore')});
    call('spatialPin',()=>add(plot));
    bindReport('spMapReport','Spatial map',()=>reportPlot(plot));
  }
  bindReport('spatialReport','Spatial analysis',()=>reportRun('spatial','spReportScope'));
  if($('spatialExport')) call('spatialExport',()=>action({action:'export',mode:'all',ids_sections:chosen('all')},'Preparing batch tables…'));
  if($('spatialModel')){
    call('spatialModel',()=>action({action:'export',mode:'model'},'Saving LDA model…'));
    call('spatialHeatmap',()=>add({kind:'topics',title:'Spatial topic weights'},null));
    call('spatialWords',()=>add({kind:'words',topic:num('spTopic'),title:'Topic '+num('spTopic')},null));
    const leaders=()=>{
      f.topic=num('spTopic');const key='topic_'+f.topic;
      $('spLeaders').textContent=weights.slice().sort((a,b)=>+b[key]-a[key]).slice(0,3).map(w=>w.feature+' '+pct(w[key])).join(' · ');
    };
    change('spTopic',leaders);leaders()
  }
}
