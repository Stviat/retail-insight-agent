/* A conversational pointer, never a stored amount or a copy of a user's message.
   Resolve all figures again from the currently visible, validated shop rows. */
(() => {
  'use strict';
  let focus = null;
  const reset = () => { focus = null; };
  const label = {
    ticket: '客单价', orders: '订单数', refund: '退款金额',
    cash: '净收款', order: '订单净额', paid: '顾客实付'
  };
  const effectName = {ticket:'客单价变化', orders:'订单数变化', refund:'退款变化'};
  const field = {cash:'cash_net', order:'order_net', paid:'paid'};
  const fromMetric = {cash_net:'cash', order_net:'order', paid:'paid'};
  const explain = {
    ticket: '实付客单价 = 顾客实付总额 ÷ 支付订单数，按订单计算，未扣退款。',
    orders: '支付订单数按付款订单去重统计，退款不抹去原支付记录。',
    refund: '退款金额是按当前口径从实付中扣除的退款。',
    cash: '净收款等于当期实付减去当期实际发生的退款。',
    order: '订单净额等于本期实付减去本期订单截至观察日发生的退款。',
    paid: '顾客实付是付款成功的订单金额合计，未扣退款。'
  };
  const meaning = {
    ticket: '客单价升高表示平均每单实付更多，降低表示每单花得更少。若客单价升高但订单数降得更多，总实付仍可能减少。还要核对退款和成本才能判断盈利。',
    orders: '订单数上升表示支付的订单更多，下降表示更少。同一顾客可下多单，不能直接当作客流变化。',
    refund: '退款增加会让同等实付下的净额变少，减少则相反。要同时看退款归属和订单规模，不能由退款金额单独推断商品质量。',
    cash: '净收款上升表示实际收退差额增加，下降表示减少。要分开看支付和退款，再看成本，才能判断盈利。',
    order: '订单净额升高表示本期订单扣除后续退款后留下的金额增加，降低则相反。对比时要保证观察天数一致。',
    paid: '实付上升表示收进的订单款更多，下降则更少。还要核对退货和成本，才能判断是否更赚钱。'
  };
  const nextCheck = {
    ticket: '先按门店比较同类商品的成交单价、每单件数和折扣。可小范围试一组搭配购，同时记录支付单量、退款和毛利。',
    orders: '先核对营业天数和支付批次，再对照同一星期几的订单量。有进店人数后才能区分客流与转化变化。',
    refund: '先区分本期退款和历史订单退款，再按订单核查退款金额、退货数量与原因。',
    cash: '把实付和退款分别对照上期，再核对跨周退款，以免把退款日期变化误判为销售变差。',
    order: '对齐两期退款观察天数，分开核查原始实付、后续退款和大额订单。',
    paid: '先拆分订单数量和客单价的变化，再看各门店的支付记录与商品结构。'
  };

  function key(sc) {
    return JSON.stringify([sc.dataset,sc.stores,sc.start,sc.end,sc.cutoff,sc.metric,sc.view]);
  }
  function aligned(sc,rs) {
    return sc && sc.stores?.length && rs?.length === sc.stores.length &&
      sc.stores.every(store => rs.some(row => row.store === store && row.metric === sc.metric &&
        row.current?.start === sc.start && row.current.end_exclusive === sc.end &&
        row.current.cutoff_exclusive === sc.cutoff));
  }
  function current() {
    return focus ? {metric:focus.metric,store:focus.store} : null;
  }
  function describe() {
    return focus ? (focus.store ? focus.store+' · ' : '')+label[focus.metric] : '';
  }
  function remember(text,topic,sc,rs) {
    // Definitions of two different metrics deliberately leave no single referent.
    const metric = ({ticket:'ticket',orders:'orders',orders_mean:'orders',
      refund:'refund',refund_mean:'refund',cash:'cash',order:'order',paid:'paid',
      amount:fromMetric[sc?.metric],mean:fromMetric[sc?.metric],delta:fromMetric[sc?.metric],
      high:fromMetric[sc?.metric],low:fromMetric[sc?.metric]})[topic];
    if (!Object.hasOwn(label,metric) || !aligned(sc,rs)) return reset();
    focus = {key:key(sc),metric,store:rs.length===1 ? rs[0].store : null};
  }

  const round = x => Math.sign(x)*Math.round(Math.abs(x));
  const format = (m,x) => m==='orders' ? cn(x)+' 笔' : money(round(x));
  const total = (rs,get) => rs.every(r=>Number.isSafeInteger(get(r))) ?
    rs.reduce((n,r)=>n+get(r),0) : null;

  // Keep the unrounded quotient for percentages and comparisons across stores.
  function value(rows,metric,prior) {
    const parts=rows.map(r=>prior?r.previous_figures:r);
    const n=total(parts,p=>p?.orders);
    if(metric==='orders')return n;
    if(metric==='refund')return total(parts,p=>p?.refund_cents);
    if(metric==='ticket'||metric==='paid'){
      const payments=total(parts,p=>p?.paid_cents);
      if(metric==='paid')return payments;
      return payments==null||!n?null:payments/n;
    }
    return total(rows,r=>{
      if(r.metric===field[metric])return (prior?r.previous:r.current)?.cents;
      if(prior)return null;
      return metric==='cash'?r.basis?.cash_cents:r.basis?.order_cents;
    });
  }
  const impact = (row,metric) => row.effects?.find(e=>e.label===effectName[metric])?.cents;
  function displayChange(rows,m) {
    const a=value(rows,m,true), b=value(rows,m,false);
    const subject=(rows.length===1?rows[0].store:rows.length+' 家店整体')+' · '+label[m];
    if(b==null){
      if(m==='ticket'&&value(rows,'orders',false)===0)return subject+'本期没有支付订单，无法计算。';
      if(m==='refund'&&rows[0].metric==='paid')return '当前选的是实付，未扣退款。请先切到净收款或订单净额。';
      return subject+'数据不全，暂不可报。';
    }
    if(a==null)return subject+'本期为 '+format(m,b)+'，缺少可比的上期值，暂不判断升降。';
    const phrase=b===a?'持平':(b>a?'上升':'下降')+(a>0?' '+(100*Math.abs(b-a)/a).toFixed(2)+'%':'');
    return subject+'从上期 '+format(m,a)+' 变为本期 '+format(m,b)+'，'+phrase+'。';
  }

  function contribution(rows,m) {
    if(!effectName[m])return '';
    const impacts=rows.map(r=>impact(r,m));
    if(!impacts.every(Number.isSafeInteger))return '缺少完整对照，暂不分解金额。';
    const positiveCounts=rows.every(r=>r.orders>0 && r.previous_figures?.orders>0);
    const msg=m==='orders'?'按上期客单价估算订单增减对实付金额的影响。':
      m==='refund'?'上期退款减本期退款，退款增加时对净额的贡献为负。':
      '用本期订单数乘两期客单价之差，得到对实付总额的影响。';
    const legend=m!=='refund'&&!positiveCounts?'任一期零单时，实付变化全部计入订单数影响。':msg;
    return '拆解栏的“'+effectName[m]+'”表示金额贡献。'+legend+'\n'+
      rows.map((r,i)=>r.store+' '+signed(impacts[i])).join('　');
  }
  function interpretation(rows,m) {
    const lines=[explain[m], displayChange(rows,m)];
    if(m==='ticket'){
      const n=value(rows,'orders',false),p=value(rows,'paid',false);
      if(n&&p!=null)lines.splice(1,0,'本期 '+money(p)+' ÷ '+cn(n)+' 笔 = '+format(m,p/n)+'。');
    }
    if(effectName[m])lines.push(contribution(rows,m));
    return lines.filter(Boolean).join('\n');
  }

  function select(store,metric,sc,rs) {
    reset();
    if(!Object.hasOwn(effectName,metric)||!aligned(sc,rs))return null;
    const row=rs.find(r=>r.store===store);
    if(!row)return null;
    focus={key:key(sc),metric,store};
    return interpretation([row],metric);
  }

  function reasons(rows,m) {
    const a=value(rows,m,true), b=value(rows,m,false);
    if(a==null||b==null)return displayChange(rows,m);
    const intro=displayChange(rows,m);
    if(m==='ticket'){
      const n=value(rows,'orders',false), prev=value(rows,'orders',true);
      const gross=value(rows,'paid',false), prevGross=value(rows,'paid',true);
      // Reweight last period's unrounded store tickets by current store order shares.
      // This separates within-store ticket change from changes in store mix.
      const mixPossible=rows.length>1&&rows.every(r=>r.orders>0&&r.previous_figures?.orders>0);
      let detail='实付从 '+money(prevGross)+' 变为 '+money(gross)+'，支付订单从 '+prev+' 笔变为 '+n+' 笔。';
      if(mixPossible){
        const mixed=rows.reduce((v,r)=>v+r.orders*value([r],m,true),0)/n;
        const mix=round(mixed-a), within=round(b-a)-mix;
        detail='按未舍入均价，整体每单变动 '+signed(round(b-a))+'。先以各店上期客单价计算，订单占比变化影响 '+signed(mix)+'，各店自身客单价变化影响 '+signed(within)+'。';
      }
      return intro+'\n'+detail+'\n价格、每单件数或折扣都可能影响客单价，需查看商品明细才能判断。';
    }
    if(m==='cash'||m==='order'||m==='paid'){
      const delta=value(rows,'paid',false)-value(rows,'paid',true);
      return intro+'\n实付变动 '+signed(delta)+(m==='paid'?'。':'，退款变动对净额的影响 '+signed(b-a-delta)+'。')+'\n'+nextCheck[m];
    }
    return intro+'\n'+contribution(rows,m)+'\n'+nextCheck[m];
  }

  function rank(rows,m,q) {
    const relative=/降幅|增幅|百分比|比例|跌幅|涨幅/.test(q);
    const byContribution=/贡献|影响最大|拖累/.test(q)&&!!effectName[m];
    const up=/升|增|涨|提高|多了/.test(q),down=/降|跌|减|少了|下滑|拖累/.test(q);
    const data=rows.map(row=>{
      const a=value([row],m,true), b=value([row],m,false);
      const delta=byContribution?impact(row,m):
        (a==null||b==null||relative&&a<=0)?null:relative?(b-a)*100/a:b-a;
      return {...row,delta};
    });
    if(data.some(r=>r.delta==null))return '部分门店缺少可比值，暂不排名。'+(relative?'上期非正数时不计算变化率。':'');
    const eligible=data.filter(r=>up&&!down?r.delta>0:down&&!up?r.delta<0:true);
    if(!eligible.length)return '所选门店的'+label[m]+(down?'均未下降。':'均未上升。');
    const least=/最少|最小/.test(q);
    const target=(least?Math.min:Math.max)(...eligible.map(r=>Math.abs(r.delta)));
    const best=eligible.filter(r=>Math.abs(r.delta)===target);
    const unit=byContribution?'金额贡献':relative?'变化率':'变化量';
    const fmt=x=>byContribution?signed(x):relative?x.toFixed(2)+'%':m==='orders'?(x>0?'+':'')+x+' 笔':signed(round(x));
    const direction=byContribution?'金额贡献':down&&!up?'下降':up&&!down?'上升':'变动';
    const degree=byContribution||direction==='变动'?(least?'最小':'最大'):(least?'最少':'最多');
    return best.map(r=>r.store).join('、')+' 的'+label[m]+direction+degree+
      '（按'+unit+'比较）。\n'+data.map(r=>r.store+' '+fmt(r.delta)).join('　');
  }

  function identify(q) {
    if(/客单价|每单实付|平均每单|单均实付/.test(q))return 'ticket';
    if(/订单数|订单量|支付单量|订单笔数/.test(q))return 'orders';
    if(/订单净额/.test(q))return 'order';
    if(/净收款/.test(q))return 'cash';
    if(/退款金额|退款变化|退款额|退款变动/.test(q))return 'refund';
    if(/顾客实付|支付金额|实付金额/.test(q))return 'paid';
    return null;
  }

  function answer(text,sc,rs=[]) {
    if(!aligned(sc,rs)){ reset(); return null; }
    if(focus&&focus.key!==key(sc))reset();
    const q=String(text||'').normalize('NFKC').replace(/\s+/g,'');
    // Avoid swallowing computations on new scopes, simulations, and report edits.
    if(!q||/如果|假设|试算|模拟|假如|[0-9]%|百分之|利润|盈利|毛利|成本|房租|租金|水电|人工|营销|工资|开店|赚|亏|结余|库存|营业额|客流|天气|预测/.test(q))return null;
    if(/核对|备注|报告|报表|周报|汇报|导出|待核|按日|趋势|每天|明细|图例|实线|虚线|柱子|这个点|这笔|那笔|这一天|同时|上周|本周|上月|本月|最近|昨天|今年|[0-9]月|[0-9][./-]\d|截止|观察日|重试|改成|修改|改为|切换|换成|只看|仅看|去掉|加上|取消|重新|全部门店|(?<!哪)[一二三四五两12345]家|第.家|看一下|统计一下|如何计算退款|口径|区别|差别|按原/.test(q))return null;
    const explicit=identify(q);
    const metric=explicit||focus?.metric;
    const describeSignal=/什么意思|代表[了着]?什么|意味着|含义|怎么理解|说明了?什么|有何意义|定义|是什么|怎么[算看]|解释|啥意思|指什么|如何计算|为何物/.test(q);
    const moves=/上升|下降|升高|降低|走高|增加|减少|波动|上涨|变高|变低|变大|变小|高低|越高|越低|涨跌|升降|增减|涨了|跌了|下滑|回落|[增降跌涨]幅/.test(q);
    const interpret= /变化|变动|贡献|影响金额/.test(q)&&describeSignal;
    const why=/为什么|为何|为啥|原因|怎么会|怎么回事|怎么就/.test(q);
    const norm=/正常|合理吗|好不好|算不算|算高|算低|算好|是好是坏|健康吗|好事|高吗|低吗|是好还是坏|高越好|低越好|高好|低好/.test(q);
    const improve=/怎么(?:做|改|办|提升|提高|降低|优化)|如何(?:改|提升|提高|降低|优化)|有什么建议|改善|改进|该怎么|有啥建议/.test(q);
    const ranking=/哪[个一家些]*(?:门店|店)|哪一?家|谁|[增降跌涨]幅最大(?:的)?店/.test(q)&&/最多|最大|最少|最小|最厉害|最明显|最严重|最快|拖累/.test(q);
    const pointer=/这(?:个|一)?(?:数值|数字|指标|变化|值|金额|项|条|个数)|它|刚才|上述|这个数/.test(q);
    if(!metric){
      if(pointer&&/升高|降低|下降|含义|正常|什么意思|代表什么/.test(q))
        return '你指的是哪个数字？可以点「变动拆解」中的一项，或告诉我指标名，例如“客单价变化”。';
      return null;
    }
    const ids=[...q.matchAll(/S0?(\d+)(?!\d)/gi)].map(x=>'S'+String(Number(x[1])).padStart(2,'0'));
    if(ids.length>1||ids.length===1&&!sc.stores.includes(ids[0]))return null;
    if(explicit&&((/净收款/.test(q)&&/净额|客单价|订单数/.test(q))||/和|与/.test(q)&&!moves))return null;
    const store=ids[0]||(!explicit||focus?.metric===metric?focus?.store:null)||(rs.length===1?rs[0].store:null);
    const rows=store?rs.filter(r=>r.store===store):rs;
    if(!rows.length){reset();return null}
    let response;
    if(ranking&&explicit&&!focus&&field[explicit])return null;
    if(ranking&&(moves||/变化|变动|贡献|拖累|影响/.test(q))){
      response=rank(rs,metric,q);
    }else if(improve){
      response=nextCheck[metric]+' 建议用相同口径对照，避免把同期变化直接当作改进效果。';
    }else if(norm){
      response=displayChange(rows,metric)+'\n单看两期无法判断是否正常。请对照同店过去几周的相同工作日、节假日和商品结构。'+(metric==='ticket'?'客单价高也可能伴随订单数减少。':'');
    }else if(why&&(moves||pointer||/变化|变动/.test(q))){
      response=reasons(rows,metric);
    }else if(moves&&describeSignal){
      response=meaning[metric]+'\n'+displayChange(rows,metric);
      if(effectName[metric]&&store)response+='\n'+contribution(rows,metric);
    }else if(interpret||metric==='ticket'&&describeSignal||!explicit&&pointer&&describeSignal){
      response=interpretation(rows,metric);
    }else if(moves&&/多少|几成|几个百分点|幅度|了吗|了没/.test(q)){
      response=displayChange(rows,metric);
    }else return null;
    focus={key:key(sc),metric,store:ranking?null:store};
    return response;
  }

  window.MetricFocus=Object.freeze({answer,remember,select,reset,describe,current});
})();
