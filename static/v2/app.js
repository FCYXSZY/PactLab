const local = window.LOCAL,
  market = window.MARKET,
  cache = "pactlab.v2.sandbox",
  iconsMap = { ...baseIcons, ...icons };
const blank = () => ({ available: 10000, escrow: 0, released: 0 });
const uid = () => crypto.randomUUID().replaceAll("-", "");
function defaultPlan(s) {
  return {
    s,
    option: 0,
    budget: market[s].budget,
    tags: [0, 1],
    mode: "fault",
    replace: s < 2,
    exclude: [],
  };
}
function sandboxQuote(p) {
  const m = market[p.s],
    bids = m.goods.map(([name, desc, min, ts], i) => {
      const floor = min + m.extra[p.option],
        step = p.s >= 2 ? 3 * (2 + i) : 3 * (6 + 2 * i),
        start = floor + 3 * step;
      let rounds = [{ bid: 0, ask: start }];
      for (let n = 1; n <= 3; n++) {
        let bid = Math.min(
            Math.floor(p.budget / 3) * 3,
            n === 3 ? rounds.at(-1).ask : 3 * Math.floor((start * (75 + n * 4)) / 300),
          ),
          ask = floor + (3 - n) * step;
        rounds.push({ bid, ask });
        if (bid >= ask) break;
      }
      const missing = p.tags.filter((t) => !ts.includes(t)).map((t) => m.tags[t]),
        price = rounds.at(-1).ask;
      return {
        i,
        rounds,
        price,
        reason: p.exclude.includes(i)
          ? "已排除"
          : missing.length
            ? "缺少" + missing.join("、")
            : price > p.budget
              ? "超预算"
              : "",
      };
    });
  return {
    params: JSON.parse(JSON.stringify(p)),
    bids,
    ranked: bids
      .filter((x) => !x.reason)
      .sort((a, b) => a.price - b.price)
      .map((x) => x.i),
  };
}
function rows(o) {
  return catalog[21 + o].rows;
}
function sandboxRun(key, plan, balance) {
  let steps = [],
    { params: p, bids, ranked } = plan;
  for (let n = 0; n < Math.min(2, ranked.length); n++) {
    const idx = ranked[n],
      v = bids[idx].price;
    if (n && (!p.replace || v > balance)) break;
    if (v > balance || v > p.budget) throw Error("积分不足");
    const add = (title, status, paid, refund, checks) =>
      steps.push({ title, status, idx, price: v, held: v - paid - refund, paid, refund, checks });
    add(n ? "改订托管" : "首次托管", "待交付", 0, 0);
    let broken = !n && p.mode !== "normal";
    let expected =
      p.s === 2
        ? catalog[p.option ? 20 : 18].lines.map((a) => a.join(" / "))
        : p.s === 3
          ? rows(p.option).map((x) => x.after)
          : ["已确认"];
    const checks = expected.map((x, i) => ({
      expected: x,
      actual: broken && i === expected.length - 1 ? (p.s === 3 ? rows(p.option)[2].before : "") : x,
      ok: !broken || i !== expected.length - 1,
    }));
    if (!broken) {
      add("验收结清", "已结清", v, 0, checks);
      break;
    }
    if (p.s < 2) {
      add("违约全退", "全额退款", 0, v, checks);
      continue;
    }
    add("按项冻结", "争议中", (2 * v) / 3, 0, checks);
    if (p.mode === "repair")
      add(
        "补正结清",
        "已结清",
        v,
        0,
        expected.map((x) => ({ expected: x, actual: x, ok: true })),
      );
    else add("逾期退回", "部分退款", (2 * v) / 3, v / 3, checks);
    break;
  }
  return { plan, steps, key, at: Date.now(), mode: "sandbox" };
}
function playback(job) {
  const out = [],
    { plan, steps } = job,
    { params: p, bids, ranked } = plan,
    m = market[p.s],
    first = bids[ranked[0]],
    names = m.goods.map((x) => x[0]);
  let values = [0, 0, 0],
    refund = 0,
    seller = first.i;
  function frame(title, desc, phase, icon, actor = 0, tone = "") {
    out.push({ title, desc, phase, icon, actor, tone, seller, values: [...values] });
  }
  frame(
    "小契收到你的授权",
    "预算 " + p.budget + " 分 · " + (p.tags.map((t) => m.tags[t]).join("、") || "无额外条件"),
    "授权",
    "ShieldCheck",
  );
  frame(
    "收集三家报价",
    bids.map((x) => names[x.i] + " " + x.rounds[0].ask + " 分").join(" · "),
    "询价",
    "Network",
    1,
  );
  first.rounds
    .slice(1)
    .forEach((r, i) =>
      frame(
        "第 " + (i + 1) + " 轮议价",
        "小契出价 " +
          r.bid +
          " 分，" +
          names[first.i] +
          " 要价 " +
          r.ask +
          " 分。" +
          (r.bid >= r.ask ? "接受商家价。" : ""),
        "协商",
        "MessagesSquare",
        1,
      ),
    );
  frame(
    names[first.i] + " 胜出 · " + first.price + " 分",
    bids
      .filter((x) => x.i !== first.i)
      .map((x) => names[x.i] + "：" + (x.reason || "报价 " + x.price + " 分"))
      .join(" · "),
    "决策",
    "CheckCheck",
    0,
  );
  for (let x of steps) {
    seller = x.idx;
    let name = names[x.idx],
      r = x.receipt && job.mode !== "sql" ? " · 区块 #" + x.receipt.height : "";
    refund += x.refund;
    values = [x.held, x.paid, refund];
    if (x.status === "待交付")
      frame(
        name + " · " + x.title + " " + x.price + " 分",
        "资金暂时冻结，等待服务交付" + r,
        "托管",
        "Lock",
        2,
      );
    if (x.status === "全额退款") {
      frame(
        m.fault + " · " + x.refund + " 分退回",
        "交付凭证缺失，按约全额退款" + r,
        "违约",
        "ShieldAlert",
        3,
        "warn",
      );
      if (steps.length > 2)
        frame(
          "小契重新选择服务商",
          names[steps[2].idx] + " 报价 " + steps[2].price + " 分，符合原授权，无需追加预算。",
          "改订",
          "RefreshCw",
          0,
        );
    }
    if (x.status === "争议中")
      frame(
        m.fault + " · 冻结 " + x.held + " 分",
        "前两项支付 " +
          x.paid +
          " 分。第三项" +
          (p.s === 3
            ? "应为 " + x.checks[2].expected + " 元，收到 " + x.checks[2].actual + " 元。"
            : "为空，等待补正。") +
          r,
        "仲裁",
        "Scale",
        3,
        "warn",
      );
    if (x.status === "部分退款")
      frame(
        "补正超时 · " + x.refund + " 分已退回",
        "仅支付两项合格交付物，共 " + x.paid + " 分" + r,
        "退款",
        "Scale",
        3,
        "good",
      );
    if (x.status === "已结清")
      frame(
        x.title + " · " + x.paid + " 分",
        "交付内容符合委托，托管款已结清" + r,
        "结算",
        "BadgeCheck",
        2,
        "good",
      );
  }
  const last = steps.at(-1);
  frame(
    last.paid ? "委托完成 · 实付 " + last.paid + " 分" : "未完成 · 已全额退回",
    last.paid
      ? "预算剩余 " +
          (p.budget - last.paid) +
          " 分。" +
          (steps.length > 2 && p.s < 2
            ? "原单已退款，改订成功。"
            : last.refund
              ? "仅交付已付款部分。"
              : "已生成交付凭证。")
      : p.replace
        ? "没有预算与余额内的合格替代方案。"
        : "未授权自动改订。",
    "完成",
    "CircleCheck",
    0,
    "good",
  );
  return out;
}
async function api(url, data) {
  const r = await fetch(
    "/api/v2/" + url,
    data
      ? {
          method: "POST",
          headers: { "X-Pact": "1", "Content-Type": "application/json" },
          body: JSON.stringify(data),
        }
      : {},
  );
  if (!r.ok) {
    let body = await r.json().catch(() => ({}));
    throw Error(typeof body.detail === "string" ? body.detail : "请求失败，请检查参数或本地服务。");
  }
  return r.json();
}
const read = () => JSON.parse(localStorage.getItem(cache) || "[]");
let tick,
  seq = 0,
  requery;
const app = Vue.createApp({
  data: () => ({
    local,
    market,
    tabs: [
      ["任务中枢", "LayoutDashboard"],
      ["交易记录", "History"],
      ["服务市场", "Store"],
      ["链上审计", "ShieldCheck"],
    ],
    nodes: [
      ["规划", "BrainCircuit", "小契解析目标、预算和偏好。所有条件以授权面板为准。"],
      ["协商", "MessagesSquare", "服务商按不同让价策略响应采购方的逐轮出价。"],
      ["托管", "LockKeyhole", "本地版的合约锁定积分，直到验收或退款。"],
      ["仲裁", "Scale", "核对模拟交付凭据，对第三项争议单独冻结并处理。"],
    ],
    state: { records: [], mode: local ? "loading" : "sandbox", totals: blank() },
    modal: "",
    page: 0,
    text: "",
    note: "",
    who: 0,
    cat: 0,
    skip: [],
    search: "",
    filter: "",
    busy: false,
    error: "",
    auditText: "",
    llm: false,
    p: defaultPlan(0),
    plan: null,
    job: null,
    frames: [],
    pos: 0,
    playing: false,
    speed: 1,
    key: "",
  }),
  computed: {
    network() {
      return {
        evm: "本地 EVM",
        besu: "Besu 联盟链",
        sandbox: "浏览器沙盒",
        sql: "SQL 对照",
        loading: "连接中",
      }[this.state.mode];
    },
    modes() {
      return [
        ["normal", "正常交付"],
        ["fault", market[this.p.s].fault + (this.p.s > 1 ? " · 逾期" : "")],
        ...(this.p.s > 1 ? [["repair", "异常后补正"]] : []),
      ];
    },
    records() {
      return this.page === 0
        ? this.state.records.slice(0, 3)
        : this.state.records.filter(
            (x) =>
              (!this.filter || x.status === this.filter) &&
              (this.subject(x.params) + x.key).toLowerCase().includes(this.search.toLowerCase()),
          );
    },
    winner() {
      return this.plan?.ranked[0];
    },
    block() {
      if (!Number.isInteger(this.p.budget) || this.p.budget < 1 || this.p.budget > 10000)
        return "预算请输入 1 到 10000 的整数";
      if (!this.plan) return "正在请求报价…";
      if (this.winner == null) return "没有符合条件的服务商，已拦截本次交易。";
      if (this.plan.bids[this.winner].price > this.state.totals.available)
        return "可用积分不足，无法托管。";
      return "";
    },
    summary() {
      const m = market[this.p.s],
        a = this.plan?.bids[this.winner],
        b = this.plan?.bids[this.plan?.ranked[1]];
      if (!a) return "";
      return (
        m.goods[a.i][0] +
        "在合格服务商中报价最低，比初始报价节省 " +
        (a.rounds[0].ask - a.price) +
        " 分。" +
        (this.p.replace
          ? b && b.price <= this.state.totals.available
            ? "允许改订至 " + m.goods[b.i][0] + "，最多 " + b.price + " 分。"
            : "无可用替代，仅退款。"
          : "")
      );
    },
    cur() {
      return this.frames[this.pos];
    },
    ended() {
      return this.pos === this.frames.length - 1;
    },
    last() {
      return this.job.steps.at(-1);
    },
    players() {
      return [
        ["小契", "BrainCircuit"],
        [this.itemName(this.cur.seller), "Store"],
        ["托管合约", "LockKeyhole"],
        ["仲裁员", "Scale"],
      ];
    },
  },
  watch: {
    p: {
      deep: true,
      handler() {
        if (this.modal === "plan" && !this.busy) this.refresh();
      },
    },
  },
  async mounted() {
    constellation(document.querySelector("#globe"), () => null);
    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape") this.close();
    });
    window.addEventListener("storage", () => {
      if (!local) this.load();
    });
    try {
      await this.load();
    } catch (e) {
      this.error = e.message;
    }
  },
  methods: {
    money: (n) => n.toLocaleString("en-US"),
    date: (n) => new Date(n).toLocaleString("zh-CN"),
    toggle: (a, i) => (a.includes(i) ? a.filter((x) => x !== i) : [...a, i]),
    subject(p) {
      return market[p.s].options[p.option] + " · " + market[p.s].name;
    },
    itemName(i) {
      return market[this.job.plan.params.s].goods[i][0];
    },
    checkName(i) {
      let p = this.job.plan.params;
      return p.s === 3
        ? rows(p.option)[i].name
        : p.s === 2
          ? "字幕段 " + (i + 1)
          : market[p.s].goods[this.last.idx][1];
    },
    close() {
      if (!this.busy) {
        this.modal = "";
        this.error = "";
        seq++;
        clearTimeout(requery);
      }
    },
    agent(i) {
      this.who = i;
      this.modal = "agent";
    },
    go(i) {
      if (this.busy) return;
      this.close();
      this.stop();
      this.job = null;
      this.page = i;
      this.auditText = "";
      this.search = this.filter = "";
      scrollTo(0, 0);
      this.load().catch((e) => (this.error = e.message));
    },
    async load() {
      if (local) {
        this.state = await api("state");
        return;
      }
      let jobs = read(),
        records = jobs.map((j) => ({
          key: j.key,
          params: j.plan.params,
          at: j.at,
          paid: j.steps.at(-1).paid,
          status: j.steps.at(-1).status,
        })),
        released = records.reduce((v, r) => v + r.paid, 0);
      this.state = {
        mode: "sandbox",
        records,
        totals: { available: 10000 - released, escrow: 0, released },
        count: jobs.reduce((v, r) => v + r.steps.length, 0),
      };
    },
    change(i) {
      this.p = defaultPlan(i);
      this.note = "";
    },
    pick(i, exclude = []) {
      this.page = 0;
      this.text = market[i].hint;
      this.p = { ...defaultPlan(i), exclude: [...exclude] };
      this.note = "";
      this.modal = "plan";
      this.plan = null;
      this.error = "";
    },
    async parse() {
      if (this.busy) return;
      this.error = "";
      let t = this.text.trim();
      if (!t) {
        this.pick(0);
        return;
      }
      if (this.llm) {
        this.busy = true;
        try {
          let r = await api("interpret", { text: t });
          this.busy = false;
          this.p = r.params;
          this.note = "模型建议，请逐项核对。" + r.note;
          this.modal = "plan";
          this.plan = null;
        } catch (e) {
          this.error = e.message;
        } finally {
          this.busy = false;
        }
        return;
      }
      let s = [
        /京都|东京|大阪|机票|旅行|酒店|旅游|三日游/,
        /耳机|降噪|购物/,
        /字幕|翻译|srt/i,
        /资料|公告|数据|采购/,
      ].findIndex((r) => r.test(t));
      if (/字幕|翻译|srt/i.test(t)) s = 2;
      if (s < 0 || (s === 0 && !/京都|东京|大阪/.test(t))) {
        this.error = "当前支持京都、东京、大阪三日游，耳机选购、字幕翻译与资料采购。请指定一个任务。";
        return;
      }
      let m = market[s],
        p = defaultPlan(s),
        amount =
          t.match(/(?:预算|上限|不超过|最多|限额)\s*[为是约：:¥￥]*\s*(\d+)/) ||
          t.match(/(\d+)\s*(?:元|积分|分以内)/);
      p.option = Math.max(
        0,
        m.options.findIndex((x) => t.includes(x.slice(0, 2))),
      );
      if (amount) p.budget = Number(amount[1]);
      p.tags = m.tags
        .map((x, i) =>
          new RegExp(x, "i").test(t) && !new RegExp("(?:不要|无需|不用|不含|不要求)" + x).test(t) ? i : -1,
        )
        .filter((i) => i >= 0);
      if (/早餐/.test(t) && !/(?:不|无)含?早餐/.test(t) && s === 0 && !p.tags.includes(2)) p.tags.push(2);
      if (s === 2) p.tags = [0, 1, ...(p.tags.includes(2) ? [2] : [])];
      p.mode =
        s > 1 && /补正|补齐/.test(t)
          ? "repair"
          : /无房|超时|退款|换店|过期|漏译|改订/.test(t)
            ? "fault"
            : "normal";
      p.replace =
        s < 2 &&
        p.mode === "fault" &&
        /改订|换店|重订/.test(t) &&
        !/(?:不|禁止|不要)(?:自动)?(?:改订|换店|重订)/.test(t);
      this.note = (amount ? "" : "未识别预算，已填入参考值。") + "仅执行下方列出的约束，其他要求不生效。";
      this.p = p;
      this.plan = null;
      this.modal = "plan";
    },
    refresh() {
      const request = ++seq;
      clearTimeout(requery);
      this.plan = null;
      this.key = uid();
      this.error = "";
      if (!Number.isInteger(this.p.budget) || this.p.budget < 1 || this.p.budget > 10000) return;
      requery = setTimeout(async () => {
        try {
          let q = local ? await api("plan", this.p) : sandboxQuote(this.p);
          if (request === seq) this.plan = q;
        } catch (e) {
          if (request === seq) this.error = e.message;
        }
      }, 140);
    },
    async demo() {
      this.pick(0);
      this.note = "演示将模拟酒店无房、全额退回和自动改订。确认后开始。";
    },
    async run() {
      if (this.block || this.busy) return;
      this.busy = true;
      this.error = "";
      try {
        const command = { key: this.key, params: this.plan.params, proof: this.plan.proof };
        let job;
        if (local) job = await api("run", command);
        else {
          let doIt = () => {
            const a = read();
            job = a.find((j) => j.key === this.key);
            if (!job) {
              job = sandboxRun(this.key, this.plan, 10000 - a.reduce((v, j) => v + j.steps.at(-1).paid, 0));
              localStorage.setItem(cache, JSON.stringify([job, ...a]));
            }
          };
          if (navigator.locks) await navigator.locks.request(cache, doIt);
          else doIt();
        }
        this.modal = "";
        this.start(job);
        await this.load();
      } catch (e) {
        this.error = e.message;
      } finally {
        this.busy = false;
      }
    },
    async replay(key) {
      try {
        const a = local ? await api("history/" + key) : read().find((x) => x.key === key);
        if (!a) throw Error("记录不存在");
        this.start(a);
      } catch (e) {
        this.error = e.message;
      }
    },
    start(j) {
      this.stop();
      this.job = j;
      this.frames = playback(j);
      this.page = 0;
      this.pos = 0;
      scrollTo(0, 0);
      this.play();
      this.$nextTick(() => {
        const el = document.querySelector("#live");
        if (el && !el.dataset.ready) {
          el.dataset.ready = "1";
          constellation(el, () => this.cur);
        }
      });
    },
    seek(i) {
      this.stop();
      this.pos = Math.min(this.frames.length - 1, Math.max(0, i));
      this.follow();
    },
    follow() {
      this.$nextTick(() => {
        let el = this.$refs.feed;
        if (el) el.scrollTop = el.scrollHeight;
      });
    },
    stop() {
      clearTimeout(tick);
      this.playing = false;
    },
    play() {
      if (this.playing) {
        this.stop();
        return;
      }
      if (this.ended) this.pos = 0;
      this.playing = true;
      this.follow();
      const advance = () => {
        if (!this.playing) return;
        this.pos++;
        this.follow();
        if (this.ended) this.stop();
        else tick = setTimeout(advance, 1800 / this.speed);
      };
      tick = setTimeout(advance, 1800 / this.speed);
    },
    async audit() {
      this.busy = true;
      this.auditText = "正在核验…";
      try {
        let n = this.state.count;
        if (local) {
          let a = await api("audit");
          if (!a.ok) throw Error();
          n = a.count;
        } else if (!read().every((j) => j.steps.every((x) => x.paid + x.held + x.refund === x.price)))
          throw Error();
        this.auditText = n + " 条事件通过" + (local ? "账本核验" : "金额校验");
      } catch {
        this.auditText = "核验失败，请检查记录";
      } finally {
        this.busy = false;
      }
    },
    save(name, v) {
      let el = document.createElement("a");
      el.href = URL.createObjectURL(new Blob([v], { type: "text/plain;charset=utf-8" }));
      el.download = name;
      el.click();
      setTimeout(() => URL.revokeObjectURL(el.href), 4000);
    },
    download() {
      this.save(this.job.key + ".json", JSON.stringify(this.job, null, 2));
    },
    file() {
      const a = this.job,
        p = a.plan.params,
        x = this.last,
        checks = x.checks.filter((c) => c.ok);
      if (p.s === 2)
        return this.save(
          "双语字幕.srt",
          checks
            .map(
              (c, i) =>
                i +
                1 +
                "\n00:00:0" +
                i * 3 +
                ",000 --> 00:00:0" +
                (i + 1) * 3 +
                ",000\n" +
                c.actual.replace(" / ", "\n") +
                "\n",
            )
            .join("\n"),
        );
      if (p.s === 3)
        return this.save(
          "资料.csv",
          "\ufeff" +
            [
              ["项目", "更正前", "更正后", "来源"],
              ...rows(p.option)
                .slice(0, checks.length)
                .map((r) => [r.name, r.before, r.after, r.url]),
            ]
              .map((r) => r.map((v) => '"' + v.replaceAll('"', '""') + '"').join(","))
              .join("\r\n"),
        );
      this.save(
        "实验凭证.txt",
        [
          "合契 · 模拟交易，无实际效力",
          a.key,
          this.subject(p),
          this.itemName(x.idx),
          market[p.s].goods[x.idx][1],
          x.paid + " 积分",
          p.s === 0 ? "第 1 天 上海出发，入住酒店\n第 2 天 城市游览\n第 3 天 退房返沪" : "模拟订单已收货",
        ].join("\n"),
      );
    },
    reset() {
      if (!local && confirm("清除本浏览器 V2 的全部模拟订单并重置 10000 积分？")) {
        localStorage.removeItem(cache);
        this.go(0);
      }
    },
    async fullscreen() {
      try {
        if (document.fullscreenElement) await document.exitFullscreen();
        else await document.documentElement.requestFullscreen();
        this.close();
      } catch {
        this.error = "当前浏览器不支持全屏，请尝试 F11";
      }
    },
  },
});
app.component("ic", {
  props: { n: String, size: { default: 18 } },
  render() {
    return Vue.h(
      "svg",
      {
        width: this.size,
        height: this.size,
        viewBox: "0 0 24 24",
        fill: "none",
        stroke: "currentColor",
        "stroke-width": 1.8,
        "stroke-linecap": "round",
        "stroke-linejoin": "round",
        "aria-hidden": "true",
      },
      (iconsMap[this.n] || []).map(([k, a]) => Vue.h(k, a)),
    );
  },
});
app.mount("#app");
