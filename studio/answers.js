/* Build answers from integer cents in the scoped ledger response. No generated amounts. */
(() => {
  'use strict';
  const cash = r => r.basis.cash_cents;
  const order = r => r.basis.order_cents;
  const paid = r => r.paid_cents;
  const current = r => r.current.cents;
  const count = r => r.orders;

  function ratio(total, denominator) {
    if (total == null || !denominator) return null;
    return Math.sign(total) * Math.floor((2 * Math.abs(total) + denominator) / (2 * denominator));
  }

  function explain(d, scope, rows) {
    const base = d.message;
    if (!rows.length || !scope) return base;
    const selected = rows.map(x => x.store).join('、');
    const gross = sum(rows,paid), cashValue = sum(rows,cash), orderValue = sum(rows,order);
    const storeLabel = rows.length===1 ? selected : rows.length+' 家门店合计';
    const example = '\n\n'+period(scope)+' · '+storeLabel+'\n';
    const incomplete = '退款批次不全，不能用零代替缺失的退款。';
    const basis = scope.metric==='paid' ? '当前选的是顾客实付，没有扣除退款。' :
      scope.metric==='order_net' ? '当前按原支付订单扣款，观察至 '+day(scope.cutoff,-1)+'。' :
      '当前按退款实际发生日扣款。';
    const applied = scope.metric==='paid' ? gross : scope.metric==='order_net' ? orderValue : cashValue;
    const formula = net => gross==null ? '支付数据不全，暂不可报。' : net==null ? incomplete :
      '实付 '+money(gross)+' − 退款 '+money(gross-net)+' = '+money(net)+'。';
    switch (d.reply) {
      case 'basis':
        return basis+'\n'+base+example+(scope.metric==='paid'?'实付 '+money(gross)+'。':formula(applied));
      case 'difference': case 'net':
        return base+example+'当期净收款 '+money(cashValue)+'\n订单净额 '+money(orderValue)+'\n'+
          (cashValue==null||orderValue==null?incomplete:
            cashValue===orderValue?'本期两种计算结果一致。':'净收款比订单净额'+(cashValue>orderValue?'多 ':'少 ')+money(Math.abs(cashValue-orderValue))+'。');
      case 'cash':return base+example+formula(cashValue);
      case 'order':return base+example+formula(orderValue)+'\n观察至 '+day(scope.cutoff,-1)+'。';
      case 'cutoff':return base+'\n本次统计至 '+day(scope.end,-1)+'，退款观察至 '+day(scope.cutoff,-1)+'。';
      case 'paid':return base+example+money(gross)+'。';
      case 'ticket':case 'orders': {
        const n=sum(rows,count);
        if(n==null)return base+example+'支付批次不全。';
        return base+example+(d.reply==='orders'?n+' 笔。':n?money(gross)+' ÷ '+n+' 笔 = '+money(ratio(gross,n))+'。':'零笔支付，无可用客单价。');
      }
      case 'earnings_mean':case 'earnings': {
        const wanted=d.scope;
        const matches=scope.dataset===wanted.dataset && scope.start===wanted.start && scope.end===wanted.end &&
          scope.cutoff===wanted.cutoff && selected===wanted.stores.join('、');
        if(!matches)return base+'\n请先选定要核对的门店和时间，再问店均净收款。';
        if(cashValue==null)return base+'\n当前批次不全，连净收款也暂不可报。';
        return base+'\n\n如果你想看实际收退，'+period(scope)+' '+selected+' 的净收款合计 '+money(cashValue)+'。'+
          (d.reply==='earnings_mean'?'\n店均净收款 '+money(ratio(cashValue,rows.length))+'（合计 ÷ '+rows.length+'）。':'');
      }
      case 'gaps':{
        const bad=rows.find(x=>x.basis.gaps.length);
        return base+(bad?'\n'+bad.store+' · '+bad.basis.gaps[0].day+' '+(bad.basis.gaps[0].kind==='refunds'?'退款':'支付')+'批次异常。':'');
      }
      default:return base;
    }
  }

  function lookup(mode,scope,rows) {
    const range=period(scope)+' · '+rows.map(d=>d.store).join('、');
    const label=names[scope.metric];
    if(mode==='both') {
      const ca=sum(rows,cash),ord=sum(rows,order);
      return range+'\n当期净收款合计 '+money(ca)+'\n订单净额合计 '+money(ord)+'\n'+
        (ca==null||ord==null?'批次不全，暂不计算差额。':'净收款 − 订单净额 = '+signed(ca-ord)+'。')+
        (rows.length>1?'\n'+rows.map(r=>r.store+'　'+money(cash(r))+' / '+money(order(r))).join('\n'):'');
    }
    let field=current,title=label,fmt=money,avg=mode.endsWith('_mean')||mode==='mean';
    if(mode.startsWith('orders')){field=count;title='支付订单';fmt=n=>n==null?'暂不可报':cn(n,Number.isInteger(n)?0:2)+' 笔'}
    if(mode.startsWith('refund')){
      title=scope.metric==='order_net'?'本期订单对应退款':'本期实际退款';
      field=r=>r.refund_cents;
    }
    if(mode==='ticket') {
      const n=sum(rows,count),p=sum(rows,paid);
      const detail=rows.length===1?'':'\n'+rows.map(r=>r.store+'　'+(r.orders?money(r.avg_cents):r.orders===0?'无订单':'暂不可报')).join('\n');
      return range+'\n'+(n==null?'支付批次不全，客单价暂不可报。':n?'实付客单价 '+money(ratio(p,n))+'（'+money(p)+' ÷ '+n+' 笔）。':'零笔支付，无法计算客单价。')+detail;
    }
    const all=sum(rows,field),incomplete=rows.filter(r=>field(r)==null);
    const detail=rows.map(r=>r.store+'　'+fmt(field(r))).join('\n');
    if(incomplete.length) return range+'\n'+incomplete.map(r=>r.store).join('、')+' 批次不全，'+title+'暂不可报。'+(rows.length>1?'\n不计算合计或店均值。\n'+detail:'');
    if(mode==='high'||mode==='low'){
      const extreme=(mode==='high'?Math.max:Math.min)(...rows.map(field));
      const stores=rows.filter(r=>field(r)===extreme).map(r=>r.store);
      return period(scope)+' '+title+(mode==='high'?'最高':'最低')+'的是 '+stores.join('、')+'，'+fmt(extreme)+'。\n'+detail;
    }
    if(mode==='delta'){
      const prev=sum(rows,r=>r.previous.cents);
      if(prev==null)return '上期批次不全，无法比较。'+range+' 的'+title+'为 '+fmt(all)+'。';
      return title+'合计较上期'+(all===prev?'持平':(all>prev?'增加 ':'减少 ')+money(Math.abs(all-prev)))+'。\n本期 '+money(all)+'，上期 '+money(prev)+'。\n'+rows.map(r=>r.store+'　'+signed(r.delta_cents)).join('\n');
    }
    const total=title+'合计 '+fmt(all);
    if(avg)return period(scope)+' · '+rows.length+' 家门店\n店均'+title+' '+fmt(mode==='orders_mean'?all/rows.length:ratio(all,rows.length))+'。\n'+total+'，按 '+rows.length+' 家计算。';
    return rows.length===1?range+'\n'+title+' '+fmt(all)+'。':total+'。\n'+period(scope)+' · '+rows.length+' 家门店\n'+detail;
  }
  function trend(scope,rows){
    const series=rows[0].current.days.map((d,i)=>({day:d.day,amount:sum(rows,r=>r.current.days[i].cents)}));
    const total=sum(rows,current);
    if(total==null||series.some(x=>x.amount==null))return '所选日期有缺失批次，无法可靠判断峰值和最低点。';
    const ordered=[...series].sort((a,b)=>a.amount-b.amount);
    const lo=ordered[0],hi=ordered.at(-1);
    const line=names[scope.metric]+'合计 '+money(total)+'。';
    if(lo.amount===hi.amount)return line+'每日金额均为 '+money(hi.amount)+'。';
    return line+'\n最高 '+md(hi.day)+'　'+money(hi.amount)+'\n最低 '+md(lo.day)+'　'+money(lo.amount)+'。';
  }
  window.RetailAnswer=Object.freeze({lookup,explain,trend});
})();
