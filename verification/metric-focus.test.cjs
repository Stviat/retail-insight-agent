// Real three-store fixture from the 2026-11-23 to 29 synthetic ledger.
'use strict';
const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const env=vm.createContext({window:{}});
for(const file of ['views.js','metric-focus.js']){
  vm.runInContext(readFileSync(join(__dirname,'..','studio',file),'utf8'),env,{filename:file});
}
const mf=env.window.MetricFocus;
const sc={dataset:'demo',metric:'cash_net',stores:['S01','S02','S03'],start:'2026-11-23',end:'2026-11-30',cutoff:'2026-12-07',view:'compare'};
function row(store,paid,n,refund,prev,k,priorRefund,contributions) {
  return {store,metric:'cash_net',paid_cents:paid,orders:n,refund_cents:refund,
    current:{start:sc.start,end_exclusive:sc.end,cutoff_exclusive:sc.cutoff,cents:paid-refund},
    previous:{cents:prev-priorRefund},
    previous_figures:{paid_cents:prev,orders:k,refund_cents:priorRefund},
    effects:contributions.map((cents,i)=>({label:['订单数变化','客单价变化','退款变化'][i],cents}))};
}
const rs=[
  row('S01',717500,78,72650,1114700,113,73950,[-345261,-51939,1300]),
  row('S02',1226900,99,61400,1000300,85,34900,[164755,61845,-26500]),
  row('S03',942800,141,39000,1001000,141,38300,[0,-58200,-700])
];
const orig=JSON.stringify([sc,rs]);
const ask=(q,scope=sc,rows=rs)=>mf.answer(q,scope,rows);
function includes(s,...parts){
  for(const p of parts)assert.ok(s?.includes(p),JSON.stringify({missing:p,in:s}));
}
const answer=ask('客单价变化是什么意思');
includes(answer,'28,872.00','318','客单价','91.92','90.79','1.22%','金额贡献','−¥519.39','+¥618.45','−¥582.00');
includes(ask('这个数字升高或降低代表什么'),'升高','降低','每单','1.22%');
includes(ask('为什么会下降'),'订单占比','+¥0.39','−¥1.51','折扣');
includes(ask('哪家店下降最多'),'S01','变化量');
assert.ok(ask('哪家店下降最多').startsWith('S01'));
assert.ok(ask('哪一家店降幅最大？').startsWith('S01'));
assert.ok(ask('哪家店对减少的金额贡献最大？').startsWith('S03'));
assert.ok(ask('哪家店对客单价变化贡献的影响最大').startsWith('S02'));
includes(ask('这个数字正常吗'),'无法判断','几周');
includes(ask('怎么改善'),'每单件数','折扣');
assert.equal(ask('如果提高10%会怎么样'),null);
assert.equal(mf.current().metric,'ticket');
includes(mf.select('S01','ticket',sc,rs),'98.65','91.99','−¥519.39','本期订单数');
includes(mf.describe(),'S01','客单价');
includes(ask('这个数字升高代表什么'),'S01','−¥519.39');
includes(mf.select('S02','refund',sc,rs),'−¥265.00','退款增加');
includes(ask('这项降低代表什么'),'退款增加','S02');
includes(mf.select('S01','orders',sc,rs),'113 笔','78 笔','−¥3,452.61');
mf.remember('三家的净收款是多少','amount',sc,rs);
includes(ask('这个数字升高或降低代表什么'),'净收款','27,141.50');
mf.remember('客单价是多少','ticket',sc,rs);
const moved={...sc,dataset:'other'};
assert.doesNotMatch(ask('这个数字升高或降低代表什么',moved,rs)||'',/90.79/);
assert.equal(mf.current(),null);
mf.select('S03','orders',sc,rs);
assert.equal(ask('这个数字升高或降低代表什么', {...sc,stores:['S02']},[rs[1]]).includes('S03'),false);
mf.reset();
assert.equal(mf.describe(),'');
assert.equal(ask('哪家店净收款下降最多？'),null);
for (const q of ['三家的净收款是多少','平均每家店能赚多少钱','S1一家店一周能让我赚多少钱','扣除退款是在什么基础上扣的','净收款是什么意思','净收款和净额有什么区别','这个虚线是什么意思','为什么扣这笔退款','哪家店净收款最多','只看第一家，重点分析退款','生成周报，退款分析提前','这个点是多少','改成先看第二家店','明天赚多少','客单价增加10%会怎样']){
  assert.equal(ask(q),null,q);
}
const empty=row('S01',0,0,0,100,1,0,[-100,0,0]);
const only={...sc,stores:['S01']};
includes(ask('客单价变化是什么意思',only,[empty]),'没有支付订单','无法计算');
const missing=row('S01',300,2,0,null,null,null,[]);
includes(ask('客单价变化是什么意思',only,[missing]),'上期','暂不');
const earlier=row('S01',12345,3,0,0,0,0,[12345,0,0]);
const msg=ask('客单价变化是什么意思',only,[earlier]);
assert.doesNotMatch(msg,/NaN|Infinity|undefined|−?100\.00%/);
assert.equal(JSON.stringify([sc,rs]),orig);
console.log('Metric focus: screenshot, follow-ups, selected effects, changed scope, ordinary questions and missing data passed.');
