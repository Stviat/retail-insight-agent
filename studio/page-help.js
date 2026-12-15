/* Questions about the displayed chart or a selected record stay in this tab.
   Store a pointer only. Resolve amounts from the currently displayed results. */
(() => {
  'use strict';
  let focus = null;
  const reset = () => { focus = null; };
  function select(store, ref) {
    focus = store && ref ? {store, ref} : null;
  }
  function selectDay(index) {
    const i = typeof index === 'string' && /^\d+$/.test(index) ? Number(index) : index;
    focus = Number.isSafeInteger(i) && i >= 0 ? {index:i} : null;
  }
  function describe(sc, rs) {
    if (!focus) return '';
    if (focus.ref) return focus.store + ' · 退款 ' + focus.ref;
    const date = rs?.[0]?.current?.days?.[focus.index]?.day;
    return '每日趋势 · ' + (date || ('第 ' + (focus.index + 1) + ' 天'));
  }

  const hasChart = sc => ['compare', 'trend', 'refunds'].includes(sc.view);
  const short = d => d.slice(5).replace('-', ' 月 ') + ' 日';
  const span = p => short(p.start) + '至 ' + short(day(p.end_exclusive || p.end, -1));
  const axis = '水平网格线用于对齐左侧金额刻度，单位是元，不代表另一组交易。';
  const bars = '「门店对比」上方的蓝色柱表示本期，下方的灰色柱表示上期。条长按金额绝对值绘制，负数显示为橙色，请同时看正负号。';
  const effects = '「变动拆解」中，右侧绿色条表示增加，左侧橙红色条表示减少。订单数、客单价和适用的退款影响相加，等于本期金额减上期金额。每家店单独缩放，跨店请比较标注金额。';
  const pickRefund = '请在「口径核对」里点一下退款编号，关闭明细后再问。我会按那笔退款的原订单、发生日和计入日解释。';
  const pickDay = '请在「经营概览」的每日趋势图中点一下具体日期，再问这一天的金额或变化。';
  const waiting = '当前没有已完成的分析，请先完成查询再核对具体金额。';
  const noChart = '当前视图没有每日趋势图。切到「经营概览」可查看实线和虚线。';

  function currentRows(sc, rs) {
    return rs.length > 0 && rs.length === sc.stores.length &&
      sc.stores.every(store => rs.some(r => r.store === store &&
        r.current?.start === sc.start && r.current.end_exclusive === sc.end &&
        r.current.cutoff_exclusive === sc.cutoff && r.metric === sc.metric));
  }

  function refund(sc, rs) {
    if (!focus?.ref) return pickRefund;
    if (!currentRows(sc,rs)) return waiting;
    const b = rs.find(r => r.store === focus.store)?.basis;
    const line = b?.lines?.find(t => t.event_id === focus.ref);
    if (!line || b.difference_cents == null) return '这笔退款已不在当前差额明细内。' + pickRefund;
    const payment = line.payment_day ?
      line.payment_day + ' 实付 ' + money(line.payment_cents) : '原支付明细暂不可核';
    const amount = money(line.refund_cents ?? Math.abs(line.cents));
    const cash = line.cents < 0;
    const why = cash ?
      '退款发生在本期，原订单在本期之前支付。因此只从当期净收款扣除。' :
      '订单在本期支付，退款在本期结束后、观察截止日以内发生。因此只从订单净额扣除。';
    return describe() + '，对应订单 ' + line.order_id + '。\n' + payment + '，' +
      line.event_day + ' 退款 ' + amount + '，计入 ' + line.bucket + '。\n' + why +
      '对「当期净收款 − 订单净额」的影响为 ' + signed(line.cents) + '。';
  }

  function dayInfo(sc, rs) {
    if (!hasChart(sc) || focus?.index == null) return pickDay;
    if (!currentRows(sc,rs)) return waiting;
    const i = focus.index;
    const now = rs[0].current.days?.[i]?.day;
    const before = rs[0].previous?.days?.[i]?.day;
    if (!now || !before || !rs.every(r => r.current.days?.[i]?.day === now &&
        r.previous?.days?.[i]?.day === before)) return pickDay;
    const value = sum(rs, r => r.current.days[i].cents);
    const prior = sum(rs, r => r.previous.days[i].cents);
    const result = rs.map(r => r.store).join('、') + ' 的' + names[sc.metric] + '合计\n' +
      now + '（实线）' + money(value) + '\n' + before + '（虚线）' + money(prior);
    if (value == null || prior == null) return result + '\n对应日期的批次不完整，不能算差额。';
    const delta = value - prior;
    return result + '\n' + (delta === 0 ? '这两天金额相同。' :
      '本期这一天比上期对应日' + (delta > 0 ? '多' : '少') + ' ' + money(Math.abs(delta)) + '。');
  }

  function answer(text, sc, rs = []) {
    const q = String(text || '').normalize('NFKC').replace(/\s+/g,'');
    if (!q || !sc || !Array.isArray(rs)) return null;
    // Leave changes to the task planner, even if they refer to elements of the current chart.
    if (/生成|导出|写入|补上|备注|待核事项|周报|报表|切换|重新|改为|改成|改按|换成|只看|只保留|去掉|移除|删除|增加门店|加上|查询|帮我查|恢复全部|接着分析/.test(q)) return null;
    if (/毛利|利润|净赚|能赚|成本|预测/.test(q)) return null;
    if (/(?:这|那|该|刚才|选中|点开|刚点)(?:的)?(?:一)?(?:笔|个订单|个退款|条退款|个单子|张订单)|这单|那单/.test(q)) {
      if (/全部|总共|合计|平均|几笔|多少笔|各店|多少家/.test(q)) return null;
      return refund(sc,rs);
    }
    if (/这(?:一)?天|这(?:一)?(?:个)?点|这个日期|这个数据点|选中(?:的)?(?:日期|点)|当天的点|那天/.test(q) &&
        !/退款|订单号|哪个门店|哪家店/.test(q)) return dayInfo(sc,rs);
    const dateQuestion = /^(?:请问|那|这里的|图中的|对照的)?(?:上期|本期|对照期|上个周期|上一期)(?:和本期|和上期)?(?:具体)?(?:是|指|对应|算|指的|代表|包括|为)?(?:哪几天|什么时候|哪段时间|哪一周|哪周|哪一段|哪段|从?几号到几号|从?哪天到哪天|哪几号|从?哪天算起|什么日期|日期范围|的日期|的时间范围|什么意思|什么)(?:呢|吗|呀|啊)?[?。!]*$/;
    if (dateQuestion.test(q)) {
      if (!currentRows(sc,rs)) return waiting;
      return '本期为 ' + span(sc) + '，上期为 ' + span(rs[0].previous) +
        '。上期取本期之前等长的一段时间，退款观察截止日也同步前移。';
    }
    const line = /虚线|实线|点线|折线|灰色的?线|[蓝绿](?:色)?的?线|这条线|两条线|网格线|横向网格|水平线/.test(q);
    const change = /红绿条|红色条|橙(?:色|红)?条|左右的条|变动拆解|变动分解|贡献条/.test(q);
    const bar = /柱状图|柱子|柱形图|[蓝绿](?:色)?(?:的)?(?:柱|条)|灰(?:色)?(?:的)?(?:柱|条)|条形图|长条/.test(q);
    if (!(line || change || bar)) return null;
    if (/绘制|画出|画(?:个|一)|按日|趋势分析|做个|看看|帮我分析|排行|下降最多|增长最多|给我展示|画成|显示一下|用折线|用柱状|列出/.test(q)) return null;
    if (!/意思|代表|表示|什么|为啥|为何|怎么|区别|解释|指的|用于|干嘛|如何|啥|哪一|看懂|看不懂|含义|这|那|哪条|哪天|读懂|对应|[?]/.test(q)
        && /S\d{1,2}|门店\d|第.家|全部门店|上周|本周|分析|收款|退款|实付|净额|金额|对比/i.test(q)) return null;
    if (!hasChart(sc)) {
      if (line) return noChart + '如果你指的是趋势图里的灰色虚线，它表示上期，蓝色实线表示本期。';
      return '当前视图没有这组柱条。可以在「经营概览」中查看门店对比和变动拆解。';
    }
    if (!currentRows(sc,rs)) return waiting;
    if (line) {
      if (/水平|横向|网格|背景|横着|平行|横线/.test(q)) return axis;
      const previous = rs[0].previous;
      const hasPrevious = previous.days?.some((_,i) => rs.every(r => r.previous.days?.[i]?.cents != null));
      const main = '每日趋势图中，灰色虚线表示上期（' + span(previous) +
        '），蓝色实线表示本期（' + span(sc) + '）。两条线按相同天数对齐，展示所选门店每天的' +
        names[sc.metric] + '合计。';
      const gaps = hasPrevious === false ? '上期缺少可展示的数据，图中可能只有实线。' :
        rs.some(r => !r.previous.complete || !r.current.complete) ? '缺失的日期会留空，不按零显示。' : '';
      return main + gaps + (/虚线|点线/.test(q) ? '\n' + axis : '');
    }
    if (change) return effects;
    if (bar) return bars + (/绿/.test(q) && !/门店对比|柱/.test(q) ? '\n' + effects : '');
    return null;
  }
  window.PageHelp = Object.freeze({answer, select, selectDay, describe, reset, hasFocus:()=>!!focus});
})();
