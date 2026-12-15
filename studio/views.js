"use strict";
const $=id=>document.getElementById(id);
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const icons={
  close:'M6 6l12 12M6 18L18 6',add:'M12 5v14M5 12h14', up:'M12 20V4m-7 7l7-7 7 7',down:'M12 3v13m-6-6l6 6 6-6M4 16v5h16v-5',
  pulse:'M3 3v18h18M7 15v-4m5 4V7m5 8V9',filter:'M3 7h4m4 0h10M3 17h10m4 0h4M7 4v6h4V4zM13 14v6h4v-6z',
  file:'M5 3h9l5 5v13H5zM14 3v6h5M9 13h6M9 17h5',
  check:'M4 12l5 5L20 6',date:'M3 5h18v16H3zM3 10h18M8 3v4m8-4v4',
  next:'M9 5l7 7-7 7', arrow:'M3 12h17m-7-7 7 7-7 7',info:'M12 11v6m0-10v.1M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0',
  shop:'M3 10l2-6h14l2 6M4 12v9h16v-9M9 21v-6h6v6M3 10a3 3 0 0 0 6 0 3 3 0 0 0 6 0 3 3 0 0 0 6 0',
  pin:'M3 10h18m-2 0v10H5V10M2 4h20v6H2zM10 14h4'
};
function icon(name){return '<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="'+icons[name]+'"/></svg>'}
const names={cash_net:'当期净收款',order_net:'订单净额',paid:'顾客实付'};
const defs={cash_net:'本期实付减去本期实际发生的退款',order_net:'本期实付减去这些订单截至观察日的全部退款',paid:'统计本期已支付金额，不扣退款'};
const cn=(n,digits=0)=>n.toLocaleString('zh-CN',{minimumFractionDigits:digits,maximumFractionDigits:digits});
const num=v=>v==null?'—':cn(v/100,2);
const money=v=>v==null?'暂不可报':(v<0?'−':'')+'¥'+num(Math.abs(v));
const signed=v=>v==null?'—':(v>0?'+':'')+money(v);
const color=v=>v==null||v===0?'muted':v<0?'neg':'pos';
const day=(d,n)=>{let x=new Date(d+'T00:00:00Z');x.setUTCDate(x.getUTCDate()+n);return x.toISOString().slice(0,10)};
const md=d=>d.slice(5).replace('-','.');
const period=(s,year=false)=>(year?s.start.slice(0,5).replace('-','.'):'')+md(s.start)+' – '+md(day(s.end||s.end_exclusive,-1));
const sum=(rs,fn)=>rs.length&&rs.every(r=>fn(r)!=null)?rs.reduce((n,r)=>n+fn(r),0):null;
function byChange(rs){return [...rs].filter(r=>r.delta_cents!=null).sort((a,b)=>a.delta_cents-b.delta_cents)}
function pct(r){return r.change_percent==null?'':(Number(r.change_percent)>0?'+':'')+r.change_percent+'%'}
function fact(rs,sc){
 const good=byChange(rs),r=good[0];
 if(rs.some(d=>!d.current.complete))return '部分流水缺失，暂停受影响的金额汇总。请先核对缺失批次。';
 if(!r||good.length!==rs.length)return '对照期间的数据不完整，仅展示已有记录，不计算整体增减。';
 const down=r.delta_cents<0;
 const leader=down?r:good.at(-1);
 const title=down?'减少':leader.delta_cents>0?'增加':'持平';
 const effects=leader.effects.filter(e=>Math.sign(e.cents)===Math.sign(leader.delta_cents)).sort((a,b)=>Math.abs(b.cents)-Math.abs(a.cents));
 return (!down&&rs.length>1?'所选门店均未下降。':'')+leader.store+' '+names[sc.metric]+(rs.length>1&&title!=='持平'?(down?'减少最多，':'增加最多，'):'')+'较上期'+title+(title==='持平'?'':(' '+num(Math.abs(leader.delta_cents))+' 元'))+'。'+(effects[0]?'其中，'+effects[0].label+'贡献 '+signed(effects[0].cents)+'。':'');
}
function bridgeText(r){
 const b=r.basis;
 if(b.difference_cents==null)return r.store+' 的退款批次不全，暂不能核对两种口径。';
 return r.store+' 当期净收款 '+money(b.cash_cents)+'，订单净额 '+money(b.order_cents)+'，两者'+(b.difference_cents===0?'相同':'相差 '+num(Math.abs(b.difference_cents))+' 元')+'。'+(b.lines.length?'有 '+b.lines.length+' 笔退款只计入其中一种口径。':'');
}
function issueRows(gaps){
 if(!gaps.length)return '';
 return '<div class="warn">'+icon('info')+'<div><b>数据缺口 · '+gaps.length+' 个批次</b><br>'+gaps.slice(0,3).map(g=>esc(g.day)+' '+(g.kind==='refunds'?'退款':'收款')+' · '+esc(g.reason)).join('<br>')+(gaps.length>3?' 等':'')+'。未将缺失数据按零计算。</div></div>';
}
function rateBox(r){
 return '<span class="'+color(r.delta_cents)+'">'+(pct(r)||signed(r.delta_cents))+'</span>';
}
function kpis(rs,s){
 const val=sum(rs,r=>r.current.cents), last=sum(rs,r=>r.previous.cents);
 const delta=val==null||last==null?null:val-last;
 const paid=sum(rs,r=>r.paid_cents), orders=sum(rs,r=>r.orders),refund=sum(rs,r=>r.refund_cents);
 const prevOrders=sum(rs,r=>r.previous_figures.orders);
 const sub=delta==null?'对照数据不足':'较上期 <b class="'+color(delta)+'">'+signed(delta)+(last>0?'　'+(delta>0?'+':'')+(100*delta/last).toFixed(1)+'%':'')+'</b>';
 const items=[[names[s.metric],money(val),sub],s.metric==='paid'?['实付客单价',orders?money(Math.round(paid/orders)):'—','按支付订单数计算']:['支付金额',money(paid),'未扣除退款'],['支付订单',orders==null?'—':cn(orders)+' <small>笔</small>',prevOrders==null?'上期不可比':'上期 '+cn(prevOrders)+' 笔'],s.metric==='paid'?['分析门店',rs.length+' <small>家</small>','统计口径不扣退款']:['扣除退款',money(refund),s.metric==='cash_net'?'按退款发生日':'按原支付日归属']];
 const ask=[names[s.metric]+'是什么意思？',s.metric==='paid'?'客单价怎么算？':'顾客实付是什么意思？','支付订单数怎么算？',s.metric==='paid'?'':'扣除退款是在什么基础上扣的？'];
 return '<div class="kpis">'+items.map(([l,x,d],i)=>'<div class="kpi '+(!i?'mainK':'')+'"><p>'+(ask[i]?'<button class="explainKpi" data-ask="'+ask[i]+'" title="解释'+l+'" aria-label="解释'+l+'">'+l+icon('info')+'</button>':l)+'</p><strong>'+x+'</strong><div>'+d+'</div></div>').join('')+'</div>';
}
function lineChart(rs,sc){
 let r=rs[0], days=r.current.days,rows=days.map((d,i)=>({day:d.day,v:sum(rs,x=>x.current.days[i].cents),p:sum(rs,x=>x.previous.days[i].cents)}));
 const vals=rows.flatMap(o=>[o.v,o.p]).filter(x=>x!=null), max=Math.max(100,...vals),min=Math.min(0,...vals);
 const step=Math.pow(10,Math.floor(Math.log10((max-min)/4)));const inc=Math.ceil((max-min)/4/step)*step;
 const low=Math.floor(min/inc)*inc,high=Math.ceil(max/inc)*inc;
 const W=620,H=225,L=62,R=22,top=15,B=36;
 const x=i=>L+(W-R-L)*(rows.length===1?.5:i/(rows.length-1)),y=v=>top+(high-v)/(high-low)*(H-top-B);
 let grid='',labels='',marks='',lines='';
 for(let n=low;n<=high;n+=inc){grid+='<path d="M'+L+' '+y(n)+'H'+(W-R)+'" stroke="var(--line)"/><text x="'+(L-12)+'" y="'+(y(n)+4)+'" text-anchor="end">'+cn(n/100,n%100?2:0)+'</text>'}
 for(const k of ['p','v']){
  let path='',current=[];
  function flush(){if(!current.length)return;let d='M'+current.map(i=>x(i)+','+y(rows[i][k])).join(' L');path+=d;current=[]}
  rows.forEach((a,i)=>{if(a[k]==null)flush();else current.push(i)});flush();
  lines+='<path d="'+path+'" fill="none" stroke="'+(k==='v'?'var(--series)':'var(--prior)')+'" stroke-width="'+(k==='v'?2.6:2)+'" '+(k==='p'?'stroke-dasharray="6 6"':'')+' stroke-linejoin="round"/>';
  rows.forEach((a,i)=>{if(a[k]!=null&&(rows.length<17||i===rows.length-1))lines+='<circle cx="'+x(i)+'" cy="'+y(a[k])+'" r="'+(k==='v'?3.8:2.5)+'" fill="white" stroke="'+(k==='v'?'var(--series)':'var(--prior)')+'" stroke-width="2"/>'})
 }
 rows.forEach((o,i)=>{if(i===rows.length-1||i%Math.ceil(rows.length/7)===0&&rows.length-1-i>=Math.ceil(rows.length/14))labels+='<text x="'+x(i)+'" y="212" text-anchor="middle">'+md(o.day)+'</text>';
 let w=(W-L-R)/Math.max(1,rows.length-1);
 marks+='<rect x="'+(x(i)-w/2)+'" y="0" width="'+w+'" height="195" class="point" data-at="'+i+'" tabindex="0" role="button" aria-label="选中 '+o.day+'，可追问当日金额"><title>'+o.day+' 本期 '+money(o.v)+' / 上期 '+money(o.p)+'</title></rect>'});
 const data=rows.map(o=>'<tr><td>'+o.day+'</td><td>'+money(o.v)+'</td><td>'+money(o.p)+'</td></tr>').join('');
 return '<section class="panel trend"><div class="row"><h3>每日趋势</h3><button class="legend" data-ask="趋势图里实线和虚线分别表示什么？" title="解释两条线"><i></i>本期 <i></i>上期 '+icon('info')+'</button></div><div class="cap">'+names[sc.metric]+'合计 · 元　点选日期后可追问</div><svg class="chart" viewBox="0 0 620 225" role="group" aria-label="逐日金额与上期对照，点选日期后可向助手追问">'+grid+labels+lines+marks+'</svg><details><summary>逐日数据 · '+rows.length+' 天</summary><div class="scrolltable"><table><thead><tr><th>日期</th><th>本期</th><th>上期同期</th></tr></thead><tbody>'+data+'</tbody></table></div></details></section>';
}
function barChart(rs,sc){
 const max=Math.max(1,...rs.flatMap(r=>[Math.abs(r.current.cents||0),Math.abs(r.previous.cents||0)]));
 function bar(v,k){return '<div class="barhold"><i class="'+k+(v<0?' negative':'')+'" style="width:'+Math.abs(v||0)*100/max+'%"></i></div>'}
 return '<section class="panel shops"><div class="row"><h3>门店对比</h3><span class="cap">金额 · 元</span></div><div class="cap">本期与上期 · 条长为金额绝对值</div>'+rs.map(r=>'<div class="storebar"><div class="row"><b>'+r.store+'</b>'+rateBox(r)+'</div><div class="pair">'+bar(r.current.cents,'now')+'<strong>'+money(r.current.cents)+'</strong></div><div class="pair">'+bar(r.previous.cents,'previous')+'<span>'+money(r.previous.cents)+'</span></div></div>').join('')+'<button class="link" data-act="ledger">逐笔查看流水 '+icon('arrow')+'</button></section>';
}
function drivers(rs,sc){
 return '<section class="panel wide"><div class="row"><h3>变动拆解</h3><button class="link" data-act="why">计算方式 '+icon('info')+'</button></div><p class="sub">'+esc(fact(rs,sc))+'</p>'+rs.map(r=>{
 let m=Math.max(1,...r.effects.map(v=>Math.abs(v.cents)));
 return '<div class="driver"><div><strong>'+r.store+'</strong><div class="'+color(r.delta_cents)+'">'+signed(r.delta_cents)+'</div></div>'+
 (r.effects.length?r.effects.map((v,i)=>'<button class="effectCell" data-store="'+r.store+'" data-effect="'+['orders','ticket','refund'][i]+'" title="解释 '+r.store+' 的'+v.label+'"><span class="row"><span>'+v.label+'</span><b class="'+color(v.cents)+'">'+signed(v.cents)+'</b></span><span class="diverge"><i style="width:'+Math.abs(v.cents)*50/m+'%;'+(v.cents<0?'right:50%;background:var(--loss-bar)':'left:50%')+'"></i></span></button>').join(''):'<small class="spanall">'+esc(r.rate_unavailable_reason)+'，不计算贡献。</small>')+'</div>'
 }).join('')+'<p class="cap">点选项目可追问。每行独立缩放，左减右增。各项金额相加等于该店本期与上期的差额。</p></section>';
}
function linked(l,store,compact){
 const v=esc(l.event_id)+' / '+esc(l.order_id);
 if(compact)return v+(l.payment_day?'<br><small>'+l.payment_day+' 实付 '+money(l.payment_cents)+'</small>':'');
 return '<button class="link" data-act="original" data-store="'+store+'" data-ref="'+esc(l.event_id)+'">'+v+' '+icon('next')+'</button>'
}
function bridge(rs,sc,compact=false){
 return rs.map(r=>{
  const b=r.basis;
  return '<section class="panel wide bridge"><div class="row"><h3>'+r.store+' · 退款归属</h3>'+(compact?'':'<button class="link" data-act="ledger" data-store="'+r.store+'">核对流水 '+icon('arrow')+'</button>')+'</div><div class="equation">'+[['当期净收款',money(b.cash_cents)],['订单净额',money(b.order_cents)],['两种口径差额',signed(b.difference_cents)]].map(([k,v],i)=>(i?'<span>'+(i===1?'−':'=')+'</span>':'')+'<div><small>'+k+'</small><strong>'+v+'</strong></div>').join('')+'</div>'+
  issueRows(b.gaps)+(b.lines.length?'<div class="scrolltable"><table><thead><tr><th>退款 / 订单</th><th>发生日</th><th>计入日</th><th>归属</th><th>差额贡献</th></tr></thead><tbody>'+b.lines.map(l=>'<tr><td>'+linked(l,r.store,compact)+'</td><td>'+md(l.event_day)+'</td><td>'+md(l.bucket)+'</td><td>'+esc(l.label)+'</td><td class="'+color(l.cents)+'">'+signed(l.cents)+'</td></tr>').join('')+'</tbody></table></div><p class="hint">只列影响差额的退款。计入当期净收款的扣款为负，只计入订单净额的扣款为正。共同计入的退款相互抵消。</p>':b.gaps.length?'':'<p class="hint">没有仅计入一方的退款，两种净额相同。</p>')+'</section>'
 }).join('');
}
function receipts(rs,previous=false){
 return rs.map(r=>{
 const p=previous?r.previous:r.current;
 let t='<h4>'+r.store+' · '+period(p,true)+'　'+money(p.cents)+'</h4>';
 if(!p.complete)return t+issueRows(p.gaps);
 if(!p.entries?.length)return t+'<p class="hint">批次齐全，期间没有相关流水。</p>';
 return t+'<div class="scrolltable"><table><thead><tr><th>订单</th><th>流水</th><th>发生日</th><th>计入日</th><th>金额</th></tr></thead><tbody>'+p.entries.map(e=>'<tr><td>'+esc(e.order_id)+'</td><td>'+esc(e.event_id)+'</td><td>'+md(e.event_day)+'</td><td>'+md(e.bucket)+'</td><td class="'+(e.signed_cents<0?'neg':'')+'">'+signed(e.signed_cents)+'</td></tr>').join('')+'</tbody></table></div>';
 }).join('');
}
function rangeText(sc){return period(sc,true)+'　·　'+sc.stores.join(' / ')+'　·　'+names[sc.metric]+'　·　退款观察至 '+day(sc.cutoff,-1)}
function followups(rs){
 return rs.map(r=>{
  let text;
  if(!r.current.complete||r.basis.gaps.length)text='核查缺失批次，补齐前暂缓采用受影响的数字。';
  else if(r.delta_cents==null)text='核查对照期间是否完整，暂不判断增长。';
  else if(!r.delta_cents)text='金额持平，检查支付和退款是否相互抵消。';
  else {
    const e=[...r.effects].sort((a,b)=>Math.abs(b.cents)-Math.abs(a.cents))[0];
    text=({'订单数变化':'核对开店天数和支付订单记录，确认订单数量变动。','客单价变化':'抽查高金额订单，核实实付客单价变化。','退款变化':'查看跨周退款对应的订单与实际退款日。'})[e.label];
  }
  return r.store+' · '+text
 }).join('\n');
}
function reportParts(rs,sc,first,note){
 const total=sum(rs,r=>r.current.cents);
 const summary='<section class="panel wide"><h3>经营摘要</h3><p class="sub">'+names[sc.metric]+'合计 <strong>'+money(total)+'</strong>。'+esc(fact(rs,sc))+'</p><div class="scrolltable"><table><thead><tr><th>门店</th><th>本期</th><th>上期</th><th>增减</th><th>订单数</th></tr></thead><tbody>'+rs.map(r=>'<tr><td>'+r.store+'</td><td>'+money(r.current.cents)+'</td><td>'+money(r.previous.cents)+'</td><td>'+signed(r.delta_cents)+'</td><td>'+(r.orders??'—')+'</td></tr>').join('')+'</tbody></table></div>'+rs.map(r=>issueRows(r.current.gaps)).join('')+'</section>';
 const calc='<section class="panel wide"><h3>变化来自哪里</h3>'+rs.map(r=>'<p class="sub"><b>'+r.store+'</b>　'+(r.effects.length?r.effects.map(t=>t.label+' '+signed(t.cents)).join('　'):'对照数据不完整，暂不分解。')+'</p>').join('')+'<p class="hint">'+esc(rs[0].effect_method)+'</p></section>';
 const refunds=bridge(rs,sc,true);
 const extra='<section class="panel wide"><h3>待核事项</h3><p class="sub note">'+esc(followups(rs))+'</p><h4>个人备注</h4><p class="sub note">'+esc(note||'尚未添加个人备注。')+'</p></section>';
 const pnl=Profit.rollup(rs,sc,true);
 return (first==='refunds'?refunds+summary+pnl+calc:summary+pnl+calc+refunds)+extra;
}
