"use strict";
let meta,sc,rs=[],draft=null,revision=0,job=null,editFirst='summary',note='',adopted=false;
let pendingTrial=null;
let useModel=false,timer=0,focusStore='',drawerPrev=false,requesting=false,requestTag=0;
const sleep=ms=>new Promise(ok=>setTimeout(ok,ms));
const stepLabel={compare:'经营对比',trend:'每日趋势',refunds:'退款分析',bridge:'口径核对',report:'经营报告',profit:'盈利分析',scenario:'假设试算'};
function toast(s){$('toast').textContent=s;$('toast').hidden=false;clearTimeout(timer);timer=setTimeout(()=>$('toast').hidden=true,3200)}
function say(body,who='assistant',buttons=''){
 const item=document.createElement('div');item.className='bubble '+who;
 item.innerHTML='<div>'+esc(body)+'</div>'+buttons;
 $('log').appendChild(item);$('log').scrollTop=$('log').scrollHeight;
 if(who==='assistant'&&item.offsetHeight>$('log').clientHeight){$('log').scrollTop+=item.getBoundingClientRect().top-$('log').getBoundingClientRect().top}
}
function quick(){
 const qs=sc.dataset==='business'?(sc.view==='scenario'?['S01 月租改到 2500 元','客单价提高10%，订单量下降5%','S01 新增月人工 3000 元']:['S1 一周能赚多少钱？','客单价变化是什么意思？','五家店利润排名']):sc.dataset==='demo'?['哪家店净收款下降最多？','只看第一家，重点分析退款','生成周报，退款分析提前']:['为什么两种口径差了 20 元？','改按原支付订单算','只看实付金额'];
 $('quick').innerHTML=qs.map(x=>'<button data-ask="'+esc(x)+'">'+x+'</button>').join('');
}
function initial(dataset){
 const b=meta.books[dataset];
 return {dataset,stores:b.stores.slice(0,dataset==='business'?3:dataset==='demo'?2:1),start:b.start,end:b.end,cutoff:b.cutoff,metric:'cash_net',view:['demo','business'].includes(dataset)?'compare':'bridge'};
}
async function post(url,data){
 const response=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
 const d=await response.json();
 if(!response.ok)throw Error(typeof d.detail==='string'?d.detail:'请求未通过校验，请核对所选条件。');
 return d;
}
function showEngine(){
 $('mode').innerHTML='<span class="led"></span>'+(useModel?'DeepSeek':'本地解析')+' ⌄';
 $('privacy').textContent=useModel?'常用问答在本机处理，复杂任务发往 DeepSeek 并计费。':'仅本机运行 · 点击切换 DeepSeek';
}
function showOptions(){
 $('modeOptions').innerHTML='<p>金额和交易明细始终在本机用 DuckDB 计算。页面打开、切换门店和导出均不请求模型。</p>'+
 '<button class="option" data-engine="local"><b>本地解析</b><small>适合示例问题、指定门店和日期、切换口径及周报编排。未匹配时请用“调整条件”。</small></button>'+
 '<button class="option" data-engine="model" '+(meta.configured?'':'disabled')+'><b>DeepSeek · deepseek-flash</b><small>'+(meta.configured?'概念、图例和常用数值查询由本机处理。复杂任务使用原生工具调用规划分析。每次发送问题最多调用一次，发送问题与所选条件，不发交易明细。请勿输入敏感信息。':'需先通过启动器配置本机密钥，再重新打开。')+'</small></button>'+
 '<p class="hint">问答文本与报告草稿只在本页会话中保留。</p>';
 $('options').showModal()
}
function topView(){
 const b=meta.books[sc.dataset],r=rs[0], prev=r?period(r.previous):'';
 $('range').innerHTML='<div class="row titleline"><div><h1>'+stepLabel[sc.view]+'</h1><p class="cap">'+period(sc,true)+(prev?'　对照 '+prev:'')+'　·　观察至 '+md(day(sc.cutoff,-1))+'</p></div><div class="scopeControls"><button class="chip" data-cmd="edit">'+icon('shop')+sc.stores.join(' / ')+'</button><select id="metric" aria-label="统计口径">'+Object.entries(names).map(([k,n])=>'<option value="'+k+'" '+(sc.metric===k?'selected':'')+'>'+n+'</option>').join('')+'</select></div></div>';
 $('metric').onchange=e=>{const metric=e.target.value;change({...sc,metric,view:sc.view==='bridge'?'compare':sc.view},'改看'+names[metric])};
 document.querySelectorAll('[data-tab]').forEach(b=>{b.classList.toggle('on',b.dataset.tab===(['trend','refunds'].includes(sc.view)?'compare':sc.view))});
 $('book').value=sc.dataset;
 document.querySelectorAll('.pnlTab').forEach(n=>n.hidden=sc.dataset!=='business');
 const pnl=['profit','scenario'].includes(sc.view);
 $('metric').hidden=pnl;
 if(pnl)$('metric').insertAdjacentHTML('afterend','<span class="pnlBasis">订单归属</span>');
}
function paint(){
 topView();quick();
 const area=$('content');
 if(!job||job.state!=='done'){
  const p=job?.state==='pending',f=job?.state==='failed';
  area.innerHTML='<div class="panel stopview"><span class="bigico">'+icon(p?'filter':f?'info':'pulse')+'</span><h2>'+(p?'确认范围后继续':f?'本次分析已停止':'正在本机核对账本')+'</h2><p>'+esc(rangeText(sc))+'</p><p class="hint">'+(p?'可以在这里改门店、日期或口径，也可以直接在助手中补充要求。':f?'没有使用其他范围的数据代替本次结果。':'已读取 '+(job?.partial.length||0)+' / '+sc.stores.length+' 家门店')+'</p><div class="actions">'+(p?'<button class="secondary" data-cmd="edit">调整条件</button><button class="primary" data-cmd="continue">继续分析</button>':f?'<button class="secondary" data-cmd="retry">重新分析</button>':'<button class="secondary" data-cmd="pause">暂停执行</button>')+'</div></div>';
  return;
 }
 if(sc.view==='profit'){area.innerHTML=Profit.panel(rs,sc);return}
 if(sc.view==='scenario'){
   const inp=job.trial||{};
   area.innerHTML=Profit.trial(rs,sc,inp,job.trialMessage);
   Profit.attach(rs,sc,inp,job.trialMessage,job.fromRent,job.explainTrial);
   job.explainTrial=false;
   return
 }
 if(sc.view==='report'){
  area.innerHTML='<div class="reportbar"><button class="secondary" data-act="reorder">'+(editFirst==='refunds'?'摘要放前面':'退款放前面')+'</button><button class="secondary" data-act="note">编辑待核事项</button><button class="secondary" data-act="adopt" '+(adopted?'disabled':'')+'>'+(adopted?'已采纳':'采纳这份报告')+'</button><button class="primary" data-act="export">'+icon('down')+'导出报告</button></div><article id="reportBody">'+reportParts(rs,sc,editFirst,note)+'</article><p class="hint">修改分析范围后会重新生成报告。导出包含当前范围的交易明细，请核对后再分享。</p>';
  return
 }
 if(sc.view==='bridge'){
  area.innerHTML='<p class="infoLine">'+icon('info')+'当期净收款按退款发生日扣款，订单净额按原订单支付日扣款。调整观察截止日可查看后续退款的影响。</p>'+bridge(rs,sc);
  return
 }
 const warnings=rs.filter(r=>!r.current.complete).map(r=>issueRows(r.current.gaps.map(g=>({...g,reason:r.store+' · '+g.reason})))).join('');
 let overview='<div class="visuals">'+lineChart(rs,sc)+barChart(rs,sc)+'</div>';
 if(sc.view==='refunds')area.innerHTML=bridge(rs,sc)+kpis(rs,sc)+drivers(rs,sc)+overview;
 else area.innerHTML=kpis(rs,sc)+warnings+overview+drivers(rs,sc);
}
function clearDraft(){draft=null;pendingTrial=null;document.querySelectorAll('.askOptions').forEach(n=>n.remove())}
function run(scope,opt={}){
 Profit.reset();resetFocus();
 const id=++revision;
 if(!opt.planned)requestTag++;$('send').innerHTML=icon('up');$('send').title='发送';
 requesting=false;
 sc={...scope,stores:[...scope.stores]};
 clearDraft();rs=[];adopted=false;
 if(opt.eraseNote)note='';
 if(sc.view==='refunds') editFirst='refunds';
 const p=job={id,partial:[],state:'running',initial:!!opt.initial,reply:opt.reply||'',cache:0,trial:opt.trial,trialMessage:opt.trialMessage,fromRent:opt.fromRent,explainTrial:sc.view==='scenario'};
 paint();
 execute(p);
}
async function execute(p){
 if(p!==job||p.busy||p.state!=='running')return;
 p.busy=true;
 try{
  for(const store of sc.stores){
   if(p!==job||p.state!=='running')return;
   if(p.partial.some(r=>r.store===store))continue;
   const resp=await post('/api/step',{store,scope:sc});
   if(p!==job)return;
   p.partial.push(resp.result);
   if(resp.cached)p.cache++;
   if(p.state!=='running')return;
  }
  if(p!==job||p.state!=='running')return;
  await new Promise(resolve=>requestAnimationFrame(()=>resolve()));
  if(p!==job||p.state!=='running')return;
  rs=p.partial;
  const blocked=rs.some(r=>!r.current.complete||(sc.dataset==='business'&&['profit','scenario','report'].includes(sc.view)&&!r.profit?.current?.complete)||(['bridge','refunds'].includes(sc.view)&&r.basis.difference_cents==null));
  p.blocked=blocked;
  let text=['bridge','refunds'].includes(sc.view)?rs.map(r=>bridgeText(r)).join('\n'):fact(rs,sc);
  if(sc.view==='profit'||p.reply.startsWith('profit:')&&sc.view==='report')text=Profit.answer(rs,sc,p.reply);
  else if(sc.view==='scenario')text=blocked?Profit.answer(rs,sc):'';
  else if(p.reply)text=RetailAnswer.lookup(p.reply,sc,rs);
  else if(sc.view==='refunds'&&sc.metric!=='paid')text=RetailAnswer.lookup('refund',sc,rs)+'\n'+text;
  else if(sc.view==='trend')text=RetailAnswer.trend(sc,rs);
  else if(sc.view==='report')text='已生成 '+sc.stores.join('、')+' 的分析报告。'+text;
  p.state='done';
  if(p.reply&&!p.reply.startsWith('profit:'))MetricFocus.remember('',p.reply,sc,rs);
  focusHint();
  paint();
  if(text)say(text,'assistant','<small class="trace">'+(p.initial?'合成账本':p.reply?'本机账本 · 无模型调用':'已核对 '+rs.length+' 家门店'+(p.cache?' · 复用 '+p.cache+' 份结果':''))+'</small>');
 }catch(e){
  if(p!==job)return;p.state='failed';rs=[];paint();say('本次未完成。'+e.message,'problem')
 }finally{p.busy=false}
}
function change(scope,label){
 const diff=sc.stores.join()!=scope.stores.join()||['metric','start','end','cutoff'].some(k=>sc[k]!==scope[k]);
 if(label)say(label,'user');
 if(diff&&note){note='';toast('范围已变，旧报告备注没有沿用')}
 run(scope);
}
function halt(){
 requestTag++;requesting=false;clearDraft();if(job?.state!=='done'){job={...job,partial:[],state:'failed',busy:false};rs=[]}
 paint();say('已停止，旧请求返回后不会覆盖当前结果。')
}
function commands(cmd){
 if(cmd==='continue'&&job.state==='pending'&&!requesting&&!draft){job.state='running';paint();execute(job)}
 if(cmd==='pause'&&job.state==='running'){job.state='pending';paint()}
 if(cmd==='retry')run(sc)
 if(cmd==='edit')edit();
 if(cmd==='stop')halt();
}
function busySend(on){
 requesting=on;$('send').innerHTML=icon(on?'close':'up');$('send').title=on?'撤回本次规划':'发送';
}
function focusHint(){
 const mf=MetricFocus.describe();const label=PageHelp.describe(sc,rs)||mf;
 $('focusHint').hidden=!label;
 $('focusHint').innerHTML=label?'<span>'+esc(label)+'</span><button data-ask="'+(mf?'这个数字升高或降低代表什么？':label.includes('退款')?'为什么扣这笔退款？':'这个点是多少？')+'">问这项</button><button aria-label="清除选中" data-blur="1">'+icon('close')+'</button>':'';
}
function resetFocus(){
 MetricFocus.reset();PageHelp.reset();focusHint();
 document.querySelectorAll('.point.selected').forEach(n=>n.classList.remove('selected'));
}
function answerHere(text,label='本地解释'){
 say(text,'assistant','<small class="trace">'+esc(label)+' · 无模型调用</small>');
 // If a question interrupted a clarification, keep its choices next to the input.
 const pending=document.querySelector('.askOptions');
 if(draft&&pending){
   $('log').lastElementChild.appendChild(pending);
   $('log').scrollTop=$('log').scrollHeight;
 }
}
function usable(scope,rows){
 return rows.length===scope.stores.length&&scope.stores.every(store=>rows.some(row=>row.store===store&&row.metric===scope.metric&&row.current.start===scope.start&&row.current.end_exclusive===scope.end&&row.current.cutoff_exclusive===scope.cutoff));
}
function pickDay(point){
 if(!point||job?.state!=='done'||!rs.length)return;
 resetFocus();
 PageHelp.selectDay(point.dataset.at);point.classList.add('selected');
 focusHint();
 $('message').focus({preventScroll:true});
}
function offlineRetry(text,message){
 say(message,'problem');
 const retry=document.createElement('button');
 retry.textContent='用本地解析再试一次';retry.className='retryLocal';
 retry.onclick=()=>{if(!requesting){retry.remove();ask(text,true)}};
 $('log').lastElementChild.appendChild(retry);
 $('log').scrollTop=$('log').scrollHeight;
}
async function ask(text,localOnce=false){
 if(!text.trim()||requesting)return;
 if(['继续','继续执行','继续分析'].includes(text)&&job?.state==='pending'){commands('continue');return}
 if(['取消','取消分析','停止','停止执行'].includes(text)){halt();return}
 if(['暂停','暂停执行'].includes(text)&&job?.state==='running'){commands('pause');return}
 if(/\bsk-[\w-]{10,}|github_pat_|ghp_[\w]{12,}|bearer\s+\S{10,}|[a-z]:[\\/]users[\\/]/i.test(text)){toast('请勿输入密钥或私人信息');return}
 document.querySelectorAll('.retryLocal').forEach(n=>n.remove());
 say(text,'user');$('message').value='';
 const help=PageHelp.answer(text,sc,rs);
 if(help){MetricFocus.reset();focusHint();answerHere(help,'图表与明细');return}
 const follow=MetricFocus.answer(text,sc,rs);
 if(follow){
   PageHelp.reset();document.querySelectorAll('.point.selected').forEach(el=>el.classList.remove('selected'));
   focusHint();answerHere(follow,'指标解读');return
 }
 const mf=MetricFocus.current();
 let command=text;
 if(mf&&sc.dataset==='business'&&['ticket','orders'].includes(mf.metric)&&/[0-9]\s*[%％]/.test(text)&&!/客单|单量|订单|门店|第.家|房租|成本|人工|利润|租金|工资|实付|退款|净额|收款|[sS]\d/.test(text)){
   command=(mf.store||'')+(mf.metric==='ticket'?'客单价':'订单量')+text.replace(/这个数字|这个指标|这个值|它/g,'');
 }
 const chosenStore=text.replace(/\s+/g,'').match(/^(?:就|选|只看|看)?(?:[Ss]0?([1-5])|第([一二三四五])家(?:店|门店)?)(?:的|吧)?[？?。]*$/);
 if(pendingTrial&&chosenStore){
    const store='S0'+(chosenStore[1]||('一二三四五'.indexOf(chosenStore[2])+1));
    if(!draft.stores.includes(store)){say('请从 '+draft.stores.join('、')+' 中选一家。');return}
    const chosen={...draft,stores:[store],view:'scenario'},options=pendingTrial;
    if(sc.stores.join()!==store)note='';
    run(chosen,{reply:'profit:scenario',trial:options.scenario,fromRent:options.from_rent_yuan,trialMessage:options.scenario?.staff_yuan==null&&Object.keys(options.scenario||{}).length===0?'请输入每月新增人工再核对保本额。':''});return
 }
 const from=draft||sc;
 const nonce=++requestTag;
 const useRemote=useModel&&!localOnce;
 busySend(true);
 try{
   const d=await post('/api/plan',{message:command,scope:from,use_model:useRemote});
   if(nonce!==requestTag)return;
   busySend(false);
   if(d.status==='explain'){
     let scope=sc,rows=rs;
     if(d.reply.startsWith('earnings')&&(!usable(d.scope,rs)||d.scope.dataset!==sc.dataset)){
       if(!draft&&job?.state==='done'){
         busySend(true);
         scope=d.scope;
         rows=await Promise.all(scope.stores.map(async store=>(await post('/api/step',{store,scope})).result));
         if(nonce!==requestTag)return;
         busySend(false);
       }else{rows=[]}
     }
     resetFocus();MetricFocus.remember(text,d.reply,sc,rs);focusHint();
     answerHere(RetailAnswer.explain(d,scope,rows));
     return;
   }
   if(d.status==='error'||d.status==='unsupported'){
     if(d.status==='error'&&d.engine==='deepseek')offlineRetry(text,d.message);
     else say(d.message,'problem');
     return;
   }
   if(job?.state==='running'){job.state='pending';paint()}
   clearDraft();
   if(d.status==='clarify'){
     draft=d.scope;
     if(d.reply==='profit:scenario'&&d.scenario&&d.message.includes('哪家店'))pendingTrial=d;
     const picks=pendingTrial?d.scope.stores.map(s=>'<button data-ask="'+s+'">'+s+'</button>').join(''):/退款按|实际发生日|退款归属|原支付/.test(d.message)?Object.entries(names).map(([k,val])=>'<button data-basis="'+k+'">'+val+'</button>').join(''):'<button data-cmd="edit">补充条件</button>';
     say(d.message+(job?.state==='done'?' 条件确认前，仍展示上一份结果。':''),'assistant','<div class="askOptions">'+picks+'</div>');return
   }
   const changed=['start','end','cutoff','metric'].some(k=>sc[k]!==d.scope[k])||sc.stores.join()!==d.scope.stores.join();
   if(d.reply&&!d.reply.startsWith('profit:')&&!['profit','scenario'].includes(sc.view)&&!changed&&job?.state==='done'&&usable(d.scope,rs)){
     resetFocus();MetricFocus.remember(text,d.reply,sc,rs);focusHint();
     const a=RetailAnswer.lookup(d.reply,d.scope,rs);
     answerHere(a,'当前账本');
     return
   }
   if(d.note!=null)note=d.note;
   else if(changed&&note){note='';toast('范围已变，旧报告备注没有沿用')}
   if(d.report_first)editFirst=d.report_first;
   if(sc.view==='report'&&d.scope.view==='refunds'&&d.report_first==='refunds')d.scope.view='report';
   const engine=d.usage?.calls?'DeepSeek · '+(d.usage.tokens==null?'用量未知':cn(d.usage.tokens)+' tokens'):'本地解析';
   if(!d.reply)say(d.message,'system','<small class="trace">'+esc(engine)+'</small>');
   run(d.scope,{planned:true,reply:d.reply,trial:d.scenario,fromRent:d.from_rent_yuan,trialMessage:d.reply==='profit:scenario'&&d.message&& !d.message.startsWith('按原订单')?d.message:''});
 }catch(err){if(nonce!==requestTag)return;busySend(false);say('未能完成这次请求。'+err.message,'problem')}
}
function edit(reset=false){
 const s=reset?initial(sc.dataset):draft||sc,b=meta.books[s.dataset];
 $('storeOptions').innerHTML=b.stores.map(k=>'<label class="check"><input type="checkbox" value="'+k+'" '+(s.stores.includes(k)?'checked':'')+'>'+k+'</label>').join('');
 for(let [id,val] of [['first',s.start],['last',day(s.end,-1)],['asof',day(s.cutoff,-1)]]){
   $(id).min=b.first;$(id).max=day(b.cutoff,-1);$(id).value=val
 }
 $('calHelp').textContent='示例中的上周为 '+period(b,true)+'。账本覆盖 '+b.first+' 至 '+day(b.cutoff,-1)+'。对照期自动取前一段等长时间，观察截止日同步平移。';
 const isProfit=['profit','scenario'].includes(s.view);
 $('calcOptions').previousElementSibling.textContent=isProfit?'经营结余口径':'统计口径';
 $('calcOptions').innerHTML=isProfit?'<p class="hint">按本期订单计算，扣除截至观察日的对应退款和净成本，再减期间费用。调整范围后试算参数重置。</p>':Object.entries(names).map(([k,n])=>'<label class="calc"><input type="radio" value="'+k+'" name="m" '+(k===s.metric?'checked':'')+'><span><b>'+n+'</b><small>'+defs[k]+'</small></span></label>').join('');
 $('formError').textContent='';
 if(!$('filters').open)$('filters').showModal();
}
function actions(action,store,ref){
 if(job?.state!=='done')return;
 if((draft||requesting)&&['export','adopt','reorder','note'].includes(action)){toast('请先完成当前问题或调整条件。');return}
 if(action==='why'){showDrawer('计算方式','<h4>'+names[sc.metric]+'</h4><p>'+defs[sc.metric]+'。</p><h4>变动拆解</h4><p>'+esc(rs[0].effect_method)+'</p><h4>本期与上期</h4><p>'+period(sc,true)+' 对比 '+period(rs[0].previous,true)+'。退款观察截止日同步平移。上期金额为零或负数时只显示差额。</p>');return}
 if(action==='original'){
   const l=rs.find(x=>x.store===store)?.basis.lines.find(x=>x.event_id===ref);
   if(!l)return;
   resetFocus();PageHelp.select(store,ref);focusHint();
   showDrawer('退款 '+ref+' · 原订单 '+l.order_id,
    '<h4>'+store+'　'+esc(l.label)+'</h4><p class="sub">'+(l.payment_day?l.payment_day+'　原订单实付 '+money(l.payment_cents):'原订单支付记录暂不可核')+'</p><p class="sub">'+l.event_day+'　实际退款 '+money(l.refund_cents??Math.abs(l.cents))+'</p><p class="sub">归属日期　'+l.bucket+'</p><p class="infoLine">对“当期净收款 − 订单净额”的影响为 '+signed(l.cents)+'。'+(l.cents<0?'这笔退款发生在本期，但原订单在本期之前支付。':'原订单在本期支付，退款发生在本期之后、观察截止日以内。')+'</p>');
   return
 }
 if(action==='ledger'){focusStore=store||'';drawerPrev=false;ledger();return}
 if(action==='prior'){drawerPrev=!drawerPrev;ledger();return}
 if(action==='reorder'){editFirst=editFirst==='refunds'?'summary':'refunds';adopted=false;paint();return}
 if(action==='note'){
   showDrawer('编辑待核事项','<p class="hint">只保留在本页和本次导出文件中。改变门店或期间时清空。</p><textarea id="reportNote" maxlength="500" rows="5" placeholder="例如，核对本周少单是否和营业天数有关。">'+esc(note)+'</textarea><button class="primary" data-act="saveNote">保存待核事项</button>');return
 }
 if(action==='saveNote'){note=$('reportNote').value.trim();adopted=false;$('drawer').close();paint();return}
 if(action==='adopt'){if(job.blocked){toast('账本有缺口，请先补齐数据');return}adopted=true;paint();toast('已采纳当前报告');return}
 if(action==='export')exportReport()
}
function showDrawer(title,html){
 $('drawerTitle').textContent=title;$('drawerBody').innerHTML=html;
 if(!$('drawer').open)$('drawer').showModal()
}
function ledger(){
 const list=focusStore?rs.filter(r=>r.store===focusStore):rs;
 showDrawer('交易流水 · '+names[sc.metric],'<div class="row"><span>'+ (drawerPrev?'上期':'本期') +' · '+esc(defs[sc.metric])+'</span><button class="secondary" data-act="prior">查看'+(drawerPrev?'本期':'上期')+'</button></div>'+receipts(list,drawerPrev))
}
function exportReport(){
 const title=period(sc,true)+' · '+sc.stores.join('、')+' 经营分析报告';
 const styles=`
  *{box-sizing:border-box}
  body{background:#fff;color:#191b20;font:14px/1.8 "Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;max-width:1020px;margin:40px auto;padding:0 5%;font-variant-numeric:tabular-nums}
  h1{font-size:28px;letter-spacing:-.03em;line-height:1.4;margin:10px 0 18px}
  h3{font-size:19px;margin:38px 0 10px}
  h4{font-size:15px;margin:22px 0 7px}
  p{margin:6px 0;color:#41464e}
  small,.hint{color:#666c76;font-size:12px}
  .note{white-space:pre-wrap;overflow-wrap:anywhere}
  table{border-collapse:collapse;width:100%;white-space:nowrap;font-size:13px}
  th,td{padding:9px 10px;text-align:right;border-bottom:1px solid #e6e8ec}
  th:first-child,td:first-child{text-align:left;padding-left:0}
  th:last-child,td:last-child{padding-right:0}
  th{color:#666c76;font-weight:500}
  .pnlReport table:first-of-type td:nth-child(6){font-weight:650}
  .equation{display:flex;gap:16px;align-items:center;flex-wrap:wrap}
  .equation strong{display:block;font-size:21px}
  .neg,.warn{color:#b04531}
  .ico{display:none}
  .scrolltable{overflow:auto;margin:10px 0}
  tr{break-inside:avoid}
  h3,h4{break-after:avoid}
  @media print{body{font-size:11px;padding:0;margin:0}table{font-size:10px}th,td{padding:6px 4px}.scrolltable{overflow:visible}}
 `;
 const html='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+esc(title)+'</title><style>'+styles+'</style><body><small>零售经营分析　/　合成账本 · '+esc(meta.books[sc.dataset].title)+'</small><h1>'+esc(title)+'</h1><p>'+esc(rangeText(sc))+'</p><p>统计口径为'+esc(defs[sc.metric])+'。对照期间 '+period(rs[0].previous,true)+'，观察至 '+day(rs[0].previous.cutoff_exclusive,-1)+'。金额为人民币元。</p>'+reportParts(rs,sc,editFirst,note)+'<h3>本期流水 · '+names[sc.metric]+'</h3>'+receipts(rs)+'<h3>上期流水 · '+names[sc.metric]+'</h3>'+receipts(rs,true)+'<p class="hint">本文件为本地快照。仅解释账面金额变化，不能推断其经营原因。</p></body></html>';
 const a=document.createElement('a');const u=URL.createObjectURL(new Blob([html],{type:'text/html;charset=utf-8'}));a.href=u;a.download='经营分析-'+sc.stores.join('-')+'-'+sc.start+'.html';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(u),15000);toast('已生成可独立打开的 HTML 报告，可打印为 PDF')
}
function tab(view){
 if(draft){toast('请先明确统计条件，或选择新建分析');return}
 if(sc.view!==view){Profit.reset();resetFocus();if(job){job.trial=null;job.trialMessage='';job.fromRent=null}}
 if(job?.state!=='done'||requesting){change({...sc,view},'改为'+stepLabel[view]);return}
 sc={...sc,view};if(view==='report'&&sc.dataset==='business'&&!Profit.valid(rs))job.blocked=true;paint();
 if(innerWidth<820)document.querySelector('.desk').scrollIntoView({block:'start'})
}
function loadBook(dataset){
 Profit.reset();resetFocus();
 requestTag++;requesting=false;editFirst='summary';note='';
 $('log').replaceChildren();$('message').value='';$('send').innerHTML=icon('up');
 run(initial(dataset),{initial:true});
}
function bind(){
 document.querySelectorAll('i[data-icon]').forEach(e=>e.outerHTML=icon(e.dataset.icon));
 $('content').addEventListener('keydown',e=>{if(['Enter',' '].includes(e.key)&&e.target.matches('.point[data-at]')){e.preventDefault();pickDay(e.target)}});
 $('book').onchange=e=>loadBook(e.target.value);
 $('edit').onclick=()=>edit();
 $('clear').onclick=()=>loadBook(sc.dataset);$('mode').onclick=showOptions;
 $('default').onclick=()=>edit(true);$('openReport').onclick=()=>tab('report');
 $('filterForm').onsubmit=e=>{
  e.preventDefault();
  const stores=[...$('storeOptions').querySelectorAll('input:checked')].map(x=>x.value);
  if(!stores.length||$('first').value>$('last').value||$('asof').value<$('last').value){$('formError').textContent='请至少选择一家店，确保开始日 ≤ 结束日 ≤ 观察截止日。';return}
  const scope={...(draft||sc),stores,start:$('first').value,end:day($('last').value,1),cutoff:day($('asof').value,1),metric:new FormData(e.target).get('m')||(draft||sc).metric};
  $('filters').close();change(scope,'调整条件 · '+rangeText(scope))
 };
 $('ask').onsubmit=e=>{e.preventDefault();if(requesting){requestTag++;busySend(false);say('已忽略本次规划。已发出的模型请求仍可能计费。');return}ask($('message').value.trim())};
 $('message').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing&&!e.shiftKey){e.preventDefault();if(!requesting)$('ask').requestSubmit()}};
 document.addEventListener('click',e=>{
  const point=e.target.closest('.point[data-at]');if(point){pickDay(point);return}
  const b=e.target.closest('button');if(!b)return;const d=b.dataset;
  if(d.blur)resetFocus();
  if(d.effect&&job?.state==='done'){
    resetFocus();const reply=MetricFocus.select(d.store,d.effect,sc,rs);
    if(reply){focusHint();answerHere(reply,'变动拆解')}
    if(innerWidth<=810)$('log').scrollIntoView({block:'center'})
  }
  if(d.proof&&sc.dataset==='business'&&job?.state==='done'){
    Profit.evidence(rs,d.proof)
  }
  if(d.calc==='all'&&sc.dataset==='business')change({...sc,stores:meta.books.business.stores.slice()},'比较全部五家店的经营结余');
  if(d.tab&&d.tab!==sc.view)tab(d.tab);
  if(d.cmd)commands(d.cmd);
  if(d.ask&&!requesting){ask(d.ask);if(innerWidth<=810)document.querySelector('.convo').scrollIntoView({block:'center'})}
  if(d.act)actions(d.act,d.store,d.ref);
  if(d.close!==undefined)b.closest('dialog').close();
  if(d.basis&&draft){if(note&&(sc.stores.join()!=draft.stores.join()||sc.metric!==d.basis||sc.cutoff!==draft.cutoff||sc.start!==draft.start||sc.end!==draft.end)){note='';toast('条件有变，旧备注未沿用')}const scope={...draft,metric:d.basis,view:draft.view==='bridge'?'compare':draft.view};say(names[d.basis],'user');run(scope)}
  if(d.engine){useModel=d.engine==='model';showEngine();$('options').close()}
 })
}
(async()=>{
 try{
  meta=await fetch('/api/meta').then(r=>r.json());useModel=meta.configured;
  bind();showEngine();loadBook('business')
 }catch(err){$('content').innerHTML='<div class="warn">暂时无法连接本地工作台，请运行启动脚本并刷新。</div>';console.error(err)}
})();
