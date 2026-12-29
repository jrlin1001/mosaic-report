/* Linked plots of measured cell data. All selections are evaluated on the
   full population, even when the canvas uses a deterministic preview. */
(() => {
  'use strict';
  const charts = new WeakMap();
  const ink = '#172f44', gray = '#cfd9e0', teal = '#097e73', accent = '#ed6623';
  const hues = ['#097e73','#5643a0','#de812f','#2d689f','#b33f72','#60a84d','#982d35',
    '#258fa6','#bcad36','#9d6239','#b883cb','#006045','#db5331','#4e60ca',
    '#d74b9a','#444b5d','#79a4db','#b75c4a','#00768a','#836a24'];
  const ramps = {
    viridis: ['440154','482878','3e4989','31688e','26828e','1f9e89','35b779','6ece58','b5de2b','fde725'],
    jet: ['000080','0000ff','007fff','00ffff','7fff7f','ffff00','ff7f00','ff0000','800000'],
    blue: ['f7fbff','c6dbef','6baed6','2171b5','08306b'],
    teal: ['f7fcfd','ccece6','66c2a4','238b45','00441b']
  };
  const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
  const number = x => x == null || x === '' ? NaN : +x;
  const fmt = n => Math.abs(n) >= 1e5 ? n.toExponential(1) : String(+n.toPrecision(4));
  const palette = name => {
    const stops = (ramps[name] || ramps.viridis).map(s => s.match(/../g).map(v => parseInt(v,16)));
    const range = Array.from({length:256}, (_,i) => {
      const t=i*(stops.length-1)/255, j=Math.min(stops.length-2,Math.floor(t));
      return 'rgb(' + stops[j].map((c,k) => Math.round(c+(stops[j+1][k]-c)*(t-j))).join(',') + ')';
    });
    return v => range[Math.round(clamp(v || 0,0,1)*255)];
  };

  // Same 144² count grid and Gaussian smoothing as the export renderer.
  function surface(points, lo, hi, bottom, top) {
    const n=144, index=p=>clamp(Math.floor((p.x-lo)*n/(hi-lo)),0,n-1)
        + n*clamp(Math.floor((p.y-bottom)*n/(top-bottom)),0,n-1);
    const bins=new Float64Array(n*n);
    for (const p of points) if (+p.v===1) bins[index(p)]++;
    const mirror=t=>t<0 ? -1-t : t>=n ? 2*n-t-1 : t;
    const kernel=Array.from({length:19},(_,i)=>Math.exp(-.5*((i-9)/2.3)**2));
    const sum=kernel.reduce((a,b)=>a+b,0);
    function smooth(src, vertical) {
      const dst=new Float64Array(n*n);
      for (let i=0;i<n*n;i++) {
        const x=i%n, y=Math.floor(i/n);
        for (let j=-9;j<=9;j++) {
          const k=vertical ? x+n*mirror(y+j) : mirror(x+j)+y*n;
          dst[i]+=src[k]*kernel[j+9]/sum;
        }
      }
      return dst;
    }
    const z=smooth(smooth(bins,false),true), max=Math.max(...z);
    function contour(ctx, X, Y) {
      if (!max) return;
      [.18,.4,.65,.85].forEach((v,i)=>{
        ctx.beginPath();
        const level=max*v;
        for(let y=0;y<n-1;y++) for(let x=0;x<n-1;x++) {
          const k=y*n+x, a=z[k], b=z[k+1], c=z[k+1+n], d=z[k+n];
          if (Math.max(a,b,c,d)<level || Math.min(a,b,c,d)>=level) continue;
          let start=true;
          function cross(u,w,dx,dy,sx,sy) {
            if ((u>=level)===(w>=level)) return;
            const t=(level-u)/(w-u);
            const px=X(lo+(x+.5+dx+t*sx)*(hi-lo)/n);
            const py=Y(bottom+(y+.5+dy+t*sy)*(top-bottom)/n);
            if (start) ctx.moveTo(px,py); else ctx.lineTo(px,py);
            start=!start;
          }
          cross(a,b,0,0,1,0); cross(b,c,1,0,0,1);
          cross(c,d,1,1,-1,0); cross(d,a,0,1,0,-1);
        }
        ctx.strokeStyle=['#0c6267','#164060','#c46827','#943f22'][i];
        ctx.lineWidth=1.25; ctx.stroke();
      });
    }
    return {contour, value:p=>z[index(p)], max};
  }

  function prepare(m,s) {
    const map=s.kind==='map', hist=s.kind==='hist', density=s.kind==='density';
    const mode=+s.mode||1, marker=s.marker || (map?s.color:s.x);
    const cat=map && [4,5,6,9,12].includes(mode);
    const binary=map && !cat && ![1,7].includes(mode);
    const tx=x=>map || s.kind==='embedding' ? x : s.log==='ln' ? Math.log(x) :
        s.log==='asinh' ? Math.asinh(x/(+s.cofactor||500)) : x;
    const label=k=>map || s.kind==='embedding' ? k : s.log==='ln' ? 'ln('+k+')' :
        s.log==='asinh' ? 'asinh('+k+' / '+(+s.cofactor||500)+')' : k;
    const xname=map?m.meta.x:hist?marker:s.x, yname=map?m.meta.y:s.y;
    const value=map?marker:hist?s.group:density?'':s.color;
    const xs=m.cols[xname], ys=m.cols[yname], vs=m.cols[value], roi=m.cols[s.roi];
    if (!xs || (!hist && !ys)) throw new Error('Choose available coordinate columns');
    if (value && !vs || map && !value) throw new Error('Choose an available marker');
    if (map && [13,14].includes(mode) && !roi) throw new Error('Choose an ROI membership column');
    let lo=Infinity, hi=-Infinity, bottom=Infinity, top=-Infinity;
    let low=Infinity, high=-Infinity, positive=0, measured=0, maxCount=0;
    const points=[], ids=new Map(), categories=new Map(), raw=[];
    let numeric=true;
    for (const i of m.rows) {
      const x=tx(number(xs[i])), y=hist?0:tx(number(ys[i]));
      if (!Number.isFinite(x) || !Number.isFinite(y)) continue;
      const original=vs?.[i], missing=original==null || original==='';
      const v=missing?null:typeof original==='boolean'?+original:original;
      if (!missing) {
        measured++;
        if (Number.isFinite(+v)) {
          low=Math.min(low,+v); high=Math.max(high,+v);
          if (map && mode===7) raw.push(+v);
        } else numeric=false;
        if (binary && ![0,1].includes(+v)) throw new Error('Choose a binary 0/1 gate for this map');
        if (binary && +v===1) positive++;
        if (cat || (!map && value)) {
          const c=categories.get(v)||{n:0,x:0,y:0};
          c.n++; c.x+=x; c.y+=y; categories.set(v,c);
        }
      }
      lo=Math.min(lo,x); hi=Math.max(hi,x);
      bottom=Math.min(bottom,y); top=Math.max(top,y);
      const p={x,y,i,v,inROI:number(roi?.[i])>0};
      points.push(p); ids.set(i,p);
    }
    if (!points.length) throw new Error('No cells with valid coordinates in this selection');
    if (map && !measured) throw new Error('No measurements in this selection');
    if (map && !cat && !numeric) throw new Error('Choose a numeric marker or a category map');
    const ramp=palette(s.palette), main=s.dot_color||teal;
    let shades=null, bins=null, grid=null, tag='', legend=[], scale=null;
    const dx=hi-lo||1, dy=top-bottom||1;
    if (hist || density) {
      const n=hist?50:64;
      bins=new Uint32Array(hist?n:n*n);
      if (hi===lo) {lo-=.5; hi+=.5;}
      if (!hist && bottom===top) {bottom-=.5; top+=.5;}
      for (const p of points) {
        const ix=clamp(Math.floor((p.x-lo)*n/dx),0,n-1);
        const iy=hist?0:clamp(Math.floor((p.y-bottom)*n/dy),0,n-1);
        p.bin=ix+iy*n;
        maxCount=Math.max(maxCount,++bins[p.bin]);
      }
      if(hist) {
        bottom=0; top=100*maxCount/points.length*1.09;
        for (const p of points) p.y=100*bins[p.bin]/points.length;
      } else scale=[1,maxCount];
    } else if (map) {
      const pad=Math.max(1,Math.max(dx,dy)*.03);
      lo-=pad; hi+=pad; bottom-=pad; top+=pad;
    } else {
      lo-=dx*.045; hi+=dx*.045; bottom-=dy*.045; top+=dy*.045;
    }
    if (binary) {
      tag=positive.toLocaleString()+' positive  ·  '+(100*positive/measured).toFixed(1)+'%';
      if ([3,8,10,11,14].includes(mode)) shades=surface(points,lo,hi,bottom,top);
      if ([3,11].includes(mode) && positive) scale=[0,shades.max];
    } else if (cat || (!map && !density && value && (!numeric || categories.size<=20 ||
                ['ClusterID','final_topics','topics'].includes(value) || hist))) {
      const keys=[...categories.keys()].sort((a,b)=>numeric?a-b:String(a).localeCompare(String(b)));
      const combo=['','#e4b700','#089664',gray,'#cc352f'];
      if (map && mode===6 && keys.some(v=>![1,2,3,4].includes(+v)))
        throw new Error('Choose a column containing four group codes (1–4)');
      keys.forEach((v,i)=>{
        const c=categories.get(v);
        c.color=map && mode===6 ? combo[+v] :
          s.palette && s.palette!=='viridis' ? ramp(.05+.83*i/Math.max(1,keys.length-1)) :
          value==='Region' && [0,1,2].includes(+v) ? ['#a5b1bf','#285ea4','#e29135'][+v] :
          +v===0 ? gray : hues[(Number.isInteger(+v) && +v>0 ? +v-1 : i)%hues.length];
        legend.push([String(v)+(map&&mode===5?' ('+(100*c.n/measured).toFixed(1)+'%)':''),c.color]);
        if (hist) c.counts=new Uint32Array(50);
      });
      if (hist) {
        for (const p of points) if (p.v!=null) categories.get(p.v).counts[p.bin]++;
        top=1.08*Math.max(...[...categories.values()].map(c=>100*Math.max(...c.counts)/c.n));
        for (const p of points) if (p.v!=null) {
          const c=categories.get(p.v); p.y=c.counts[p.bin]*100/c.n;
        }
      }
    } else if (value && measured && !density) {
      let f=Number;
      if (map && mode===1) {
        f=low>Math.E?Math.log:Math.asinh; tag=f===Math.log?'ln':'asinh';
      } else if (map && mode===7) {
        raw.sort((a,b)=>a-b);
        const percentile=p=>{const k=(raw.length-1)*p, j=Math.floor(k);
          return raw[j]+(raw[Math.ceil(k)]-raw[j])*(k-j);};
        low=percentile(.01); high=percentile(.99); tag='Raw · P1–P99';
      }
      scale=[f(low),f(high)];
      for (const p of points) if (p.v!=null)
        p.color=ramp((f(p.v)-scale[0])/(scale[1]-scale[0]||1));
    }
    const cap=+s.preview||0, sample=[];
    // Reproducible stratified sample. Population statistics use every row.
    if (cap>0 && cap<points.length && !hist && !density) {
      let state=42;
      for (let i=0;i<cap;i++) {
        state=(Math.imul(1664525,state)+1013904223)>>>0;
        sample.push(points[Math.floor((i+state/4294967296)*points.length/cap)]);
      }
    }
    return {points,ids,sample:sample.length?sample:points,mode,map,hist,density,cat,binary,bins,
      shades,legend,categories,scale,tag,main,ramp,maxCount,lo,hi,bottom,top,tx,
      xlabel:label(xname),ylabel:hist?'Cells (%)':label(yname),value};
  }

  function paint(q) {
    const {data:d,m,s,w,h,ratio}=q;
    const ctx=q.base.getContext('2d');
    ctx.setTransform(ratio,0,0,ratio,0,0);
    ctx.clearRect(0,0,w,h);
    ctx.font='11px system-ui,sans-serif';
    function text(str,x,y,align='left',color=ink,maxWidth=w) {
      ctx.fillStyle=color; ctx.textAlign=align;ctx.fillText(str,x,y,maxWidth);
    }
    function line(x,y,x2,y2,stroke='#d7e1e7',width=1) {
      ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x2,y2);
      ctx.lineWidth=width;ctx.strokeStyle=stroke;ctx.stroke();
    }
    const extra=d.legend.length||d.scale||d.map?24:0;
    let left=d.map?8:52, right=w-14, t=18, b=h-(d.map?10:45)-extra;
    const centerX=(left+right)/2, centerY=(t+b)/2;
    const rangeX=d.hi-d.lo, rangeY=d.top-d.bottom;
    if (d.map) {
      const factor=Math.min((right-left)/rangeX,(b-t)/rangeY);
      left=centerX-factor*rangeX/2; right=centerX+factor*rangeX/2;
      t=centerY-factor*rangeY/2; b=centerY+factor*rangeY/2;
    }
    const {zoom,panX,panY}=q.view;
    const sx=(right-left)*zoom/rangeX, sy=(b-t)*zoom/rangeY;
    const X=x=>centerX+panX+(x-(d.lo+d.hi)/2)*sx;
    const Y=y=>centerY+panY+(y-(d.bottom+d.top)/2)*sy*(d.map?1:-1);
    q.frame={left,right,t,b,centerX,centerY};
    for (const p of d.points) { p.px=X(p.x); p.py=Y(p.y); }
    if (!d.map) {
      const nx=w<330?3:5, ny=h<280?3:5;
      for (let i=0;i<=nx;i++) {
        const px=left+(right-left)*i/nx;
        line(px,b,px,t,'#eef2f4');
        text(fmt((px-centerX-panX)/sx+(d.lo+d.hi)/2),px,b+15,'center');
      }
      for (let i=0;i<=ny;i++) {
        const py=b-(b-t)*i/ny;
        line(left,py,right,py,'#eef2f4');
        text(fmt((centerY+panY-py)/sy+(d.bottom+d.top)/2),left-5,py+4,'right',ink,40);
      }
      line(left,t,left,b,'#9dadbd'); line(left,b,right,b,'#9dadbd');
      text(d.xlabel,centerX,b+34,'center',ink,right-left);
      ctx.save();ctx.translate(12,centerY);ctx.rotate(-Math.PI/2);
      text(d.ylabel,0,0,'center',ink,b-t);ctx.restore();
    }
    if (d.tag) text(d.tag,9,12,'left','#456074',w*.58);
    if (d.sample.length<d.points.length)
      text('Preview · '+d.sample.length.toLocaleString(),w-7,12,'right','#576f85',w*.38);
    ctx.save();ctx.beginPath();ctx.rect(left,t,right-left,b-t);ctx.clip();
    const size=clamp(+s.dot_size||2,.45,18);
    function dot(p,col,r=size) {
      if (p.px<left-r || p.px>right+r || p.py<t-r || p.py>b+r) return;
      ctx.fillStyle=col;
      if (r<1.2) ctx.fillRect(p.px-r,p.py-r,r*2,r*2);
      else {ctx.beginPath();ctx.arc(p.px,p.py,r,0,Math.PI*2);ctx.fill();}
    }
    ctx.globalAlpha=m.selected?.size && !d.hist ? .36 : .88;
    if (d.hist) {
      function stairs(counts,total,color,fill) {
        ctx.beginPath();ctx.moveTo(X(d.lo),Y(0));
        for (let i=0;i<50;i++) {
          const py=Y(100*counts[i]/total);
          ctx.lineTo(X(d.lo+i*rangeX/50),py);ctx.lineTo(X(d.lo+(i+1)*rangeX/50),py);
        }
        ctx.lineTo(X(d.hi),Y(0));ctx.strokeStyle=color;ctx.lineWidth=1.5;ctx.stroke();
        if (fill) {ctx.fillStyle=color;ctx.globalAlpha=.16;ctx.fill();ctx.globalAlpha=.88;}
      }
      if (d.categories.size) {
        for (const c of d.categories.values()) stairs(c.counts,c.n,c.color,false);
      } else stairs(d.bins,d.points.length,d.main,true);
      if (m.selected?.size) {
        const selected=new Uint32Array(50);
        for (const p of d.points) if (m.selected.has(p.i)) selected[p.bin]++;
        stairs(selected,d.points.length,accent,true);
      }
    } else if (d.density) {
      for (let i=0; i<d.bins.length; i++) if (d.bins[i]) {
        const x=X(d.lo+(i%64)*rangeX/64), y=Y(d.bottom+Math.floor(i/64)*rangeY/64);
        ctx.fillStyle=d.ramp((d.bins[i]-1)/(d.maxCount-1||1));
        ctx.fillRect(x,y,rangeX*sx/64+.25,-rangeY*sy/64-.25);
      }
    } else if (d.binary) {
      for (const p of d.sample) if (p.v!=null && +p.v===0) dot(p,gray,size*.73);
      if (d.mode===13||d.mode===14) for (const p of d.sample)
        if (p.inROI) dot(p,d.mode===13?'#9ea9b6':'#dfbc35',size*.86);
      for (const p of d.sample) if (+p.v===1) {
        if ([2,8,13].includes(d.mode)) dot(p,d.main,size*1.12);
        if ([3,11].includes(d.mode)) dot(p,d.ramp(d.shades.value(p)/d.shades.max),size*1.15);
      }
      if ([8,10,11,14].includes(d.mode)) d.shades.contour(ctx,X,Y);
    } else {
      if (d.cat) for (const p of d.sample) if (p.v!=null && +p.v===0)
        dot(p,d.categories.get(p.v).color,size*.73);
      for (const p of d.sample) {
        if (d.map && (p.v==null || (d.cat && +p.v===0))) continue;
        dot(p,p.color||d.categories.get(p.v)?.color||(d.value?gray:d.main));
      }
      if (d.map && d.mode===9) for (const [label,c] of d.categories) if (+label!==0) {
        const x=X(c.x/c.n),y=Y(c.y/c.n),width=ctx.measureText(label).width+5;
        ctx.fillStyle='white';ctx.fillRect(x-width/2,y-7,width,14);text(label,x,y+4,'center');
      }
    }
    ctx.globalAlpha=1;
    if (m.selected?.size && !d.hist) {
      for (const id of m.selected) {
        const p=d.ids.get(id); if (p) dot(p,accent,Math.max(1.75,size*1.18));
      }
    }
    if (!d.map && s.kind!=='embedding') {
      const gx=X(d.tx(number(s.gate_x))), gy=Y(d.tx(number(s.gate_y)));
      ctx.setLineDash([5,4]);
      if (Number.isFinite(gx)) line(gx,t,gx,b,'#c34823',1.5);
      if (!d.hist&&Number.isFinite(gy)) line(left,gy,right,gy,'#c34823',1.5);
    }
    ctx.restore();
    let x=9;
    if (d.map) {
      const units=+m.meta.um_per_unit || 1;
      const target=Math.min(w*.15,83)*units/sx;
      const step=10**Math.floor(Math.log10(target));
      const dist=step*([5,2,1].find(k=>step*k<=target)||1);
      line(x,h-14,x+dist*sx/units,h-14,ink,2);
      x+=dist*sx/units+6;
      const txt=fmt(dist)+(m.meta.um_per_unit||m.meta.units==='um'?' µm':' px');
      text(txt,x,h-10); x+=ctx.measureText(txt).width+18;
    }
    if (d.legend.length) {
      for (let j=0;j<d.legend.length;j++) {
        const [label,color]=d.legend[j], width=ctx.measureText(label).width;
        if (x+width+18>w-(j<d.legend.length-1?28:0)) {
          text('+'+(d.legend.length-j),x,h-10); break;
        }
        ctx.fillStyle=color;ctx.beginPath();ctx.arc(x+4,h-14,4,0,Math.PI*2);ctx.fill();
        text(label,x+12,h-10); x+=width+23;
      }
    } else if (d.scale) {
      const [a,z]=d.scale.map(fmt), length=Math.max(12,Math.min(135,w-x-105));
      text(a,x,h-10);x+=ctx.measureText(a).width+6;
      for (let i=0;i<length;i++) {ctx.fillStyle=d.ramp(i/length);ctx.fillRect(x+i,h-18,1.1,8);}
      text(z,x+length+6,h-10);
    }
  }

  function overlay(q) {
    const {canvas,base,ratio,m,data,frame}=q;
    const ctx=canvas.getContext('2d');
    ctx.setTransform(1,0,0,1,0,0);ctx.clearRect(0,0,canvas.width,canvas.height);
    ctx.drawImage(base,0,0);
    ctx.setTransform(ratio,0,0,ratio,0,0);
    const p=data.ids.get(m.hovered);
    if (p && inside(p.px,p.py,frame)) {
      ctx.beginPath();ctx.arc(p.px,p.py,6,0,Math.PI*2);ctx.strokeStyle='white';ctx.lineWidth=4;ctx.stroke();
      ctx.strokeStyle=ink;ctx.lineWidth=2;ctx.stroke();
    }
    const drag=q.drag;
    if (drag && !drag.pan) {
      ctx.beginPath();
      if (drag.lasso) {
        drag.path.forEach(([x,y],i)=>i?ctx.lineTo(x,y):ctx.moveTo(x,y));ctx.closePath();
      } else {
        const [x,y]=drag.path[0], [u,v]=drag.path.at(-1);
        ctx.rect(x,data.hist?frame.t:y,u-x,data.hist?frame.b-frame.t:v-y);
      }
      ctx.strokeStyle=teal;ctx.lineWidth=1.5;ctx.stroke();ctx.fillStyle='rgba(9,126,115,.12)';ctx.fill();
    }
  }

  const inside=(x,y,f)=>x>=f.left&&x<=f.right&&y>=f.t&&y<=f.b;
  function handles(q) {
    const c=q.canvas;
    const coords=e=>{const r=c.getBoundingClientRect();return [e.clientX-r.left,e.clientY-r.top];};
    function nearest(x,y) {
      let found=null, best=64;
      if (!inside(x,y,q.frame)) return null;
      for (const p of q.data.sample) {
        const diff=(p.px-x)**2+(p.py-y)**2;
        if(diff<best) {best=diff;found=p.i;}
      }
      return found;
    }
    function refresh() {paint(q);overlay(q);}
    c.style.touchAction='none';
    c.onpointerdown=e=>{
      if (e.button>1) return;
      const [x,y]=coords(e);
      if (!inside(x,y,q.frame)) return;
      c.setPointerCapture(e.pointerId);
      q.drag={path:[[x,y]], pan:e.button===1||q.s.tool==='pan',
        lasso:q.s.tool==='lasso'&&!q.data.hist, px:q.view.panX, py:q.view.panY};
    };
    c.onpointermove=e=>{
      const [x,y]=coords(e), drag=q.drag;
      if (!drag) {
        const i=nearest(x,y);
        if (i!==q.m.hovered) q.m.hover?.(i);
        return;
      }
      const [u,v]=drag.path[0];
      if (drag.pan) {
        q.view.panX=drag.px+x-u;q.view.panY=drag.py+y-v;refresh();
      } else {
        drag.path.push([x,y]);overlay(q);
      }
    };
    c.onpointerleave=()=>{if (!q.drag && q.m.hovered!=null) q.m.hover?.(null);};
    c.onpointercancel=()=>{q.drag=null;overlay(q);};
    c.onpointerup=e=>{
      const drag=q.drag; if (!drag) return;
      q.drag=null;overlay(q);
      if (drag.pan) return;
      const [x,y]=coords(e), [u,v]=drag.path[0];
      const chosen=new Set(e.shiftKey || e.altKey ? q.m.selected : []);
      function add(i) {if (i!=null) e.altKey?chosen.delete(i):chosen.add(i);}
      const xx=drag.path.map(k=>k[0]), yy=drag.path.map(k=>k[1]);
      const l=Math.min(...xx,x), r=Math.max(...xx,x), t=Math.min(...yy,y), b=Math.max(...yy,y);
      if (r-l<3 && b-t<3) {
        // Let a double click reset the viewport without discarding a selection.
        clearTimeout(q.click);
        q.click=setTimeout(()=>{add(nearest(x,y));q.m.select([...chosen]);},250);
        return;
      }
      const path=new Path2D();
      if (drag.lasso) {
        path.moveTo(u,v);for (const p of drag.path) path.lineTo(...p);path.lineTo(x,y);path.closePath();
      }
      const ctx=c.getContext('2d');
      ctx.save();ctx.setTransform(1,0,0,1,0,0);
      for (const p of q.data.points) {
        if (p.px<l||p.px>r||!inside(p.px,p.py,q.frame)) continue;
        if (q.data.hist || (p.py>=t && p.py<=b && (!drag.lasso || ctx.isPointInPath(path,p.px,p.py)))) add(p.i);
      }
      ctx.restore();q.m.select([...chosen]);
    };
    c.onwheel=e=>{
      const [x,y]=coords(e);
      if (!inside(x,y,q.frame)) return;
      e.preventDefault();
      const view=q.view, z=clamp(view.zoom*Math.exp(-.0015*e.deltaY),.25,120);
      const change=z/view.zoom;
      view.panX=view.panX*change+(x-q.frame.centerX)*(1-change);
      view.panY=view.panY*change+(y-q.frame.centerY)*(1-change);
      view.zoom=z;refresh();
    };
    c.ondblclick=e=>{
      e.preventDefault();clearTimeout(q.click);q.drag=null;
      q.view={zoom:1,panX:0,panY:0};refresh();
    };
  }

  window.drawChart=function(canvas,spec) {
    const m=window.M, {width:w,height:h}=canvas.getBoundingClientRect();
    if (w<90 || h<105) return;
    const ratio=window.devicePixelRatio||1;
    const width=Math.round(w*ratio),height=Math.round(h*ratio);
    if (canvas.width!==width||canvas.height!==height) {
      canvas.width=width;canvas.height=height;
    }
    const s=spec, key=JSON.stringify([s,m.meta?.id,m.revision,w,h,ratio]);
    const coordKey=JSON.stringify([s.kind,m.meta?.id,s.x,s.y,s.zoom,s.log]);
    let q=charts.get(canvas);
    try {
      if (!q || q.key!==key || q.rows!==m.rows || q.cols!==m.cols) {
        const view=q?.coordKey===coordKey?q.view:{zoom:+s.zoom||1,panX:0,panY:0};
        clearTimeout(q?.click);
        const base=document.createElement('canvas');base.width=width;base.height=height;
        q={canvas,base,w,h,ratio,m,s,key,coordKey,view,rows:m.rows,cols:m.cols,data:prepare(m,s)};
        charts.set(canvas,q); handles(q);
      }
      q.m=m;
      if (!q.frame || q.selected!==m.selected || q.selectedCount!==m.selected?.size) {
        q.selected=m.selected;q.selectedCount=m.selected?.size;
        paint(q);
      }
      canvas.style.cursor=s.tool==='pan'?'grab':'crosshair';
      overlay(q);
    } catch (err) {
      charts.delete(canvas);
      for (const event of ['pointerdown','pointerup','pointermove','pointercancel','pointerleave','wheel','dblclick'])
        canvas['on'+event]=null;
      const ctx=canvas.getContext('2d');ctx.setTransform(ratio,0,0,ratio,0,0);
      ctx.clearRect(0,0,w,h);ctx.font='13px system-ui,sans-serif';
      ctx.textAlign='center';ctx.fillStyle='#586c80';ctx.fillText(err.message,w/2,h/2,w-20);
    }
  };
})();
