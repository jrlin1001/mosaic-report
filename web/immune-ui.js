'use strict';
// The IFM dialogs use the Spatial tab's section list and explicit population.
function immuneDialog(ids, filter){
  const secs=M.sections.filter(s=>ids.includes(s.id));
  if(!secs.length)throw Error('Choose at least one section.');
  const names=secs[0].columns.filter(c=>secs.every(s=>s.columns.includes(c)));
  const options=[['','Select column'],...names];
  const aliases={
    CD3:['CD3ep','CD3εp','CD3p'],CD8:['CD8ap','CD8αp','CD8p'],SMA:['SMAp','aSMAp','αSMAp'],
    CD45:['CD45p'],'PD-L1':['PD_L1p','PDL1p'],CD4:['CD4p'],CK:['panCKp','CKp','panCytokeratinp']
  };
  const norm=s=>s.replace(/[ _-]/g,'').toLowerCase();
  const match=vals=>vals.map(v=>names.find(n=>norm(n)===norm(v))).find(Boolean)||'';
  const auto=k=>match(aliases[k]);
  const reg=match(['IFM_Region','CT_IM','Compartment','Region']);
  const cohorts=[...new Set(secs.map(s=>s.cohort).filter(Boolean))];
  const models={IFM1:['CD3','CD8'],IFM2:['SMA','CD45','PD-L1','CD4']};
  const labels={CD3:'CD3ε',CD8:'CD8α',SMA:'α-SMA',CD45:'CD45','PD-L1':'PD-L1',CD4:'CD4'};
  const old=M.ifm;
  modal('Immune scores · Orion CRC',
    '<div class="split"><span class="small">'+secs.length+' sections · '+esc(filter||'All cells')+' · One score per specimen</span>'+
    (old?btn('ifmPast','Last results','mini'):'')+'</div>'+
    '<div class="two">'+sel('ifModel','Model',[['IFM1','IFM1 · CD3 and CD8'],['IFM2','IFM2 · four markers'],['both','IFM1 + IFM2'],['custom','Custom · four terms']],'IFM1')+
    sel('ifMethod','Reference',[],'')+'</div><div id="ifRef"></div>'+
    '<div class="stack" id="ifFields"></div>'+
    '<div id="ifLocation" class="stack"></div>'+
    '<div class="small">One point for each positive fraction strictly above its cutoff. Low 0–2 · High 3–4. Set binary calls under Populations before scoring. Sections with the same sample ID within a dataset, patient and timepoint contribute pooled counts. Blank sample IDs use the slide name.</div>'+
    '<div class="split"><span class="tiny">Lin et al., Nature Cancer (2023) · Research use only</span>'+btn('ifRun','Calculate','primary')+'</div>',true);
  if(old)call('ifmPast',()=>immuneResults(ids,filter));
  const keys=()=>val('ifModel')==='both'?[...models.IFM1,...models.IFM2]:(models[val('ifModel')]||[]);
  function fields(){
    const custom=val('ifModel')==='custom';
    $('ifFields').innerHTML=custom?[0,1,2,3].map(i=>'<div class="two">'+sel('ifGate'+i,'Gate '+(i+1),options,auto(i%2?'CD8':'CD3'))+
      sel('ifZone'+i,'Compartment',[['CT','Tumor center'],['IM','Invasive margin']],i<2?'CT':'IM')+'</div>').join(''):
      '<div class="two">'+keys().map(k=>sel('ifGate'+k,labels[k]+' · '+(models.IFM1.includes(k)?'CT and IM':k==='SMA'?'CT':'IM'),options,auto(k))).join('')+'</div>';
    const opts=[['median','Cohort medians'],...(!custom?[['orion','Orion CRC · 40-case medians']]:[]),['frozen','Load reference.json']];
    if(val('ifModel')==='IFM1')opts.push(['script','IFM1 · fixed MATLAB cutoffs']);
    $('ifMethod').innerHTML=opt(opts,opts.some(o=>o[0]===val('ifMethod'))?val('ifMethod'):'median');
    method();
  }
  function method(){
    const how=val('ifMethod'),script=how==='script';
    $('ifRef').innerHTML=how==='median'?sel('ifCohort','Fit cutoffs using',[['','All selected complete specimens'],...cohorts],'')+
        '<div class="tiny">Requires ≥2 complete reference specimens. Apply these medians to all selected specimens.</div>':
      how==='frozen'?input('ifFile','Previously exported reference.json','','file','accept=".json"'):
      '<div class="tip">'+(script?'Use the original R1 and R2 labels. Fixed thresholds differ from the publication medians.':
        'Use the eight available marker and region medians from the original 40 CRC specimens. Confirm compatible gates and compartments.')+'</div>';
    const last=val('ifRegions');
    $('ifLocation').innerHTML=sel('ifRegions','Compartment definition',
      [['column','Existing labels · CT and IM'],...(script?[]:[['masks','Two disjoint ROI columns'],['knn','Estimate from tumor gate · two-sided margin']])],
      script?'column':last||((auto('CK')||!reg)?'knn':'column'))+'<div id="ifRegionOptions"></div>';
    change('ifRegions',regionOptions);regionOptions()
  }
  function regionOptions(){
    const mode=val('ifRegions');
    $('ifRegionOptions').innerHTML=mode==='knn'?'<div class="three">'+sel('ifTumor','Tumor gate · pan-CK',options,auto('CK'))+
      input('ifK','Nearest cells',25,'number','min="1"')+input('ifWidth','Margin each side (µm)',100,'number','min="0.01" step="any"')+
      '</div><div class="tiny">Estimate from calibrated centroids. Cells on either side within the selected distance of an opposite-class centroid form the margin.</div>':
      mode==='masks'?'<div class="two">'+sel('ifCT','CT membership',options,match(['ROI_CT','CT']))+sel('ifIM','IM membership',options,match(['ROI_IM','IM']))+'</div>':
      '<div class="three">'+sel('ifColumn','Column',options,reg)+input('ifCT','CT label',reg==='Compartment'?'CT':'1')+input('ifIM','IM label',reg==='Compartment'?'IM':'2')+
      '</div><div class="tiny">Other labels are excluded. The standard kNN Region 2 is outside-only. Use the two-sided estimate or provide the paper’s CT and IM labels for replication.</div>';
  }
  change('ifModel',fields);change('ifMethod',method);fields();
  call('ifRun',async()=>{
    const cfg={model:val('ifModel'),method:val('ifMethod'),regions:val('ifRegions'),filter,
      markers:Object.fromEntries(keys().map(k=>[k,val('ifGate'+k)]))};
    if(cfg.model==='custom')cfg.terms=[0,1,2,3].map(i=>({marker:val('ifGate'+i),region:val('ifZone'+i)}));
    if(cfg.regions==='knn')Object.assign(cfg,{tumor:val('ifTumor'),k:num('ifK'),width:num('ifWidth')});
    else Object.assign(cfg,{column:val('ifColumn'),ct:val('ifCT'),im:val('ifIM')});
    if(cfg.method==='median')cfg.cohort=val('ifCohort');
    const payload={action:'ifm',settings:cfg,ids_sections:ids};
    if(cfg.method==='frozen')payload.reference=await rawFile($('ifFile').files[0]);
    await action(payload,'Computing compartment fractions…');
    immuneResults(ids,filter)
  });
}

function immuneResults(ids,filter){
  const r=M.ifm;
  const pct=v=>v==null?'—':(v*100).toFixed(3)+'%';
  const table=(head,rows)=>'<div class="tablebox" style="max-height:290px"><table><thead><tr>'+head.map(x=>'<th>'+esc(x)+'</th>').join('')+
    '</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(v=>'<td>'+esc(v??'—')+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
  const col=r.settings.output_column;
  const methods={median:'Cohort medians',script:'MATLAB fixed',orion:'Orion CRC medians',frozen:'Frozen cutoffs'};
  modal('Immune scores · run '+r.run,
    '<div class="split"><div class="small">'+methods[r.settings.method]+' · '+r.sections.length+' sections · Saved snapshot</div>'+btn('ifExport','Export score ZIP','primary')+'</div>'+
    table(['ID','Dataset','Patient','Sample','Time','Cohort','Model','CT','IM','Score','Group'],r.scores.map(o=>[o.specimen,o.dataset,o.patient,o.sample,o.timepoint,o.cohort,o.model,o.CT,o.IM,o.score,o.group]))+
    (r.scores.some(o=>o.score==null)?'<div class="warning">Specimens with a missing compartment are unscored and excluded from the reference.</div>':'')+
    '<h3>Component fractions</h3>'+
    table(['ID','Model','Gate','Region','Positive','Total','Fraction','Cutoff','Point'],r.components.map(o=>[o.specimen,o.model,o.column,o.region,o.positive,o.denominator,pct(o.fraction),pct(o.cutoff),o.vote]))+
    '<div class="tiny">Full precision in CSV · '+esc(col)+' codes 1 = center, 2 = margin, 0 = outside. Recalculate after changes to gates or sections.</div>'+
    '<div class="row">'+btn('ifAgain','New run')+(M.cols[col]?btn('ifMap','Show regions'):'')+btn('ifBubble','+ Bubble plot')+reportButton('ifReport','Add all specimen scores and component fractions')+'</div>',true);
  bindReport('ifReport','Immune scores',()=>({type:'ifm',run:r.run}));
  call('ifExport',()=>action({action:'export',mode:'ifm',run:r.run},'Preparing scores…'));
  call('ifAgain',()=>immuneDialog(ids,filter));
  if($('ifMap'))call('ifMap',()=>{Object.assign(left,{kind:'map',marker:col,mode:5});closeModal();go('Explore')});
  call('ifBubble',()=>{
    const data=r.components.filter(o=>o.vote!=null).map(o=>({specimen:'#'+o.specimen+' '+o.sample,
       component:o.model+' '+o.marker+' '+o.region,fraction:o.fraction,vote:o.vote,positive:o.positive,n:o.denominator}));
    add({kind:'bubble',source_kind:'summary',summary_name:'IFM fractions · run '+r.run,summary_rows:data,x:'component',y:'specimen',
      size:'fraction',color:'vote',x_type:'categorical',y_type:'categorical',title:'Immune score components',palette:'viridis',dot_size:12},null);closeModal()
  });
}
