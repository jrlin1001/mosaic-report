/* Figure composition uses the same rendering path for preview and export. */
(() => {
  'use strict';
  const kinds = {
    map:'Cell map', scatter:'Scatter', density:'Density', embedding:'UMAP / t-SNE',
    hist:'Histogram', bar:'Bar plot', box:'Box plot', heatmap:'Marker heatmap',
    volcano:'Volcano plot', forest:'Forest plot', bubble:'Bubble plot',
    topics:'Topic probabilities', words:'Topic word cloud'
  };
  const figureDefaults = {cols:2, width_mm:180, height_mm:128, dpi:300, font_size:8, letters:true,
    share_axes:true, shared_legend:true, transparent:false, source_data:true, formats:['pdf','png','jpg']};
  const prefs = {...figureDefaults};
  const outputs = ['pdf','png','jpg'];
  const toggles = {letters:'Panel letters', share_axes:'Match comparable axes',
    shared_legend:'Share matching legends', transparent:'Transparent PDF and PNG',
    source_data:'Include source tables'};
  const sizes = {figCols:'cols',figWidth:'width_mm',figHeight:'height_mm',figDpi:'dpi',figFont:'font_size'};
  const topic = kind => ['topics','words'].includes(kind);
  const snapshot = s => ['summary','patient'].includes(s.source_kind);
  const xy = kind => ['scatter','density','embedding'].includes(kind);
  const source = panel => M.sections.find(s=>s.id===panel.id);
  const badge = i => String.fromCharCode(65+i);
  const formatId = f => 'fig'+f.toUpperCase();
  let queue=false, selectedSections=null, adding='map';

  window.projectFigures={
    snapshot(){
      if($('figConfig'))remember();
      return {prefs,queue,selectedSections,adding};
    },
    reopen(saved={}){
      for(const [key,value] of Object.entries(figureDefaults)){
        const v=saved.prefs?.[key];
        prefs[key]=key==='formats'&&Array.isArray(v)?outputs.filter(f=>v.includes(f)):
          !Array.isArray(value)&&typeof v===typeof value?v:value;
      }
      queue=saved.queue===true;
      selectedSections=Array.isArray(saved.selectedSections)?saved.selectedSections:null;
      adding=Object.hasOwn(kinds,saved.adding)?saved.adding:'map';
    }
  };

  function remember() {
    for (const [id,k] of Object.entries(sizes)) prefs[k]=num(id);
    for (const k of Object.keys(toggles)) prefs[k]=checked('fig_'+k);
    prefs.formats=outputs.filter(f=>checked(formatId(f)));
    queue=checked('figBatch');
    selectedSections=M.sections.filter((s,i)=>checked('figSection'+i)).map(s=>s.id);
  }

  function heading(s) {
    if (s.title) return s.title;
    if (s.kind==='bubble') return s.source_kind==='matrix'?'Markers by '+s.group:s.x+' × '+s.y;
    if (s.kind==='volcano') return s.effect+' × −log₁₀('+s.p+')';
    if (s.kind==='forest') return s.effect+' by '+s.label;
    if (xy(s.kind)) return s.x+' × '+s.y;
    if (s.kind==='words') return 'Topic '+(s.topic||1);
    return (s.marker||kinds[s.kind])+(s.group?' by '+s.group:'');
  }

  function defaults(kind) {
    const names=Object.keys(M.cols), has=k=>names.includes(k);
    const x=has('CD45')?'CD45':markers()[0]||'CellID', y=has('ECAD')?'ECAD':markers()[1]||x;
    const group=['Cluster','Phenotype','Region','final_topics'].find(has)||'';
    if (kind==='map' && left.kind==='map') return {...left};
    if (kind===right.kind && xy(kind)) return {...right};
    if (kind==='embedding') {
      const pair=[['UMAP1','UMAP2'],['tSNE1','tSNE2'],['UMAP_1','UMAP_2'],['UMAP_0','UMAP_1']].find(a=>a.every(has));
      return {kind,x:pair?.[0]||x,y:pair?.[1]||y,color:group};
    }
    if (kind==='map') return {kind,marker:x,mode:1};
    if (kind==='heatmap') return {kind,markers:markers().slice(0,8),group};
    if (topic(kind)) return {kind,topic:1};
    if (xy(kind)) return {kind,x,y,color:group};
    return {kind,marker:x,group:kind==='hist'?'':group};
  }

  // Keep saved summaries immutable when a new comparison is run or a CSV is replaced.
  async function editResults(index,m,kind,scopes,initial) {
    const old=panels[index], s=old?.spec||{}, bubble=kind==='bubble', volcano=kind==='volcano';
    const saved=s.source_kind==='patient'&&s.summary_rows?.length;
    const choices=[
      ...(bubble?[['matrix','Marker × group matrix']]:[]),
      ...(saved?[['saved','Pinned patient results']]:[]),
      ...(!bubble?[['patient','Latest patient tests']]:[]),
      ['summary','Summary table · CSV'],['cells','Section columns · '+m.slideName]
    ];
    const start=saved?'saved':s.source_kind||(bubble?'matrix':M.patientResults?.length?'patient':'summary');
    let csv=s.source_kind==='summary'?{rows:s.summary_rows,columns:Object.keys(s.summary_rows?.[0]||{}),name:s.summary_name}:null;
    const style=bubble?
      sel('fpPalette','Color palette',['viridis','teal','blue','jet','coolwarm','RdBu_r'],s.palette||'viridis')+
      input('fpSize','Maximum diameter (pt)',s.dot_size??10,'number','required min="0.1" max="100" step="any"'):
      volcano?
        input('fpAlpha','Significance cutoff',s.alpha??0.05,'number','required min="0" max="1" step="any"')+
        input('fpThreshold','Absolute effect cutoff',s.threshold??0,'number','required min="0" step="any"')+
        input('fpTop','Label up to',s.top_n??8,'number','required min="0" max="50" step="1"'):
        input('fpNull','Reference line',s.null??0,'number','required step="any"')+
        check('fpRatio','Log axis for positive ratios',s.log_ratio);
    modal((old?'Edit panel '+badge(index):'Add panel')+' · '+kinds[kind],
      '<div class="two">'+sel('fpSource','Data source',choices,start)+
        input('fpTitle','Panel title',s.title||'','text','placeholder="Automatic" maxlength="95"')+'</div>'+
      '<div id="fpUpload">'+input('fpFile','Select a CSV file','','file','accept=".csv,text/csv"')+'</div>'+
      '<div id="fpInfo" class="small"></div><div id="fpFields" class="stack"></div>'+
      '<div class="two">'+style+'</div>'+
      '<details><summary>Axis titles</summary><div class="two">'+
      input('fpXlabel','X axis title',s.xlabel||'','text','placeholder="Automatic"')+
      input('fpYlabel','Y axis title',s.ylabel||'','text','placeholder="Automatic"')+'</div></details>'+
      '<div class="row right">'+btn('savePanel',old?'Apply changes':'Add to layout','primary')+'</div>');
    const fields=$('fpFields');
    let numeric=m.id===M.meta.id?M.numeric:null;
    const rowsFor=src=>src==='saved'?s.summary_rows:src==='patient'?M.patientResults:src==='summary'?csv?.rows:null;
    function update(){
      const src=val('fpSource'),matrix=src==='matrix',local=matrix||src==='cells',rows=rowsFor(src);
      $('problem').hidden=true;
      $('fpUpload').hidden=src!=='summary';
      $('savePanel').disabled=!local&&!rows?.length;
      fields.innerHTML='';
      const info=$('fpInfo');
      if (!local&&!rows?.length) {
        info.textContent=src==='patient'?'Run Patient tests in Compare to use those results.':
          bubble?'Choose a table with X, Y and nonnegative size columns.':
          volcano?'Choose a table with one row per test, an effect and a p or q value.':
          'Choose a table with a label, estimate and lower and upper interval bounds.';
        return;
      }
      const names=local?m.columns:src==='summary'?csv.columns:Object.keys(rows[0]);
      const pick=(key,...aliases)=>{
        if(src===start&&names.includes(s[key]))return s[key];
        const norm=v=>v.toLowerCase().replace(/[^a-z0-9]+/g,'');
        for(const a of aliases){
          const found=names.find(c=>norm(c)===norm(a));
          if(found)return found;
        }
        return '';
      };
      info.textContent=local?m.dataset+' / '+m.slideName+' / '+m.section:
        (src==='summary'?csv.name||'Summary table':'Patient tests')+' · '+fmt(rows.length)+' rows · Stored with this panel';
      const scope=local?sel('fpScope','Cells',scopes,initial):'';
      if(matrix){
        const group=pick('group','Phenotype','Cluster','Region','final_topics','CD45p','Group1');
        const defaults=numeric.filter(c=>![m.x,m.y,'CellID',group].includes(c)&&
          !/^(DNA|Area$|ROI_|Group\d|UMAP|tSNE|frame_|topics_|Cluster|Region$|final_topics$)/i.test(c));
        const binary=defaults.filter(c=>/p$/.test(c));
        const chosen=s.markers||(binary.length>=2?binary:defaults).slice(0,8);
        fields.innerHTML='<div class="three">'+scope+sel('fpGroup','Group by',[['','Choose a category'],...names],group)+
          input('fpCutoff','Positive if greater than',s.positive_cutoff??0,'number','step="any" required')+'</div>'+
          '<div class="tip">Size shows the fraction above the cutoff. Color shows the mean of all measured values in the group. For binary calls, use a cutoff of 0.</div>'+
          '<div class="split"><h3>Measurements</h3>'+btn('fpClear','Clear','mini flat')+'</div>'+
          '<div class="checklist" id="fpMeasurements">'+numeric.map((c,i)=>check('fpM'+i,c,chosen.includes(c))).join('')+'</div>';
        call('fpClear',()=>fields.querySelectorAll('input[type=checkbox]').forEach(c=>c.checked=false));
        return;
      }
      const req=[['','Choose a column'],...names],optional=[['','None'],...names];
      let controls='';
      if(bubble){
        const types=[['auto','Automatic'],['categorical','Categories'],['numeric','Numeric']];
        controls=sel('fpX','X axis',req,pick('x','x','marker',m.x||'x'))+
          sel('fpY','Y axis',req,pick('y','y','group',m.y||'y'))+
          sel('fpXType','X values',types,s.x_type||'auto')+sel('fpYType','Y values',types,s.y_type||'auto')+
          sel('fpBubbleSize','Size · nonnegative',req,pick('size','size','fraction','count','n','area'))+
          sel('fpColor','Color · numeric',optional,pick('color','color','mean','intensity','CD45'));
      }else{
        const labels=sel('fpLabel',volcano?'Point labels':'Row labels',volcano?optional:req,
          src===start&&s.label===''?'':pick('label','marker','label','feature','gene','term','name'));
        controls=sel('fpEffect','Effect estimate',req,pick('effect','effect','estimate','log2fc','log2foldchange','A − B','ratio','or','hr'))+
          (volcano?sel('fpP','Significance · p or q',req,pick('p','q','bhq','qvalue','padj','fdr','p','pvalue'))+labels:
            labels+sel('fpLow','Lower bound',req,pick('low','low','lower','cilow','lowerci','conf.low','lcl'))+
            sel('fpHigh','Upper bound',req,pick('high','high','upper','cihigh','upperci','conf.high','ucl')));
      }
      fields.innerHTML=scope+'<div class="two">'+controls+'</div>'+
        (bubble?'':'<div class="tip">'+(volcano?'Use signed effects and untransformed p or adjusted p values between 0 and 1.':
          'Use interval endpoints on the same scale as the effect. Ratios generally use a reference of 1.')+'</div>');
    }
    change('fpSource',update);
    change('fpFile',async()=>{
      const f=$('fpFile').files[0];
      if(!f)return;
      csv=null;update();
      const table=await busy('Reading summary table…',async()=>api({action:'summary',file:await rawFile(f)}));
      if(!table||!fields.isConnected)return;
      if(!table.rows?.length||!table.columns?.length)throw Error('Choose a table with a header and data rows.');
      csv={...table,name:f.name};update();
    });
    if(!bubble&&!volcano)change('fpRatio',()=>{
      if(checked('fpRatio')&&num('fpNull')===0)$('fpNull').value='1';
      else if(!checked('fpRatio')&&num('fpNull')===1)$('fpNull').value='0';
    });
    call('savePanel',()=>{
      const invalid=$('form').querySelector('input:invalid');
      if(invalid){invalid.reportValidity();return;}
      const src=val('fpSource'),scope=val('fpScope');
      const spec={kind,source_kind:src==='saved'?'patient':src,title:val('fpTitle').trim(),
        xlabel:val('fpXlabel').trim(),ylabel:val('fpYlabel').trim()};
      if(snapshot(spec)){
        spec.summary_rows=rowsFor(src);
        if(src==='summary')spec.summary_name=csv.name;
      }
      if(bubble){
        Object.assign(spec,{palette:val('fpPalette'),dot_size:num('fpSize')});
        if(src==='matrix'){
          Object.assign(spec,{x:'marker',y:'group',size:'fraction',color:'mean',x_type:'categorical',y_type:'categorical',
            group:val('fpGroup'),markers:numeric.filter((c,i)=>checked('fpM'+i)),positive_cutoff:num('fpCutoff')});
          if(!spec.group||!spec.markers.length)throw Error('Choose a grouping column and at least one measurement.');
          if(spec.markers.includes(spec.group))throw Error('Remove the grouping column from the measurements.');
        }else{
          Object.assign(spec,{x:val('fpX'),y:val('fpY'),size:val('fpBubbleSize'),color:val('fpColor'),
            x_type:val('fpXType'),y_type:val('fpYType')});
          if(!spec.x||!spec.y||!spec.size)throw Error('Select X, Y and size columns.');
        }
      }else{
        Object.assign(spec,{effect:val('fpEffect'),label:val('fpLabel')});
        if(volcano){
          Object.assign(spec,{p:val('fpP'),alpha:num('fpAlpha'),threshold:num('fpThreshold'),top_n:num('fpTop')});
          if(!spec.effect||!spec.p||spec.p===spec.effect)throw Error('Choose separate effect and significance columns.');
          if(!(spec.alpha>0&&spec.alpha<1))throw Error('The significance cutoff must be between 0 and 1.');
        }else{
          Object.assign(spec,{low:val('fpLow'),high:val('fpHigh'),null:num('fpNull'),log_ratio:checked('fpRatio')});
          if(!spec.label||![spec.low,spec.high,spec.effect].every(Boolean)||new Set([spec.low,spec.high,spec.effect]).size<3)
            throw Error('Choose labels and separate estimate, lower and upper columns.');
          if(spec.log_ratio&&spec.null<=0)throw Error('Choose a positive reference for the log axis.');
        }
      }
      const ids=scope==='pinned'?old.ids:scope==='selection'?[...M.selected].map(i=>M.cols.CellID[i]):
        scope==='scope'?M.rows.map(i=>M.cols.CellID[i]):null;
      if(ids&&!ids.length)throw Error('This selection has no cells.');
      if(old)panels[index]={id:m.id,spec,ids};
      else window.add(spec,ids);
      closeModal();render();
    });
    if(bubble&&!numeric){
      const cols=await busy('Checking measurements…',()=>M.data(m.id));
      if(!fields.isConnected||!cols)return;
      numeric=m.columns.filter(k=>typeof cols[k]?.find(v=>v!=null)==='number');
    }
    update();
  }

  function edit(index) {
    const old=panels[index], m=old?source(old):M.meta;
    if (!m) throw Error('That section is no longer loaded. Remove this panel and add a new one.');
    const s=old?{...old.spec}:defaults(adding);
    const kind=s.kind, same=m.id===M.meta.id, names=m.columns;
    const stats=['box','bar'].includes(kind), grouped=stats||['hist','heatmap'].includes(kind);
    const scopes=[];
    if (old?.ids!=null) scopes.push(['pinned','Pinned cells ('+fmt(old.ids.length)+')']);
    scopes.push(['whole','Entire section ('+fmt(m.n)+')']);
    if (same && M.rows.length<m.n) scopes.push(['scope','Current scope ('+fmt(M.rows.length)+')']);
    if (same && M.selected.size) scopes.push(['selection','Selected cells ('+fmt(M.selected.size)+')']);
    if (stats||kind==='heatmap') scopes.push(['cohort','All sections · all cells']);
    const initial=s.cohort_view?'cohort':old?.ids!=null?'pinned':!old&&M.rows.length<m.n?'scope':'whole';
    if(['volcano','forest','bubble'].includes(kind))return editResults(index,m,kind,scopes,initial);
    const colorOptions=[['','Uniform'],...names];
    const controls=[input('fpTitle','Panel title',s.title||'','text','placeholder="Automatic" maxlength="95"')];
    if (!topic(kind)) controls.push(sel('fpScope','Source',scopes,initial));
    if (kind==='map') {
      controls.push(sel('fpMarker','Column',names,s.marker),
        sel('fpMode','Display',modes.map((v,i)=>[i+1,v]),s.mode),
        sel('fpRoi','ROI for modes 13 and 14',[['','None'],...names],s.roi));
    }
    if (xy(kind)) {
      controls.push(sel('fpX','X axis',names,s.x),sel('fpY','Y axis',names,s.y));
      if (kind!=='density') controls.push(sel('fpColor','Color by',colorOptions,s.color));
    }
    if (stats || kind==='hist') {
      controls.push(sel('fpMarker','Measurement',kind==='bar'?[['','Cell counts'],...names]:names,s.marker));
    }
    if (grouped) controls.push('<div id="fpGroupArea"></div>');
    if (stats) controls.push('<div id="fpPatientArea"></div>');
    if (!topic(kind) && !['map','embedding'].includes(kind))
      controls.push(sel('fpLog','Scale',[['raw','Raw'],['ln','Natural log'],['asinh','asinh(x / 500)']],s.log||'raw'));
    if (kind==='words') {
      const count=Object.keys(report.topic_weights?.[0]||{}).filter(k=>k.startsWith('topic_')).length;
      controls.push(input('fpTopic','Topic ID',s.topic||1,'number','min="1" step="1" '+(count?'max="'+count+'"':'')));
    }
    controls.push(sel('fpPalette','Palette',['viridis','jet','blue','teal'],s.palette||'viridis'));
    if (['map','scatter','embedding'].includes(kind)) {
      controls.push(input('fpSize','Point size',s.dot_size||2,'number','min="0.1" max="100" step="0.1"'),
                    input('fpDot','Point color',s.dot_color||'#097e73','color'));
    }
    if (['scatter','density','hist'].includes(kind)) {
      controls.push(input('fpGateX','X threshold · raw units',s.gate_x??'','number','step="any" placeholder="Optional"'));
      if (kind!=='hist') controls.push(input('fpGateY','Y threshold · raw units',s.gate_y??'','number','step="any" placeholder="Optional"'));
    }
    let checklist='';
    if (kind==='heatmap') {
      const choices=same?M.numeric:names;
      checklist='<div><h3>Measurements</h3><div class="checklist">'+choices.map((c,i)=>
        check('fpM'+i,c,s.markers?.includes(c))).join('')+'</div></div>';
    }
    modal((old?'Edit panel '+badge(index):'Add panel')+' · '+kinds[kind],
      '<div class="small">'+(topic(kind)?'Uses the most recent spatial LDA model.':
        esc(m.dataset+' / '+m.slideName+' / '+m.section))+'</div><div class="two">'+controls.join('')+'</div>'+
      checklist+(stats?'<div class="tip">Choose a patient ID to summarize each patient within each group before plotting. A binary marker mean is the positive fraction.</div>':'')+
      '<div class="row right">'+btn('savePanel',old?'Apply changes':'Add to layout','primary')+'</div>');
    if (grouped) {
      function updateGroups() {
        const pooled=val('fpScope')==='cohort';
        const cols=pooled?[...new Set(['cohort','patient','sample','timepoint','dataset','slideName','section',...names])]:names;
        const group=$('fpGroup')?val('fpGroup'):s.group;
        const patient=$('fpPatient')?val('fpPatient'):s.patient;
        $('fpGroupArea').innerHTML=sel('fpGroup','Group by',[['','All cells'],...cols],group);
        if (stats) $('fpPatientArea').innerHTML=sel('fpPatient','Patient ID',[['','Use individual cells'],...cols],patient);
      }
      updateGroups();change('fpScope',updateGroups);
    }
    call('savePanel',()=>{
      const invalid=$('form').querySelector('input:invalid');
      if (invalid) {invalid.reportValidity();return;}
      const fields={fpTitle:'title',fpMarker:'marker',fpX:'x',fpY:'y',fpRoi:'roi',fpColor:'color',
        fpPalette:'palette',fpLog:'log',fpGroup:'group',fpPatient:'patient',fpDot:'dot_color'};
      for (const [id,k] of Object.entries(fields)) if ($(id)) s[k]=val(id);
      for (const [id,k] of Object.entries({fpSize:'dot_size',fpMode:'mode',fpGateX:'gate_x',fpGateY:'gate_y',fpTopic:'topic'})) {
        if ($(id)) {
          if (val(id)==='') delete s[k]; else s[k]=num(id);
        }
      }
      if (kind==='map') {
        if (!m.x||!m.y) throw Error('Map the X and Y coordinates in Data before making a cell map.');
        if ([13,14].includes(s.mode)&&!s.roi) throw Error('Choose an ROI membership column.');
      }
      if (kind==='heatmap') {
        s.markers=(same?M.numeric:names).filter((c,i)=>checked('fpM'+i));
        if (!s.markers.length) throw Error('Choose at least one measurement.');
      }
      const scope=val('fpScope');
      s.cohort_view=scope==='cohort';
      let ids=null;
      if (scope==='pinned') ids=old.ids;
      if (scope==='selection'||scope==='scope')
        ids=(scope==='selection'?[...M.selected]:M.rows).map(i=>M.cols.CellID[i]);
      if (ids && !ids.length) throw Error('This selection has no cells.');
      const panel={id:m.id,spec:s,ids};
      if (old) panels[index]=panel;
      else panels.push(panel);
      closeModal();render();
    });
  }

  function validate(batch,ids) {
    if (!panels.length) throw Error('Add a plot first.');
    if (panels.length>26) throw Error('Choose up to 26 panels per figure.');
    if (!ids.length) throw Error('Select at least one section.');
    for (let i=0;i<panels.length;i++) {
      const p=panels[i],s=p.spec;
      if (!source(p)) throw Error('Remove panel '+badge(i)+' because its section is no longer loaded.');
      if(snapshot(s)){
        if(batch)throw Error('Panel '+badge(i)+' uses a fixed summary. Remove it or turn off per-section export.');
        if(!s.summary_rows?.length)throw Error('Edit panel '+badge(i)+' and choose a summary table.');
        continue;
      }
      if (batch && (p.ids!=null||s.cohort_view))
        throw Error('Edit panel '+badge(i)+' and set its source to Entire section before batch export.');
      if (topic(s.kind)&&!report.topic_weights?.length) throw Error('Run spatial LDA before exporting topic plots.');
      const required=xy(s.kind)?[s.x,s.y,s.kind==='density'?'':s.color]:
        s.kind==='forest'?[s.label,s.effect,s.low,s.high]:
        s.kind==='volcano'?[s.label,s.effect,s.p]:
        s.kind==='bubble'?(s.source_kind==='matrix'?[s.group,...s.markers]:[s.x,s.y,s.size,s.color]):
        s.kind==='map'?[s.marker,[13,14].includes(+s.mode)?s.roi:'']:
        s.kind==='heatmap'?[...s.markers,s.group]:topic(s.kind)?[]:[s.marker,s.group,s.patient];
      const targets=batch||s.cohort_view?M.sections.filter(m=>ids.includes(m.id)):[source(p)];
      for (const m of targets) {
        const missing=required.filter(c=>c&&!m.columns.includes(c)&&!(s.cohort_view&&Object.hasOwn(m,c)));
        if (missing.length) throw Error('Panel '+badge(i)+' needs '+missing.join(', ')+' in '+m.slideName+'.');
        if (s.kind==='map'&&(!m.x||!m.y)) throw Error('Set the coordinates for '+m.slideName+' in Data.');
      }
    }
  }

  async function output(preview) {
    remember();
    const batch=queue&&!preview;
    const ids=batch?selectedSections:M.sections.map(s=>s.id);
    validate(batch,ids);
    if (!preview && !prefs.formats.length) throw Error('Choose an output format.');
    if (!Object.keys(sizes).every(id=>$(id).checkValidity()&&val(id)!=='')) throw Error('Check the figure dimensions and layout fields.');
    const style=preview?{...prefs,formats:['png'],dpi:120,source_data:false,transparent:false}:prefs;
    const payload={action:'figure',panels,style,batch,ids_sections:ids,preview};
    if (!preview) return action(payload,batch?'Rendering sections…':'Rendering figure…');
    await busy('Preparing preview…',async()=>{
      const result=await api(payload);
      const response=await fetch('file/'+result.download);
      if (!response.ok) throw Error('Preview unavailable.');
      const previewBlob=new Blob([await response.arrayBuffer()],{type:'image/png'});
      const reader=new FileReader();
      const url=await new Promise((resolve,reject)=>{
        reader.onload=()=>resolve(reader.result);
        reader.onerror=()=>reject(Error('Could not read preview.'));
        reader.readAsDataURL(previewBlob);
      });
      modal('Figure preview','<div class="small">'+prefs.width_mm+' × '+prefs.height_mm+
        ' mm · 120 dpi · White background'+(queue?' · Showing the pinned sections before batch replacement':'')+
        '</div><img alt="Rendered figure preview" src="'+url+'" style="width:100%;height:auto;max-height:calc(90vh - 152px);object-fit:contain">',true);
    });
  }

  function card(p,i) {
    const m=source(p), s=p.spec;
    const origin=!m?'Section removed':snapshot(s)?(s.source_kind==='patient'?'Patient tests':s.summary_name||'Summary')+
      ' · '+fmt(s.summary_rows?.length||0)+' pinned rows':topic(s.kind)?'Shared LDA model':s.cohort_view?'Across all sections':
      m.slideName+' / '+m.section+' · '+(p.ids!=null?fmt(p.ids.length)+' pinned cells':fmt(m.n)+' cells');
    return '<div class="split" style="border-top:1px solid var(--line);padding:12px 0">'+
      '<div class="row" style="flex:1;min-width:min(100%,245px)"><span class="chip">'+badge(i)+'</span>'+
      '<div style="min-width:0;overflow-wrap:anywhere;flex:1"><strong>'+esc(heading(s))+'</strong>'+
      '<div class="small">'+esc(kinds[s.kind]+' · '+origin)+'</div></div></div>'+
      '<div class="row">'+btn('fpEdit'+i,'Edit','mini')+btn('fpUp'+i,'Up','mini')+btn('fpDown'+i,'Down','mini')+
      btn('fpCopy'+i,'Duplicate','mini')+btn('fpRemove'+i,'Remove','mini flat')+'</div></div>';
  }

  window.figureTab=function(host) {
    const current=selectedSections??M.sections.map(m=>m.id);
    host.innerHTML='<div class="bar">'+title('Figures','Compose plots from cell tables and export at the final print size.')+
      '<div class="row">'+btn('previewFigure','Preview')+reportButton('figureReport','Add the complete layout using the pinned sections shown in Preview')+btn('renderFigure',queue?'Export batch ZIP':'Export figure ZIP','primary')+'</div></div>'+
      '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,360px),1fr));gap:14px;align-items:start">'+
      '<div class="panel stack"><div class="split"><h2>Panels</h2><span class="chip">'+panels.length+' / 26</span></div>'+
      '<div class="controlrow">'+sel('figureKind','Plot type',Object.entries(kinds),adding)+btn('addPanel','+ Add panel')+'</div>'+
      (panels.length?'<div>'+panels.map(card).join('')+'</div>':
        '<div class="tip">Add a plot here or use + Figure in Explore. To keep a particular subset, choose Selected cells when adding a panel.</div>')+
      '<div class="small">Cell plots use current measurements. Patient tests and CSV panels keep the results pinned when you add them.</div></div>'+
      '<div class="panel stack" id="figConfig"><h2>Layout and export</h2><div class="three">'+
      input('figCols','Columns',prefs.cols,'number','min="1" max="26" step="1"')+
      input('figWidth','Width (mm)',prefs.width_mm,'number','min="25" max="600" step="0.1"')+
      input('figHeight','Height (mm)',prefs.height_mm,'number','min="25" max="600" step="0.1"')+'</div>'+
      '<div class="two">'+input('figFont','Text (pt)',prefs.font_size,'number','min="4" max="32" step="0.1"')+
      sel('figDpi','Resolution',[[300,'300 dpi'],[600,'600 dpi']],prefs.dpi)+'</div><div class="row">'+
      outputs.map(f=>check(formatId(f),f.toUpperCase(),prefs.formats.includes(f))).join('')+'</div><div class="two">'+
      Object.entries(toggles).map(([k,v])=>check('fig_'+k,v,prefs[k])).join('')+'</div>'+
      '<div class="small">PDF keeps text and axes editable. Dense points are rasterized at the chosen DPI. JPG uses white. All exports include JSON settings.</div>'+
      '<div style="border-top:1px solid var(--line);padding-top:12px">'+check('figBatch','Export one figure per section',queue)+'</div>'+
      '<div class="stack" id="figTargets" '+(queue?'':'hidden')+'><div class="small">Use entire sections for all panels. Remove fixed summary tables, pooled panels and pinned subsets first.</div>'+
      '<div class="scroll stack">'+M.sections.map((m,i)=>check('figSection'+i,m.dataset+' / '+m.slideName+' / '+m.section,current.includes(m.id))).join('')+'</div></div></div></div>';
    change('figureKind',()=>{adding=val('figureKind')});
    call('addPanel',()=>{adding=val('figureKind');return edit(-1)});
    $('addPanel').disabled=panels.length>=26;
    $('figureReport').disabled=$('previewFigure').disabled=$('renderFigure').disabled=!panels.length;
    bindReport('figureReport',panels.length===1?kinds[panels[0].spec.kind]:'Scientific figure',()=>{
      remember();
      validate(false,M.sections.map(m=>m.id));
      if(!Object.keys(sizes).every(id=>$(id).checkValidity()&&val(id)!==''))throw Error('Check the figure dimensions and layout fields.');
      return {type:'figure',panels,style:prefs};
    });
    call('previewFigure',()=>output(true));call('renderFigure',()=>output(false));
    $('figConfig').onchange=()=>{
      remember();$('figTargets').hidden=!queue;
      $('renderFigure').textContent=queue?'Export batch ZIP':'Export figure ZIP';
    };
    panels.forEach((panel,i)=>{
      function move(j) {[panels[i],panels[j]]=[panels[j],panels[i]];render();}
      $('fpUp'+i).disabled=i===0;$('fpDown'+i).disabled=i===panels.length-1;
      $('fpUp'+i).ariaLabel='Move panel '+badge(i)+' up';$('fpDown'+i).ariaLabel='Move panel '+badge(i)+' down';
      $('fpCopy'+i).disabled=panels.length>=26;
      call('fpEdit'+i,()=>edit(i));call('fpUp'+i,()=>move(i-1));call('fpDown'+i,()=>move(i+1));
      call('fpCopy'+i,()=>{panels.splice(i+1,0,structuredClone(panel));render()});
      call('fpRemove'+i,()=>{panels.splice(i,1);render()});
    });
  };
})();
