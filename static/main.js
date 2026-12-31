const { createApp, h } = Vue;
const defaults = () => ({
  case: "P101",
  purpose: "会前调研",
  version: "latest",
  model: "local",
  budget: 100,
  cap: 20,
  rule: 1,
  scenario: "stale",
  due: 6,
});
const initial = () => ({
  sub: 0,
  appeal: false,
  reason: "",
  role: "买方",
  client: "Agent B",
  authorized: false,
  withdraw: "",
  chance: 90,
  estimate: null,
  pool: false,
  peers: [],
});
const uid = () => crypto.randomUUID();
async function call(path, body) {
  const res = await fetch(
    "/api/" + path,
    body
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Pact": "1" },
          body: JSON.stringify(body),
        }
      : {},
  );
  if (!res.ok) {
    const msg = (await res.json().catch(() => ({}))).detail;
    throw Error(
      typeof msg === "string"
        ? msg
        : res.status === 422
          ? "参数无效，请检查数字范围和必填项"
          : "请求失败，请刷新状态并检查服务日志",
    );
  }
  return res.json();
}
let timer;
const app = createApp({
  data: () => ({
    nav: [
      ["交易概览", "LayoutDashboard"],
      ["新建委托", "CirclePlus", "为买方智能体设置任务、版本与预算。"],
      ["订单管理", "ScrollText", "追踪从托管、交付到逐项结算的全过程。"],
      ["争议仲裁", "Scale", "查证交付、接受申辩，或由约定的复核人裁决。"],
      ["联合核验", "Network", "共同购买事实核验服务，每笔订单独立判断。"],
      ["账本审计", "Boxes", "核对签名、凭证摘要与积分变动。"],
      ["实验分析", "FlaskConical", "使用随项目提供的实测记录和可重复的模拟结果。"],
    ],
    scenes: { stale: "交付原公告值", clean: "依约交付", conflict: "证据冲突", missing: "逾期未交付" },
    fields: [
      ["available", "可用余额", "Wallet"],
      ["escrow", "托管中", "LockKeyhole"],
      ["released", "累计付款", "BadgeCheck"],
      ["fees", "核验支出", "FileSearch"],
    ],
    form: defaults(),
    offer: null,
    data: { orders: [], totals: {}, events: [] },
    tab: 0,
    ready: false,
    menu: false,
    guide: false,
    cases: [],
    search: "",
    page: 1,
    active: "",
    busy: "",
    message: "",
    verified: "",
    results: {},
    scale: 100,
    count: 34,
    base: 600,
    unit: 2,
    cap: 20,
    ...initial(),
  }),
  computed: {
    chainName() {
      return { evm: "本地 EVM", besu: "Besu · QBFT", sql: "签名数据库" }[this.data.mode];
    },
    pending() {
      return this.data.orders.filter(this.dispute);
    },
    list() {
      let v = this.tab == 3 ? this.pending : this.data.orders;
      if (!this.tab) return v.slice(0, 5);
      return v.filter((x) => (x.id + x.source.name).toLowerCase().includes(this.search.toLowerCase()));
    },
    current() {
      return this.data.orders.find((x) => x.id === this.active);
    },
    history() {
      return this.data.events.filter((x) => x.id === this.active);
    },
    src() {
      return this.cases.find((x) => x.id === this.form.case);
    },
    maxfee() {
      return Math.ceil(600 / this.count) + 2;
    },
    remaining() {
      return Math.max(1, this.current.limit - this.current.hour);
    },
    linked() {
      return this.pending.filter(
        (s) =>
          s.id !== this.active &&
          s.source.id === this.current.source.id &&
          !s.report &&
          s.status === "争议中",
      );
    },
    reports() {
      let m = new Map();
      this.data.orders.filter((x) => x.report).forEach((o) => m.set(o.report.id, o));
      return [...m.values()];
    },
    usable() {
      return this.reports.find((o) => !o.revoked && o.source.id === this.current.source.id);
    },
    sim() {
      let n = this.count,
        b = this.base,
        u = this.unit,
        c = this.cap;
      if (
        ![b, u, c].every((x) => Number.isSafeInteger(x) && x >= 0 && x <= 10000000) ||
        !(n >= 1 && n <= 100)
      )
        return { max: "—", total: "—", note: "请填写 0 至 10000000 内的整数" };
      const m = Math.ceil(b / n) + u,
        r = b % n;
      return {
        max: m,
        ok: m <= c,
        total: b + n * u,
        note:
          m <= c
            ? "费用满足授权。成交前还要检查范围、期限和余额。"
            : "超出限额，停止合购，不向其他订单转嫁差额。",
        dist: r
          ? r + " 单支付 " + m + " 积分，" + (n - r) + " 单支付 " + (m - 1) + " 积分。"
          : n + " 单各支付 " + m + " 积分。",
      };
    },
  },
  watch: {
    form: {
      deep: true,
      handler() {
        this.offer = null;
      },
    },
    search() {
      this.page = 1;
    },
    count() {
      this.estimate = null;
    },
    chance() {
      this.estimate = null;
    },
    peers: {
      deep: true,
      handler() {
        this.estimate = null;
      },
    },
  },
  methods: {
    num: (x) => Number(x || 0).toLocaleString("en-US"),
    dispute: (s) => ["争议中", "待复核"].includes(s.status),
    refs(s) {
      return this.data.orders.filter((o) => o.report?.id === s.report.id);
    },
    reset() {
      this.form = defaults();
    },
    go(i) {
      this.close();
      this.tab = i;
      this.menu = false;
      this.page = 1;
      this.search = "";
      this.offer = null;
      this.count = 34;
      this.base = 600;
      this.unit = 2;
      this.cap = 20;
      window.scrollTo(0, 0);
    },
    show(s) {
      Object.assign(this, initial());
      this.active = s.id;
      this.count = 34;
    },
    close() {
      this.active = "";
      this.guide = false;
      this.menu = false;
    },
    toast(m) {
      clearTimeout(timer);
      this.message = m;
      timer = setTimeout(() => (this.message = ""), 4700);
    },
    async work(msg, fn) {
      if (this.busy) return;
      this.busy = msg;
      this.message = "";
      try {
        await fn();
      } catch (e) {
        this.toast(e.message);
        try {
          await this.fetchData();
        } catch {}
      } finally {
        this.busy = "";
      }
    },
    async fetchData() {
      this.data = await call("state");
      this.verified = "";
      if (this.data.pending) this.toast("交易待恢复，请重启应用");
    },
    refresh() {
      return this.work("读取实验记录", async () => {
        await this.fetchData();
        this.cases = await call("cases");
        this.results = await call("results");
        this.ready = true;
      });
    },
    quote() {
      this.work("智能体正在比较报价", async () => {
        this.offer = await call("quote", this.form);
      });
    },
    async run(m) {
      const a = await call("command", { op: "open", mandate: m, token: uid() });
      if (m.scenario != "missing") await call("command", { op: "deliver", order: a.order.id, token: uid() });
      await this.fetchData();
      this.go(2);
      this.show(a.order);
    },
    demo() {
      this.work("代理正在询价、托管并验收", () => this.run(defaults()));
    },
    buy() {
      this.work("正在核对授权与交付", () => this.run(this.form));
    },
    act(op, args = {}) {
      this.work("确认交易状态", async () => {
        let a = await call("command", { op, order: this.active, ...args, token: uid() });
        await this.fetchData();
        this.show(a.order);
        this.toast(a.title);
      });
    },
    preview() {
      this.work("计算分摊", async () => {
        this.estimate = await call("preview", {
          order: this.active,
          op: "verify",
          method: "pool",
          peers: this.peers,
          count: this.count,
          chance: this.chance,
          token: uid(),
        });
      });
    },
    audit() {
      this.work("复算账本并核对签名", async () => {
        let v = await call("verify");
        this.verified =
          v.count +
          " 条签名与摘要校验通过" +
          (v.chain ? "，链上余额与订单索引一致。" : "。当前为数据库对照组。");
      });
    },
  },
  mounted() {
    this.refresh();
    window.addEventListener("keydown", (e) => {
      if (e.key == "Escape") this.close();
    });
  },
});
app.component("ic", {
  props: { n: String, size: { default: 19 } },
  render() {
    return h(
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
      (icons[this.n] || []).map(([k, a]) => h(k, a)),
    );
  },
});
app.component("receipt", {
  props: ["e"],
  template:
    '<div class="break rc"><p>操作方　{{["买方","卖方","复核人","核验方"][e.role]}}　·　Gas {{e.gas}}　·　确认 {{e.ms}} ms</p><b>交易标识</b><code>{{e.tx}}</code><b>证据摘要</b><code>{{e.proof}}</code><b>区块哈希</b><code>{{e.blockHash||"数据库模式"}}</code></div>',
});
app.mount("#app");
