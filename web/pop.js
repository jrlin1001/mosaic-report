/* Populations use immutable cell IDs for snapshots and named columns for live rules.
   UI helpers, section state and API operations are shared with app.js. */
(() => {
  'use strict';
  const percent = (n,total) => total ? (100*n/total).toFixed(2)+'%' : '—';
  const ids = () => Array.from(M.selected,i=>M.cols.CellID[i]);
  const ruleName = r => r.pair ? r.pair.map(m=>m+'p').join('') : r.marker+'p';
  const ruleText = r => r.pair ? r.pair.join('+ AND ')+'+' :
    r.marker+' '+(r.scale==='cycif'?'>' : r.op||'>=')+' '+(r.scale==='cycif'?'exp('+r.threshold+')':r.threshold);
  const target = () => chosen(val('targetScope'));
  const requireName = id => {
    const name=val(id).trim();
    if(!name)throw Error('Enter a name for the new column.');
    if(Object.hasOwn(M.cols,name))throw Error('Use a new column name to preserve existing data.');
    return name;
  };
  const suggest = base => {
    let name=base, n=1;
    while(Object.hasOwn(M.cols,name))name=base+'_'+(++n);
    return name;
  };
  const discrete = () => Object.keys(M.cols).filter(k=>{
    if(k==='CellID'||k===M.meta.x||k===M.meta.y)return false;
    const levels=new Set();
    for(const v of M.cols[k]){
      if(v!=null&&v!=='')levels.add(v);
      if(levels.size>256)return false;
    }
    return levels.size>0;
  });
  const levels = k => [...new Set((M.cols[k]||[]).filter(v=>v!=null&&v!=='').map(String))]
    .sort((a,b)=>a.localeCompare(b,undefined,{numeric:true}));
  const renderRule = (r,i)=>{
    const name=ruleName(r),values=M.cols[name]||[],n=values.filter(v=>v===1).length,measured=values.filter(v=>v!=null).length;
    const tag=M.meta.rules.locks?.includes(name)?' · Locked':M.meta.rules.approved?.includes(name)?' · Approved':'';
    return '<tr><td><button class="mini flat" data-gatepick="'+i+'">'+esc(name)+'</button></td><td title="'+esc(ruleText(r))+'">'+esc(ruleText(r))+tag+'</td><td>'+fmt(n)+' / '+fmt(measured)+'</td><td>'+percent(n,measured)+'</td><td><button class="mini" data-gateedit="'+i+'">View</button></td></tr>';
  };
  function saveSelection(){
    const frozen=ids();
    if(!frozen.length){toast('Select cells on a plot or in the table first.');return;}
    modal('Save selection',input('selName','Column name',suggest('Selection'))+
      '<div class="tip">'+fmt(frozen.length)+' cell IDs in '+esc(M.meta.slideName)+'. This population remains fixed when thresholds change.</div>'+
      btn('selSave','Save population','primary'));
    call('selSave',()=>action({action:'pop',ids_sections:activeOnly(),definition:{name:requireName('selName'),a:{ids:frozen}}}));
  }
  function populationTab(host){
    const rules=M.meta.rules.gates, bins=binaries(), groups=discrete(), saved=M.meta.populations||[];
    const choices=[...new Set([...saved,...bins,...groups])];
    const opts=[['','All cells'],['@selected','Current selection'],...choices.map(c=>['c:'+c,c])];
    const preferred=k=>choices.includes(k)?'c:'+k:'';
    const parent=preferred('CD45p')||(choices.length?'c:'+choices[0]:'');
    const secondary=preferred('ECADp')||(choices.length>1?'c:'+choices[1]:'');
    const flags=M.cols.QC_Status;
    const labels=groups.filter(name=>!/^QC_|^ROI_/.test(name)&&
      (/phenotype|cluster|celltype|annotation|class|label|lineage/i.test(name)||!bins.includes(name)));
    const firstLabel=labels.find(n=>/phenotype|annotation|celltype/i.test(n))||labels.find(n=>/cluster/i.test(n));
    host.innerHTML='<div class="bar">'+title('Populations','Define gates and named sets across sections. Counts below use the full current section.')+
      '<div class="row">'+btn('qcStart','Quality control')+btn('gateImport','Import gates')+btn('gateExport','Export gates')+btn('gateOpen','Set gates','primary')+'</div></div>'+
      '<div class="stack"><div class="panel"><div class="split"><h3>Applied gates and populations</h3>'+reportButton('popReport','Add full-section gate and population counts')+'</div>'+
      (rules.length?'<div class="tablebox"><table><thead><tr><th>Output</th><th>Rule</th><th>Positive / measured</th><th>Positive</th><th></th></tr></thead><tbody>'+
        rules.map(renderRule).join('')+'</tbody></table></div>':'<div class="empty">Use Set gates to preview one or two markers, or import thresholds by slide.</div>')+
      '</div><div class="two"><div class="panel stack"><h3>Build a population</h3>'+
      '<div class="two">'+sel('popA','Parent or first set',opts,parent)+sel('popAValue','Value',[])+'</div>'+
      sel('popOp','Combine with another set',[['','First set only'],['AND','AND · intersection'],['OR','OR · union'],['EXCEPT','EXCEPT · subtract second set']],'')+
      '<div class="two" id="popSecond" hidden>'+sel('popB','Second set',opts,secondary)+sel('popBValue','Value',[])+'</div>'+
      '<div id="popPreview" class="tip"></div><div class="two">'+input('popName','Save to column',suggest('Population'))+sel('popTarget','Apply to',[['one','Current section'],['all','All sections']],'one')+'</div>'+
      '<div class="small">Column rules recalculate when gates change. Current selection saves fixed IDs in this section only.</div>'+
      '<div class="row">'+btn('popSave','Save population','primary')+btn('popSee','Select in scope')+'</div></div>'+
      '<div class="stack"><div class="panel stack"><div class="split"><h3>Saved populations</h3>'+btn('popSnapshot','Save selection','mini')+'</div>'+
      (saved.length?'<div class="scroll">'+saved.map((name,i)=>'<button class="railItem" data-pop="'+i+'"><span>'+esc(name)+'</span><span>'+fmt(M.cols[name].filter(x=>x===1).length)+'</span></button>').join('')+'</div>':
        '<div class="small">Brush a plot to save a selection or use the population builder.</div>')+'</div>'+
      '<div class="panel stack"><h3>Cell labels</h3><div class="small">Build phenotypes from positive and negative calls or assign labels to existing clusters. Original columns are preserved.</div>'+
      '<div class="row">'+btn('phenotypeOpen','Define phenotypes')+btn('annotateOpen','Annotate clusters')+'</div>'+
      (labels.length?'<div class="controlrow">'+sel('popReportColumn','Summarize labels',labels,firstLabel)+reportButton('labelReport','Add full-section counts by label')+'</div>':'')+'</div>'+
      '<div class="panel stack"><h3>Quality control</h3>'+(flags?'<div class="row">'+['Pass','Fail','Review'].map(s=>btn('show'+s,s+' · '+fmt(flags.filter(v=>v===s).length),qcFilter===s?'onbtn':'')).join('')+btn('showAllQC','All','flat')+'</div>':
        '<div class="small">Review area, DNA intensity, cycle consistency and ROI membership.</div>')+
      '<div class="row">'+btn('qcManage',flags?'Review QC settings':'Set QC rules')+
      (flags||M.cols.QC_Pass?reportButton('qcReport','Add the current QC results'):'')+'</div>'+'</div></div></div></div>';
    bindReport('popReport','Gates and populations',()=>({type:'populations',id:M.meta.id,ids:null}));
    bindReport('labelReport','Cell labels',()=>({type:'labels',id:M.meta.id,column:val('popReportColumn')}));
    bindReport('qcReport','Quality control',()=>({type:'qc',id:M.meta.id}));
    call('gateOpen',()=>gateDlg());call('qcStart',qcDlg);call('qcManage',qcDlg);call('popSnapshot',saveSelection);
    call('gateImport',importGates);call('gateExport',()=>action({action:'export',mode:'gates',ids_sections:activeOnly()},'Exporting gates…'));
    call('phenotypeOpen',phenotypes);call('annotateOpen',annotate);
    if(flags){
      for(const s of ['Pass','Review','Fail'])call('show'+s,()=>{qcFilter=s;scopeChange();});
      call('showAllQC',()=>{qcFilter='';scopeChange();});
    }
    host.querySelectorAll('[data-gateedit]').forEach(b=>b.onclick=guard(()=>gateDlg(rules[+b.dataset.gateedit])));
    const pick=k=>{select(M.rows.filter(i=>M.cols[k][i]===1),k);preview();toast(fmt(M.selected.size)+' cells selected in scope');};
    host.querySelectorAll('[data-pop]').forEach(b=>b.onclick=()=>pick(saved[+b.dataset.pop]));
    host.querySelectorAll('[data-gatepick]').forEach(b=>b.onclick=()=>pick(ruleName(rules[+b.dataset.gatepick])));
    function clause(id){
      const k=val(id);
      if(k==='@selected')return {ids:ids()};
      return k?{column:k.slice(2),value:val(id+'Value')}:{};
    }
    function expression(){
      const a=clause('popA'),op=val('popOp');
      return op?{a,op,b:clause('popB')}:{a};
    }
    function evaluate(){
      const {a,op,b}=expression(),result=[];
      let parentN=0,unknown=0;
      const test=(term,i)=>{
        if(term.ids)return M.selected.has(i);
        if(!term.column)return true;
        const v=M.cols[term.column][i];
        return v==null?null:String(v)===term.value;
      };
      for(let i=0;i<M.meta.n;i++){
        const av=test(a,i),bv=b?test(b,i):true;
        if(av)parentN++;
        const other=op==='EXCEPT'&&bv!==null?!bv:bv;
        const yes=op==='OR'?(av||other?true:av===null||other===null?null:false):
          av===false||other===false?false:av===null||other===null?null:true;
        if(yes)result.push(i);else if(yes===null)unknown++;
      }
      return {result,parentN,unknown,op,snapshot:a.ids||b?.ids};
    }
    function preview(){
      const {result,parentN,unknown,op,snapshot}=evaluate();
      $('popTarget').disabled=!!snapshot;
      if(snapshot)$('popTarget').value='one';
      $('popPreview').textContent=fmt(result.length)+' cells · '+percent(result.length,M.meta.n)+' of section'+
        (op&&op!=='OR'?' · '+percent(result.length,parentN)+' of parent':'')+(unknown?' · '+fmt(unknown)+' unknown':'');
    }
    function changeSource(id){
      const k=val(id),col=k.slice(2),values=levels(col);
      $(id+'Value').parentElement.hidden=!k.startsWith('c:');
      $(id+'Value').innerHTML=opt(values,bins.includes(col)?'1':values[0]);preview();
    }
    for(const id of ['popA','popB']){
      change(id,()=>changeSource(id));change(id+'Value',preview);changeSource(id);
    }
    change('popOp',()=>{$('popSecond').hidden=!val('popOp');preview();});
    call('popSee',()=>{
      const all=new Set(evaluate().result);select(M.rows.filter(i=>all.has(i)));preview();toast(fmt(M.selected.size)+' cells selected');
    });
    call('popSave',()=>{
      const def=expression();
      if([def.a,def.b].some(term=>term?.ids?.length===0))throw Error('Select cells before using Current selection.');
      return action({action:'pop',ids_sections:def.a.ids||def.b?.ids?activeOnly():chosen(val('popTarget')),definition:{name:requireName('popName'),...def}});
    });
  }

  function importGates(){
    modal('Import thresholds','<label>Gate definitions or threshold table<input type="file" id="gFile" accept=".json,.csv,.tsv,.xlsx"></label>'+
      sel('gFileUnits','Wide table units',[['cycif','CyCIF · strict > exp(cutoff)'],['ln','Natural log · inclusive'],['raw','Raw · inclusive']],'cycif')+
      '<div class="small">JSON preserves its own comparison operators and scales. Wide tables use slideName as the first column. For Excel use a Gating sheet or a workbook with one sheet.</div>'+
      chooseTarget()+check('gFileReplace','Allow recalculation of existing binary calls')+btn('gLoad','Import and apply','primary'));
    change('gFile',()=>{$('gFileUnits').disabled=/\.json$/i.test($('gFile').files[0]?.name||'');});
    call('gLoad',async()=>{
      const file=await rawFile($('gFile').files[0]);
      if(!checked('gFileReplace')&&/\.json$/i.test(file.name)){
        const spec=JSON.parse(await $('gFile').files[0].text());
        if(spec.gates?.some(r=>r.replace))throw Error('This file requests replacement. Check the recalculation option to continue.');
      }
      return action({action:'gates',file,units:val('gFileUnits'),overwrite:checked('gFileReplace'),ids_sections:target()},'Applying thresholds…');
    });
  }

  function gateDlg(rule){
    // Never round an existing threshold just because it is being displayed.
    const binariesCached=new Set(binaries().filter(k=>k.endsWith('p')&&M.cols[k.slice(0,-1)]));
    const singles=M.meta.rules.gates.filter(r=>!r.pair), choices=markers().filter(k=>!binariesCached.has(k));
    function current(k){return singles.find(r=>r.marker===k);}
    if(!choices.length)throw Error('Import numeric source markers to define gates.');
    const x=rule?.marker||rule?.pair?.[0]||[right.x,'CD45',singles[0]?.marker,choices[0]].find(k=>choices.includes(k)&&!/^UMAP|^tSNE/i.test(k))||choices[0];
    const y=rule?.pair?.[1]||[right.y,'ECAD',...choices].find(k=>k!==x&&choices.includes(k)&&!/^UMAP|^tSNE/i.test(k))||choices[1];
    const units=[['raw','Raw'],['ln','Natural log'],['cycif','CyCIF']];
    const row=(axis,marker)=>'<div class="controlrow" id="gRow'+axis+'">'+sel('g'+axis,axis+' marker',choices,marker)+
      sel('gUnits'+axis,'Cutoff units',units,'raw')+sel('gOp'+axis,'Operator',[['>=','≥'],['>','>']],'>=')+
      input('gCut'+axis,'Threshold','','number','step="any"')+'</div>';
    modal('Set gates','<div class="row">'+sel('gDim','Gate',choices.length>1?[[1,'1D · histogram'],[2,'2D · scatter']]:[[1,'1D · histogram']],rule?.marker?1:choices.length>1?2:1)+
      sel('gScale','Plot scale',['raw','asinh'],'raw')+check('gPair','Save double-positive call',true)+check('gLock','Hold X fixed')+'</div>'+
      row('X',x)+row('Y',y)+'<div class="plot" style="height:240px"><canvas id="gPreview" aria-label="Gate preview"></canvas></div>'+
      '<div id="gStats" class="tip"></div><div class="small">Preview uses the current scope. Applying classifies every row in each chosen section. CyCIF uses raw intensity &gt; exp(cutoff). Missing values remain blank.</div>'+
      '<div class="row">'+chooseTarget()+check('gReplace','Recalculate existing source calls')+'</div>'+
      '<div class="row right">'+btn('gExplore','Preview in Explore')+reportButton('gateReport','Add the gate preview without applying the proposed thresholds')+btn('gApply','Apply gates','primary')+'</div>',true);
    const original={},lastUnit={};
    function fill(axis){
      const name=val('g'+axis),saved=current(name),values=M.cols[name].filter(Number.isFinite).sort((a,b)=>a-b);
      const unit=saved?.scale==='cycif'?'cycif':saved?.scale==='ln'&&saved.threshold>0?'ln':'raw';
      const cutoff=saved?saved.threshold:values[Math.floor(values.length/2)];
      $('gUnits'+axis).value=unit;
      $('gOp'+axis).value=unit==='cycif'?'>':saved?.op||'>=';
      $('gCut'+axis).value=unit==='ln'?Math.log(cutoff):String(cutoff);
      lastUnit[axis]=unit;
      original[axis]={rule:saved,cut:val('gCut'+axis),unit,op:val('gOp'+axis)};
    }
    function settings(axis){
      const marker=val('g'+axis),unit=val('gUnits'+axis),cut=val('gCut'+axis),op=val('gOp'+axis);
      if(!cut||!Number.isFinite(Number(cut)))throw Error('Enter a numeric cutoff for '+marker+'.');
      const before=original[axis];
      if(before.rule&&before.cut===cut&&before.unit===unit&&before.op===op)return {...before.rule};
      let threshold=Number(cut);
      if(unit!=='raw'){
        const raw=Math.exp(threshold);
        if(!Number.isFinite(raw)||raw<=0)throw Error('Choose a log cutoff within range.');
        if(unit==='ln'){
          const decimal=Number(raw.toPrecision(15));
          threshold=Math.log(decimal)===threshold?decimal:raw;
        }
      }
      return {marker,threshold,op,scale:unit};
    }
    function plan(){
      const two=val('gDim')==='2',a=settings('X'),b=two?settings('Y'):null;
      if(two&&a.marker===b.marker)throw Error('Choose different X and Y markers.');
      const rules=b?[a,b]:[a];
      if(b&&checked('gPair'))rules.push({pair:[a.marker,b.marker]});
      const raw=r=>r.scale==='cycif'?Math.exp(r.threshold):r.threshold;
      const spec={kind:b?'scatter':'hist',x:a.marker,marker:a.marker,log:val('gScale'),gate_x:raw(a),
        color:'',tool:'box',preview:50000,dot_size:2,palette:'viridis'};
      if(b)Object.assign(spec,{y:b.marker,gate_y:raw(b)});
      return {spec,rules,a,b};
    }
    function redraw(){
      const two=val('gDim')==='2';
      $('gRowY').hidden=!two;$('gPair').parentElement.hidden=!two;$('gLock').parentElement.hidden=!two;
      for(const axis of ['X','Y']){
        const lock=axis==='X'&&two&&checked('gLock'),cycif=val('gUnits'+axis)==='cycif';
        if(cycif)$('gOp'+axis).value='>';
        for(const k of ['g','gCut','gUnits'])$(k+axis).disabled=lock;
        $('gOp'+axis).disabled=lock||cycif;
      }
      try{
        const {spec,a,b}=plan(),nums=[0,0,0,0];
        const test=(r,v,raw)=>r.op==='>'||r.scale==='cycif'?v>raw:v>=raw;
        for(const i of M.rows){
          const x=M.cols[a.marker][i],y=b?M.cols[b.marker][i]:0;
          if(!Number.isFinite(x)||!Number.isFinite(y))continue;
          nums[Number(test(a,x,spec.gate_x))+(b&&test(b,y,spec.gate_y)?2:0)]++;
        }
        const n=nums.reduce((a,b)=>a+b,0);
        const labels=b?['−−','+−','−+','++']:['Negative','Positive'];
        $('gStats').textContent=labels.map((label,j)=>label+' '+fmt(nums[j])+' ('+percent(nums[j],n)+')').join('  ·  ')+'  ·  Missing '+fmt(M.rows.length-n);
        window.drawChart($('gPreview'),spec);
        $('gateReport').disabled=$('gApply').disabled=$('gExplore').disabled=false;
      }catch(e){$('gStats').textContent=e.message;$('gateReport').disabled=$('gApply').disabled=$('gExplore').disabled=true;}
    }
    for(const axis of ['X','Y']){
      fill(axis);
      change('g'+axis,()=>{fill(axis);redraw();});
      $('gCut'+axis).oninput=redraw;
      change('gOp'+axis,redraw);
      change('gUnits'+axis,()=>{
        const prev=lastUnit[axis],next=val('gUnits'+axis),box=$('gCut'+axis);
        if(box.value!=='' && (prev==='raw')!==(next==='raw')){
          const value=Number(box.value);
          const transformed=next==='raw'?Math.exp(value):Math.log(value);
          box.value=Number.isFinite(transformed)?String(transformed):'';
        }
        if(prev==='cycif'&&next!=='cycif')$('gOp'+axis).value='>=';
        lastUnit[axis]=next;redraw();
      });
    }
    for(const id of ['gDim','gScale','gLock'])change(id,redraw);
    bindReport('gateReport','Gate preview',()=>reportPlot(plan().spec));
    call('gExplore',()=>{right={...right,...plan().spec};delete right.group;if(right.kind==='hist')delete right.gate_y;closeModal();go('Explore');});
    call('gApply',()=>action({action:'gates',ids_sections:target(),spec:{version:1,gates:plan().rules},overwrite:checked('gReplace')},'Applying gates…'));
    requestAnimationFrame(()=>{if($('gPreview'))redraw();});
  }

  function phenotypes(){
    const calls=binaries();
    if(!calls.length)throw Error('Apply a gate or create a binary population first.');
    modal('Rule-based phenotypes',input('phName','Output column',suggest('Phenotype'))+
      '<div class="small">Each row defines a label. All required positive and negative calls must match. Multiple matches are Ambiguous. Results are saved as a new column. Rerun after changing gates.</div>'+
      '<div class="tablebox"><table><thead><tr><th>Label</th>'+calls.map(k=>'<th>'+esc(k)+'</th>').join('')+'<th></th></tr></thead><tbody id="phRows"></tbody></table></div>'+
      '<div class="split">'+btn('phAdd','+ Add phenotype')+chooseTarget()+'</div>'+
      '<div class="row right">'+btn('phApply','Apply labels','primary')+'</div>',true);
    let i=0;
    function insert(){
      const tr=document.createElement('tr');i++;
      tr.innerHTML='<td><input id="phLabel'+i+'" aria-label="Phenotype name" style="min-width:120px" placeholder="Label"></td>'+
        calls.map((c,j)=>'<td><select id="phCall'+i+'_'+j+'" aria-label="'+esc(c)+'" style="min-width:76px"><option value="">Any</option><option value="1">+</option><option value="0">−</option></select></td>').join('')+
        '<td><button class="mini" aria-label="Remove phenotype">Remove</button></td>';
      tr.querySelector('button').onclick=()=>tr.remove();$('phRows').append(tr);
    }
    insert();call('phAdd',insert);
    call('phApply',()=>{
      const rules=Array.from($('phRows').rows,tr=>{
        const label=tr.querySelector('input').value.trim(),positive=[],negative=[];
        tr.querySelectorAll('select').forEach((node,j)=>{
          if(node.value==='1')positive.push(calls[j]);
          if(node.value==='0')negative.push(calls[j]);
        });
        if(!label||!(positive.length+negative.length))throw Error('Each row needs a label and at least one required call.');
        return {label,positive,negative};
      });
      if(!rules.length)throw Error('Define at least one phenotype.');
      return action({action:'phenotype',ids_sections:target(),name:requireName('phName'),rules});
    });
  }

  function annotate(){
    const columns=discrete();
    if(!columns.length)throw Error('Choose a column with 1–256 distinct labels.');
    modal('Annotate clusters','<div class="two">'+sel('anColumn','Source column',columns,
      ['Cluster','ClusterID','final_topics'].find(k=>columns.includes(k))||columns[0])+
      input('anName','Output column',suggest('ClusterAnnotation'))+'</div>'+
      '<div class="small">Reuse a label to combine groups. Blank labels retain the original value. Check cluster identities before applying names across sections.</div>'+
      '<div class="tablebox"><table><thead><tr><th>Group</th><th>Cells</th><th>New label</th></tr></thead><tbody id="anRows"></tbody></table></div>'+
      '<div class="split">'+chooseTarget()+btn('anApply','Save labels','primary')+'</div>');
    let keys;
    function refresh(){
      const source=val('anColumn'),counts=new Map();
      for(const v of M.cols[source])if(v!=null)counts.set(String(v),(counts.get(String(v))||0)+1);
      keys=levels(source);
      $('anRows').innerHTML=keys.map((key,i)=>'<tr><td>'+esc(key)+'</td><td>'+fmt(counts.get(key))+
        '</td><td><input id="anLabel'+i+'" placeholder="'+esc(key)+'" aria-label="Label for '+esc(key)+'"></td></tr>').join('');
    }
    refresh();change('anColumn',refresh);
    call('anApply',()=>{
      const labels=Object.fromEntries(keys.map((k,i)=>[k,val('anLabel'+i).trim()]).filter(([,s])=>s));
      if(!Object.keys(labels).length)throw Error('Enter a new label for at least one group.');
      return action({action:'label',column:val('anColumn'),name:requireName('anName'),labels,ids_sections:target()});
    });
  }

  const qcMemory=new Map();
  function qcDlg(){
    const all=markers(), dna=all.filter(k=>/^(DNA|DAPI|Hoechst)/i.test(k)),rois=binaries().filter(k=>k.startsWith('ROI_'));
    const saved=qcMemory.get(M.meta.id)||{};
    const limits=(key,label,defaultCol)=>{
      const rule=saved[key]||{},id='qc'+key.toUpperCase().replace('AREA','Area').replace('CYCLE','Cycle');
      return '<section class="panel stack">'+check(id,label,!!saved[key])+
        '<div class="three">'+sel(id+'Col',key==='cycle'?'Reference':'Measurement',all,rule.column||rule.reference||defaultCol)+
        input(id+'Lo','Lower limit',rule.lo??'','number','placeholder="Auto" step="any"')+input(id+'Hi','Upper limit',rule.hi??'','number','placeholder="Auto" step="any"')+
        '</div>'+(key==='cycle'?'<div class="small">Compare the median-centered ln(reference / target) for each selected target.</div><div class="checklist" id="qcTargets">'+
          (dna.length>1?dna:all).map((k,i)=>check('qcT'+i,k,rule.targets?rule.targets.includes(k):dna.includes(k)&&k!==dna[0])).join('')+'</div>':'')+'</section>';
    };
    const role=k=>saved.roi?.exclude.includes(k)?'exclude':saved.roi?.include.includes(k)?'include':'annotation';
    const status=M.cols.QC_Status;
    modal('Cell quality control',
      '<div class="small">Enable each test to apply it to the full section. Leave both limits blank to estimate per section using the median and MAD, or enter inclusive bounds. Missing and nonpositive values require review. Explicit failures take priority.</div>'+
      (status?'<div class="row">'+['Pass','Review','Fail'].map(k=>btn('qcView'+k,k+' · '+fmt(status.filter(s=>s===k).length),qcFilter===k?'onbtn':'')).join('')+btn('qcViewAll','All QC statuses')+btn('qcExport','QC CSV','flat')+reportButton('qcRunReport','Add the previously applied QC results')+'</div>':'')+
      '<div class="two"><div class="stack">'+limits('area','Cell area · raw',all.find(k=>/^area$|^cellarea$/i.test(k))||all[0])+
      limits('dna','DNA intensity · ln',dna[0]||all[0])+'</div>'+limits('cycle','Cycle consistency',dna[0]||all[0])+'</div>'+
      (rois.length?'<div class="panel stack"><h3>Region roles</h3><div class="small">Include keeps the union. Exclude wins in overlaps. Annotation is neutral.</div><div class="three scroll">'+
        rois.map((r,i)=>sel('qcR'+i,r.slice(4),[['annotation','Annotation'],['include','Include'],['exclude','Exclude']],role(r))).join('')+'</div></div>':'')+
      '<div class="split">'+chooseTarget()+btn('qcApply','Apply QC','primary')+'</div>',true);
    bindReport('qcRunReport','Quality control',()=>({type:'qc',id:M.meta.id}));
    if(status){
      for(const k of ['Pass','Review','Fail','All'])call('qcView'+k,()=>{qcFilter=k==='All'?'':k;closeModal();scopeChange();});
      call('qcExport',()=>{
        const columns=['CellID','QC_Area','QC_DNA','QC_Cycle','QC_ROI','QC_Pass','QC_Status','QC_Reason'].filter(c=>M.cols[c]);
        const rows=[columns.join(',')];
        for(let i=0;i<M.meta.n;i++)rows.push(columns.map(c=>'"'+String(M.cols[c][i]??'').replaceAll('"','""')+'"').join(','));
        const url=URL.createObjectURL(new Blob([rows.join('\r\n')],{type:'text/csv;charset=utf-8'}));
        const link=document.createElement('a');link.href=url;link.download='Mosaic-QC.csv';link.click();setTimeout(()=>URL.revokeObjectURL(url),3000);
      });
    }
    const candidates=dna.length>1?dna:all;
    function reference(){
      candidates.forEach((k,i)=>{$('qcT'+i).disabled=k===val('qcCycleCol');});
    }
    change('qcCycleCol',reference);reference();
    call('qcApply',async()=>{
      const options={};
      for(const [key,id] of [['area','qcArea'],['dna','qcDNA'],['cycle','qcCycle']]){
        if(!checked(id))continue;
        const column=val(id+'Col'),rule=key==='cycle'?{reference:column,targets:candidates.filter((t,i)=>checked('qcT'+i)&&t!==column)}:{column};
        if(key==='cycle'&&!rule.targets.length)throw Error('Choose at least one target distinct from the reference.');
        if(val(id+'Lo')||val(id+'Hi')){
          if(!val(id+'Lo')||!val(id+'Hi')||num(id+'Lo')>num(id+'Hi'))throw Error('Enter both limits in ascending order, or leave both blank.');
          rule.lo=num(id+'Lo');rule.hi=num(id+'Hi');
        }
        options[key]=rule;
      }
      const byRole=role=>rois.filter((k,i)=>val('qcR'+i)===role);
      const include=byRole('include'),exclude=byRole('exclude');
      if(include.length||exclude.length)options.roi={include,exclude};
      if(!Object.keys(options).length)throw Error('Enable a test or select an Include or Exclude region.');
      const ids_sections=target();
      await action({action:'qc',options,ids_sections},'Evaluating cell quality…');
      for(const id of ids_sections)qcMemory.set(id,options);
    });
  }
  Object.assign(window,{populationTab,qcDlg,gateDlg,saveSelection});
})();
