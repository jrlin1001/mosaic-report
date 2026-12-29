/* Figure composition uses the same rendering path for preview and export. */
(() => {
  'use strict';
  const kinds = {
    map:'Cell map', scatter:'Scatter', density:'Density', embedding:'UMAP / t-SNE',
    hist:'Histogram', bar:'Bar plot', box:'Box plot', heatmap:'Marker heatmap',
    topics:'Topic probabilities', words:'Topic word cloud'
  };
  const prefs = {cols:2, width_mm:180, height_mm:128, dpi:300, font_size:8, letters:true,
    share_axes:true, shared_legend:true, transparent:false, source_data:true, formats:['pdf','png','jpg']};
  const outputs = ['pdf','png','jpg'];
  const toggles = {letters:'Panel letters', share_axes:'Match comparable axes',
    shared_legend:'Share matching legends', transparent:'Transparent PDF and PNG',
    source_data:'Include source tables'};
  const sizes = {figCols:'cols',figWidth:'width_mm',figHeight:'height_mm',figDpi:'dpi',figFont:'font_size'};
  const topic = kind => ['topics','words'].includes(kind);
  const xy = kind => ['scatter','density','embedding'].includes(kind);
  const source = panel => M.sections.find(s=>s.id===panel.id);
  const badge = i => String.fromCharCode(65+i);
  const formatId = f => 'fig'+f.toUpperCase();
  let queue=false, selectedSections=null, adding='map';

  function remember() {
    for (const [id,k] of Object.entries(sizes)) prefs[k]=num(id);
    for (const k of Object.keys(toggles)) prefs[k]=checked('fig_'+k);
    prefs.formats=outputs.filter(f=>checked(formatId(f)));
    queue=checked('figBatch');
    selectedSections=M.sections.filter((s,i)=>checked('figSection'+i)).map(s=>s.id);
  }

  function heading(s) {
    if (s.title) return s.title;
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
      if (batch && (p.ids!=null||s.cohort_view))
        throw Error('Edit panel '+badge(i)+' and set its source to Entire section before batch export.');
      if (topic(s.kind)&&!report.topic_weights?.length) throw Error('Run spatial LDA before exporting topic plots.');
      const required=xy(s.kind)?[s.x,s.y,s.kind==='density'?'':s.color]:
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
    const origin=!m?'Section removed':topic(s.kind)?'Shared LDA model':s.cohort_view?'Across all sections':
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
      '<div class="row">'+btn('previewFigure','Preview')+btn('renderFigure',queue?'Export batch ZIP':'Export figure ZIP','primary')+'</div></div>'+
      '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,360px),1fr));gap:14px;align-items:start">'+
      '<div class="panel stack"><div class="split"><h2>Panels</h2><span class="chip">'+panels.length+' / 26</span></div>'+
      '<div class="controlrow">'+sel('figureKind','Add from '+M.meta.slideName,Object.entries(kinds),adding)+btn('addPanel','+ Add panel')+'</div>'+
      (panels.length?'<div>'+panels.map(card).join('')+'</div>':
        '<div class="tip">Add a plot here or use + Figure in Explore. To keep a particular subset, choose Selected cells when adding a panel.</div>')+
      '<div class="small">Plots use current measurements for the pinned cells. Preview checks axes, colors, legends and text at the chosen size.</div></div>'+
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
      '<div class="stack" id="figTargets" '+(queue?'':'hidden')+'><div class="small">Apply the same panels to each complete section. Pinned subsets and pooled panels must be changed to entire sections first.</div>'+
      '<div class="scroll stack">'+M.sections.map((m,i)=>check('figSection'+i,m.dataset+' / '+m.slideName+' / '+m.section,current.includes(m.id))).join('')+'</div></div></div></div>';
    change('figureKind',()=>{adding=val('figureKind')});
    call('addPanel',()=>{adding=val('figureKind');edit(-1)});
    $('addPanel').disabled=panels.length>=26;
    $('previewFigure').disabled=$('renderFigure').disabled=!panels.length;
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
