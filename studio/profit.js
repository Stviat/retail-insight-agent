/* Profit is a separate, order-cohort ledger. Never substitute cash receipts. */
(() => {
  'use strict';
  const FEES=[['rent','房租'],['labor','人工'],['utilities','水电'],['marketing','营销'],['platform','平台费'],['delivery','包装配送']];
  const labels={gross:'商品毛利',rent:'分摊房租',labor:'人工',utilities:'水电',marketing:'营销',platform:'平台费',delivery:'包装配送',cogs:'商品销售成本',expenses:'期间费用',cost:'总成本',net:'订单净额',balance:'经营结余'};
  const sheet=r=>r.profit?.current;
  const valid=rows=>rows.length>0&&rows.every(r=>sheet(r)?.complete);
  const label=(k)=>labels[k]||'经营结余';
  const val=(s,k)=>k==='cost'?s.cogs_cents+s.expenses_cents:s[k+'_cents'];
  const total=(rows,k)=>sum(rows,r=>val(sheet(r),k));
  const percent=(a,b)=>a==null||b==null||b<=0?'—':(100*a/b).toFixed(2)+'%';
  const margin=s=>percent(s.gross_cents,s.net_cents);
  const round=x=>Math.sign(x)*Math.round(Math.abs(x));
  const baseline='按原订单归属退款，扣除已售商品成本与六项费用。未计税费、折旧等。';
  const subhead=rs=>rs.length===1?rs[0].store:rs.length+' 店合计';
  const breakdown=rows=> '订单净额 '+money(total(rows,'net'))+' − 销售成本 '+money(total(rows,'cogs'))+' − 期间费用 '+money(total(rows,'expenses'))+'。';
  function problems(rows){
    return rows.filter(r=>!sheet(r)?.complete).map(r=>r.store+' '+(sheet(r)?.gaps?.[0]||'该账本没有成本数据。')).join('\n')+'\n缺数时不汇总经营结余，未把缺口按零计算。'
  }
  const table=(head,body)=>'<div class="scrolltable"><table><thead><tr>'+head.map(t=>'<th>'+t+'</th>').join('')+'</tr></thead><tbody>'+body.map(cols=>'<tr>'+cols.map(x=>'<td>'+esc(x)+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
  function diagnosis(r){
    const s=sheet(r),prior=r.profit.previous;
    if(!s?.complete)return problems([r]);
    const [[k,title]]=FEES.slice().sort(([a],[b])=>val(s,b)-val(s,a));
    let text=r.store+' 订单净额 '+money(s.net_cents)+'，毛利率 '+margin(s)+'，毛利 '+money(s.gross_cents)+(s.balance_cents<0?' 不足以覆盖':'，扣除')+'期间费用 '+money(s.expenses_cents)+'，'+(s.balance_cents<0?'亏损 ':'结余 ')+money(Math.abs(s.balance_cents))+'。';
    if(prior?.complete){
      const parts=[['订单净额',s.net_cents-prior.net_cents],['销售成本',prior.cogs_cents-s.cogs_cents],...FEES.map(([key,n])=>[n,val(prior,key)-val(s,key)])];
      const largest=parts.filter(x=>Math.sign(x[1])===Math.sign(r.profit.delta_cents)).sort((x,y)=>Math.abs(y[1])-Math.abs(x[1]))[0];
      if(largest&&largest[1]!==0)text+='较上期变化 '+signed(r.profit.delta_cents)+'，其中'+largest[0]+'变化影响 '+signed(largest[1])+'。';
    }
    return text+'最大费用是'+title+'（'+money(val(s,k))+'）。';
  }
  function next(r){
    const s=sheet(r);
    if(!s?.complete)return '请先补齐成本和费用记录。';
    if(!s.orders)return '本期没有支付订单，先核实门店是否营业以及支付数据是否完整。';
    if(s.balance_cents<0)return '先核对低毛利商品的折扣、进价和销量占比，再用试算比较租金或订单量变化。营业额高也可能没有结余。';
    if(s.refund_cents>s.paid_cents*.08)return '先区分退回入库与仅退款，抽查未冲回成本的交易。没有退货原因记录，不能推断商品质量。';
    if(s.rent_cents>s.labor_cents)return '先比较租金占订单净额的比例，结合真实租约判断可谈空间。';
    return '结合排班与逐日订单量检查人工配置。需要新增人手时，可试算每天需要多收多少钱。';
  }
  function answer(rows,scope,reply=''){
    if(!valid(rows))return problems(rows);
    const mode=reply.replace(/^profit:/,''),s=sheet(rows[0]);
    const value=total(rows,'balance'), header=subhead(rows)+' · '+period(scope,true);
    const desc=header+'\n估算经营结余 '+money(value)+'。\n'+breakdown(rows)+'\n未计税费、折旧等。';
    if(mode==='outline')return header+'\n毛利润 '+money(total(rows,'gross'))+'，扣除期间费用 '+money(total(rows,'expenses'))+' 后，经营结余 '+money(value)+'。未计税费、折旧等。';
    if(mode==='average')return header+'\n平均每家店的经营结余为 '+money(round(value/rows.length))+'，合计 '+money(value)+'。已扣商品成本和期间费用，未计税费、折旧等。';
    if(mode==='daily')return header+'\n按所选 '+s.days+' 个日历日折算，平均每天的经营结余为 '+money(round(value/s.days))+'。含休息日发生的固定支出。';
    if(mode==='weekly_store')return header+'\n按 '+s.days+' 天和 '+rows.length+' 家门店折算，店均每周经营结余 '+money(round(value*7/s.days/rows.length))+'。仅反映合成样例期。';
    if(mode==='weekly')return header+'\n按所选 '+s.days+' 天折算，平均每周经营结余 '+money(round(value*7/s.days))+'。合计 '+money(value)+'，按日均乘 7，不是未来预测。';
    if(mode==='products')return header+'\n'+rows.map(r=>{const t=sheet(r),a=t.products[0];return r.store+'　'+(a?'实付最高的商品为'+a.name+'，售出 '+a.qty+' 件，商品实付 '+money(a.paid_cents)+'，售出成本 '+money(a.cost_cents)+'。':'本期没有销售明细。')}).join('\n')+'\n商品实付尚未扣订单退款，可展开明细查看。';
    if(mode==='opening')return header+'\n选址前先对照现有门店的毛利、租金、人工和按单费用。'+rows.map(r=>r.store+' 毛利率 '+margin(sheet(r))+'，租金占订单净额 '+percent(sheet(r).rent_cents,sheet(r).net_cents)+'，人工占 '+percent(sheet(r).labor_cents,sheet(r).net_cents)+'。').join('\n')+'\n新店还要另估装修、设备、押金和开业备货。样例没有这些现金需求，也不能推算新店客流。';
    if(mode==='why'||mode==='advice')return header+'\n'+rows.map(r=>diagnosis(r)+'\n'+next(r)).join('\n');
    if(mode==='margin'||mode==='gross')return header+'\n商品毛利 '+money(total(rows,'gross'))+'，毛利率 '+percent(total(rows,'gross'),total(rows,'net'))+'。\n订单净额减去商品销售成本，尚未扣房租等费用。';
    if(labels[mode]&&mode!=='balance'){
      let base=header+'\n'+label(mode)+' '+money(total(rows,mode))+'。'+(total(rows,'net')>0?'占订单净额 '+percent(total(rows,mode),total(rows,'net'))+'。':'');
      if(mode==='rent')base+='\n'+rows.map(r=>r.store+' 月租 '+money(sheet(r).monthly_rent_cents)+'，本期分摊 '+money(sheet(r).rent_cents)+'。').join('\n');
      else if(mode==='cogs')base+='\n售出成本 '+money(sum(rows,r=>sheet(r).cost_before_cents))+' − 入库冲回 '+money(sum(rows,r=>sheet(r).reversal_cents))+'。';
      else if(mode==='cost')base+='\n商品销售成本 '+money(total(rows,'cogs'))+'，期间费用 '+money(total(rows,'expenses'))+'。';
      else if(mode==='expenses')base+='\n'+FEES.map(([k,n])=>n+' '+money(total(rows,k))).join('，')+'。';
      else if(rows.length>1)base+='\n'+rows.map(r=>r.store+'　'+money(val(sheet(r),mode))).join('\n');
      return base;
    }
    const sorted=[...rows].sort((a,b)=>sheet(b).balance_cents-sheet(a).balance_cents);
    const ranked=sorted.map(r=>r.store+'　'+money(sheet(r).balance_cents)).join('\n');
    if(mode==='rank')return header+'\n经营结余从高到低\n'+ranked+'\n仅比较已选门店，未计税费和折旧。';
    if(rows.length===1)return desc+'\n'+(s.balance_cents<0?'本期费用超出毛利。':'')+'退款观察至 '+day(scope.cutoff,-1)+'。';
    return header+'\n估算经营结余 '+money(value)+'，已扣成本和费用。\n'+ranked+'\n未计税费、折旧等。'
  }
  function rollup(rows,scope,print=false){
    if(scope.dataset!=='business')return '';
    if(!valid(rows))return '<section class="panel wide"><h3>经营结余暂不可报</h3><p class="warn">'+esc(problems(rows))+'</p></section>';
    const list=[...rows].sort((a,b)=>sheet(b).balance_cents-sheet(a).balance_cents);
    let html='<section class="panel wide pnlReport"><h3>门店盈利对比</h3><p class="hint">合成账本 · '+baseline+'</p>';
    html+=table(['门店','订单净额','商品销售成本','毛利','期间费用','经营结余','较上期'],list.map(r=>{
      const s=sheet(r);return [r.store,money(s.net_cents),money(s.cogs_cents),money(s.gross_cents),money(s.expenses_cents),money(s.balance_cents),signed(r.profit.delta_cents)]
    }));
    if(print){
      html+='<h4>商品成本核对</h4>'+table(['门店','售出成本','退货入库冲回','商品销售成本'],list.map(r=>{
        const s=sheet(r);return [r.store,money(s.cost_before_cents),money(s.reversal_cents),money(s.cogs_cents)];
      }));
      html+='<p class="hint">样例中全额退款按退货入库处理，仅补偿差价时保留商品成本。</p><h4>期间费用明细</h4>'+
        table(['门店',...FEES.map(([,n])=>n),'合计'],list.map(r=>[r.store,...FEES.map(([k])=>money(val(sheet(r),k))),money(sheet(r).expenses_cents)]))+
        '<p class="hint">房租按自然日分摊。周报采用原账本，不含假设试算。</p>';
    }
    const low=list.at(-1);
    return html+'<p class="sub">'+esc(diagnosis(low))+'</p><p class="hint">'+esc(next(low))+'</p></section>';
  }
  function evidence(rows,type){
    const titles={products:'已售商品与折扣',costs:'每日费用明细',returns:'退货与成本冲回'};
    const html=rows.map(r=>{
      const s=sheet(r);
      if(!s?.complete)return '<div class="warn">'+esc(problems([r]))+'</div>';
      let body='<h4>'+r.store+' · '+period(s,true)+'</h4>';
      if(type==='products'){
        body+='<p class="hint">实付为标价乘数量再扣行优惠，表内成本为售出时金额。入库冲回在退货明细单列。</p>';
        body+=s.products.length?table(['品名 / 分类','标价','进价','件数','成交均价','折扣合计','实付','售出成本'],s.products.map(p=>[p.name+' / '+p.category,money(p.list_cents),money(p.unit_cost_cents),p.qty,money(round(p.paid_cents/p.qty)),money(p.discount_cents),money(p.paid_cents),money(p.cost_cents)])):'本期未售出商品。';
        if(s.lines?.length){
          body+='<details class="lineProof"><summary>按订单看商品明细 · '+s.lines.length+' 行</summary>'+
            table(['订单号','商品','数量','标价','折扣','实付','进货成本'],s.lines.map(x=>[x.order_id,x.name,x.qty,money(x.list_cents),money(x.discount_cents),money(x.paid_cents),money(x.cost_cents)]))+'</details>';
        }else if(s.days>31)body+='<p class="hint">选择 31 天以内的期间，可继续展开每笔订单的商品明细。</p>';
      }else if(type==='costs'){
        body+='<p class="hint">月租按自然日分摊，累计取整到分再相减。人工包含基础工资与排班支出。</p>';
        body+=table(['日期','月租',...FEES.map(([,n])=>n)],s.daily.map(d=>[d.day,money(d.monthly_rent_cents),...FEES.map(([k])=>money(val(d,k)))]));
      }else{
        body+='<p class="hint">本样例全额退货视为完好入库，冲回该订单的销售成本。部分退款视为补偿，商品未退回。</p>';
        body+=s.returns.length?table(['退款 / 订单','退款日','金额','处理','冲回成本'],s.returns.map(x=>[x.event_id+' / '+x.order_id,x.day,money(x.cents),x.restocked?'退货入库':'仅退款',money(x.reversal_cents)])):'本期订单暂无退款。';
      }
      return body;
    }).join('');
    showDrawer(titles[type],html);
  }
  function panel(rows,scope){
    if(!valid(rows))return '<div class="warn">'+esc(problems(rows))+'</div>';
    const delta=sum(rows,r=>r.profit.delta_cents);
    const cards=[['经营结余',total(rows,'balance'),delta==null?'上期不可比':'较上期 '+signed(delta)],['订单净额',total(rows,'net'),'退款归回原单'],['商品毛利',total(rows,'gross'),'毛利率 '+percent(total(rows,'gross'),total(rows,'net'))],['期间费用',total(rows,'expenses'),'房租、人工等 6 项']];
    const top='<div class="kpis">'+cards.map(([n,x,m],i)=>'<div class="kpi '+(i?'':'mainK')+'"><p><button class="explainKpi" data-ask="'+n+'是什么意思？">'+n+icon('info')+'</button></p><strong>'+money(x)+'</strong><div>'+m+'</div></div>').join('')+'</div>';
    const ratio=(v)=>Math.abs(v)*100/Math.max(1,...FEES.map(([k])=>total(rows,k)));
    const costs=FEES.map(([k,n])=>[n,total(rows,k)]).sort((a,b)=>b[1]-a[1]);
    const expense='<section class="panel"><div class="row"><h3>费用构成</h3><button class="link" data-proof="costs">按天核对 '+icon('next')+'</button></div><p class="cap">'+subhead(rows)+' · '+sheet(rows[0]).days+' 天</p><div class="expenseBars">'+costs.map(([n,c])=>'<div><span>'+n+'</span><div class="barhold"><i class="now" style="width:'+ratio(c)+'%"></i></div><b>'+money(c)+'</b></div>').join('')+'</div></section>';
    const line=(n,amt,css='')=>'<div class="moneyline '+css+'"><span>'+n+'</span><b>'+money(amt)+'</b></div>';
    const pnl='<section class="panel"><div class="row"><h3>从实付到结余</h3><button class="link" data-proof="products">商品明细 '+icon('next')+'</button></div><p class="cap">截至 '+day(scope.cutoff,-1)+' 已知的退单</p><div class="formulaList">'+
        line('顾客实付',total(rows,'paid'))+line('订单退款',-total(rows,'refund'))+
        line('订单净额',total(rows,'net'),'rule')+
        line('售出商品成本',-sum(rows,r=>sheet(r).cost_before_cents))+
        line('<button class="link" data-proof="returns">退货入库冲回 '+icon('next')+'</button>',sum(rows,r=>sheet(r).reversal_cents))+
        line('商品毛利',total(rows,'gross'),'rule')+line('期间费用',-total(rows,'expenses'))+
        line('估算经营结余',total(rows,'balance'),'bottomLine')+'</div></section>';
    const s=scope.stores.length===5?'':'<button class="link" data-calc="all">比较全部五家店 '+icon('next')+'</button>';
    return top+'<div class="pnlGrid">'+pnl+expense+'</div><div class="pnlFoot">'+s+'<button class="secondary" data-tab="scenario">调整房租和单量试算 '+icon('arrow')+'</button></div>'+rollup(rows,scope)
  }
  let seq=0,clock;
  function reset(){seq++;clearTimeout(clock)}
  const presets=[['rent','月租减 500 元'],['volume','客单 +10% · 单量 −5%'],['staff','每月增员 3,000 元']];
  function trial(rows,scope,settings={},hint=''){
    if(!valid(rows))return '<div class="warn">'+esc(problems(rows))+'</div>';
    const single=rows.length===1;
    const input=(key,t,v,u,lo,hi)=>'<label class="simLabel">'+t+'<span><input type="number" min="'+lo+'" max="'+hi+'" step="0.01" required id="arg-'+key+'" value="'+v+'" data-sim="'+key+'"><small>'+u+'</small></span></label>';
    return '<div class="infoLine">'+icon('info')+'<span>以所选期间为基准，调整下方参数即可重算。原始账本和经营报告不会随试算改变。</span></div>'+
     '<div class="pnlGrid sim"><section class="panel"><div class="row"><h3>假设参数</h3><button data-calc="reset" class="link">恢复原值</button></div>'+
     '<label class="simStore">试算范围<select id="trialStore" aria-label="试算门店">'+(single?'':'<option value="all">所选 '+rows.length+' 家 · 统一比例</option>')+rows.map(r=>'<option value="'+r.store+'">'+r.store+'</option>').join('')+'</select></label>'+
     '<div id="trialFields" class="trialFields">'+input('ticket_pct','客单价变化',settings.ticket_pct??0,'%',-100,500)+input('orders_pct','订单量变化',settings.orders_pct??0,'%',-100,500)+'<div id="rental" class="trialFields"></div></div><p class="hint" id="rentHelp"></p>'+
     '<div class="trialPresets">'+presets.map(([k,n])=>'<button data-calc="'+k+'">'+n+'</button>').join('')+'</div>'+
     '<p class="hint">输入变化百分比。例如客单价提高 10%，填 10。单量下降 5%，填 −5。</p></section>'+
     '<section class="panel"><h3>试算结果</h3><div id="trialPreview" aria-live="polite">正在按原账本核算…</div></section></div>'+
     (hint?'<p class="hint" id="trialHint">'+esc(hint)+'</p>':'')+
     '<section class="panel wide"><h3>试算依据</h3><p class="hint" id="assumptions">按选定期间比较，结果不写入账本。</p></section>';
  }
  function attach(rows,scope,changes={},hint='',fromRent=null,announce=false){
    const sel=$('trialStore');
    if(!sel)return;
    let initial=true, needsStaff=announce&&/尚未指定新增月人工|请输入每月新增人工/.test(hint);
    const field=n=>$('arg-'+n);
    const pick=()=>sel.value==='all'?rows:rows.filter(r=>r.store===sel.value);
    const pane=$('trialPreview');
    function rentFields(){
      const one=pick().length===1, rate=sheet(pick()[0]).monthly_rent_cents/100;
      $('rental').innerHTML=one?['rent_yuan','staff_yuan'].map((k,i)=>'<label class="simLabel">'+(i?'新增月人工':'调整后月租')+'<span><input required type="number" min="0" max="1000000" step="0.01" data-sim="'+k+'" id="arg-'+k+'" value="'+(initial?(changes[k]??(i?0:rate)):(i?0:rate))+'"><small>元/月</small></span></label>').join(''):'';
      $('rentHelp').textContent=one?'原月租 '+money(Math.round(rate*100))+'，新增人工按每月总额输入。':'要调整租金或增员，请在上方选择一家店。';
      for(const id of ['rent','staff'])document.querySelector('[data-calc="'+id+'"]').disabled=!one;
    }
    function apply(name){
      const one=pick().length===1, rate=sheet(pick()[0]).monthly_rent_cents/100;
      field('ticket_pct').value=name==='volume'?10:0;
      field('orders_pct').value=name==='volume'?-5:0;
      if(one){
        field('rent_yuan').value=name==='rent'?Math.max(0,rate-500).toFixed(2):rate;
        field('staff_yuan').value=name==='staff'?3000:0;
      }
      recalc(false);
    }
    function recalc(defer,chat=false){
      const token=++seq;clearTimeout(clock);
      const inputs=Array.from(document.querySelectorAll('input[data-sim]'));
      if(inputs.some(n=>!n.checkValidity())){
        pane.innerHTML='<p class="warn">请填写有效数值。金额为 0 至 100 万元，变化为 −100% 至 500%，最多两位小数。</p>';return
      }
      const args=Object.fromEntries(inputs.map(n=>[n.dataset.sim,n.valueAsNumber]));
      if(needsStaff){
        needsStaff=false;
        if($('trialHint'))$('trialHint').hidden=true;
        chat=true;hint='';
      }
      const current=pick(), base=total(current,'balance');
      pane.textContent='正在重算…';
      clock=setTimeout(async()=>{
        try{
          const d=await post('/api/scenario',{scope:{...scope,stores:current.map(r=>r.store)},changes:args});
          if(seq!==token||!pane.isConnected)return;
          const result=d.cases.map(c=>c.estimate), value=sum(result,t=>t.balance_cents), delta=value-base;
          const updated=key=>sum(result,t=>t[key+'_cents']);
          const m=result[0],single=current.length===1;
          const savings=single&&m.monthly_saving_cents!=null&&m.monthly_saving_cents!==0?'每月租金'+(m.monthly_saving_cents>0?'节省 ':'增加 ')+money(Math.abs(m.monthly_saving_cents))+'。':'';
          const cover=args.staff_yuan>0?(m.break_even_daily_cents==null?'按现有贡献率无法覆盖新增人工。':'按原贡献率，每天需多收 '+money(m.break_even_daily_cents)+' 才能覆盖新增人工。'):'';
          const mismatch=chat&&single&&fromRent!=null&&Math.round(fromRent*100)!==sheet(current[0]).monthly_rent_cents?'你说的原租金与账本不符，已按账本月租 '+money(sheet(current[0]).monthly_rent_cents)+' 对照。':'';
          const change=(delta>0?'增加 ':delta<0?'减少 ':'持平')+(delta?money(Math.abs(delta)):'');
          pane.innerHTML='<div class="trialResult"><small>'+esc(subhead(current))+' · 模拟经营结余</small><strong>'+money(value)+'</strong><span class="'+color(delta)+'">较原账本'+change+'</span></div>'+
            table(['项目','原账本','试算'],[['订单净额','net'],['商品毛利','gross'],['房租','rent'],['人工','labor'],['费用合计','expenses'],['经营结余','balance']].map(([title,k])=>[title,money(total(current,k)),money(updated(k))]))+
            (savings||cover||mismatch?'<p class="hint">'+esc(mismatch+savings+cover)+'</p>':'');
          $('assumptions').textContent=m.assumptions;
          if(chat)say((hint?hint+'\n':'')+mismatch+subhead(current)+' · '+period(scope)+'\n'+savings+cover+'\n本期模拟经营结余 '+money(value)+'，较原账本 '+money(base)+' '+change+'。仅为假设试算。','assistant','<small class="trace">本地试算 · 未改账本</small>');
        }catch(e){
          if(token!==seq||!pane.isConnected)return;
          pane.textContent=e.message;if(chat)say(e.message,'problem');
        }
      },defer?160:0);
    }
    sel.onchange=()=>{initial=false;rentFields();recalc(false)};
    $('trialFields').oninput=()=>recalc(true);
    for(const el of document.querySelectorAll('.sim [data-calc]'))el.onclick=()=>apply(el.dataset.calc);
    rentFields();
    if(needsStaff&&field('staff_yuan')){
      field('staff_yuan').value='';
      field('staff_yuan').placeholder='待填写';
      pane.textContent='填入每月新增人工后，才能算出每天还需多卖多少。';
      if($('trialHint'))$('trialHint').hidden=true;
      say(hint,'assistant','<small class="trace">本地试算 · 等待补充</small>');
    }else recalc(false,announce);
    initial=false;
  }
  window.Profit=Object.freeze({answer,rollup,panel,trial,attach,reset,evidence,valid});
})();
