const key = "pactlab-scenes-v1",
  wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const defaults = [3000, 500, 99, 100].map((budget, s) => ({
  s,
  budget,
  target: [0, -1, 18, -1][s],
  floor: 84,
  date: "2027-03-18",
  tags: needs[s].slice(0, s===0?3:2),
}));
const app = Vue.createApp({
  data: () => ({
    scenes,
    marks,
    needs,
    catalog,
    local: PACT_LOCAL,
    mode: PACT_LOCAL ? "连接本地服务中" : "浏览器沙盒",
    ready: false,
    s: 0,
    params: defaults,
    search: "",
    sort: false,
    compare: false,
    orders: [],
    drawer: false,
    detail: null,
    selected: "",
    busy: false,
    shown: 0,
    flow: ["manual","manual","manual","manual"],
    err: "",
  }),
  computed: {
    p() {
      return this.params[this.s];
    },
    q() {
      return quote(this.p);
    },
    x() {
      return this.q.x;
    },
    pool() {
      return catalog.filter((a) => a.city === this.x.city && a.s === 0);
    },
    listing() {
      let v = catalog.filter(
        (a) => a.s === 1 && (a.name + a.store).toLowerCase().includes(this.search.toLowerCase()),
      );
      return this.sort ? v.sort((a, b) => a.price - b.price) : v;
    },
    endDate() {
      return this.p.date ? new Date(Date.parse(this.p.date) + 172800000).toISOString().slice(0, 10) : "";
    },
    held() {
      return this.orders.reduce((v, a) => v + a.held, 0);
    },
    heldCount() {
      return this.orders.filter((a) => a.held).length;
    },
    available() {
      return this.orders.reduce((v, a) => v - a.held - a.paid, 10000);
    },
    order() {
      return this.orders.find((a) => a.id === this.selected);
    },
    y() {
      return catalog[this.order.item];
    },
    disputed() {
      return this.order.status === "争议中";
    },
    explain() {
      let o = this.order;
      if (this.disputed || (o.refund && o.s > 1))
        return (
          (o.s === 2
            ? "第三段字幕为空。"
            : "第三条金额应为 " +
              this.y.rows[2].after +
              " 元，交付的是更正前的 " +
              this.y.rows[2].before +
              " 元。") +
          "前两项已付款，" +
          (this.disputed ? "第三项单独冻结，等待补正。" : "第三项已退款。")
        );
      if (o.refund)
        return o.s ? "商家逾期未发货，全款退回。" : "酒店无法确认，组合订单尚未出票，已全额退回。";
      return o.paid
        ? "已按约交付，托管金额已全部支付。"
        : [
            "机票、酒店和体验组合预订，全部确认后统一付款。",
            "商家需在约定时间内发货，逾期自动退还全部托管款。",
            "字幕按段计费。缺失段单独冻结，其余正常支付。",
            "按历史更正公告逐项核对，金额过期的记录单独冻结。",
          ][o.s];
    },
  },
  watch: {
    p: {
      deep: true,
      handler() {
        this.shown = 0;
        this.err = "";
      },
    },
  },
  async mounted() {
    try {
      if (this.local) await this.sync();
      else {
        this.reload();
        window.addEventListener("storage", () => this.reload());
      }
      this.ready = true;
    } catch (e) {
      this.err = e.message;
    }
    window.addEventListener("keydown", (e) => {
      if (e.key === "Escape") this.close();
    });
  },
  methods: {
    quote,
    money: (n) => Number(n).toLocaleString("en-US"),
    reload() {
      this.orders = JSON.parse(localStorage.getItem(key) || "[]");
    },
    go(i) {
      this.s = i;
      this.compare = false;
      this.shown = 0;
      this.err = "";
      scrollTo(0, 0);
    },
    toggle(t) {
      this.p.tags = this.p.tags.includes(t) ? this.p.tags.filter((v) => v !== t) : [...this.p.tags, t];
    },
    reason(a) {
      return !this.p.tags.every((t) => a.tags.includes(t))
        ? "条件不符"
        : a.price > this.p.budget
          ? "超过预算"
          : a.id === this.x.id
            ? "入选"
            : "价格更高";
    },
    close() {
      if (this.busy) return;
      this.drawer = false;
      this.detail = null;
      this.selected = "";
    },
    async sync(body) {
      const res = await fetch(
        "/api/scenes",
        body
          ? {
              method: "POST",
              headers: { "Content-Type": "application/json", "X-Pact": "1" },
              body: JSON.stringify(body),
            }
          : {},
      );
      const data = await res.json();
      if (!res.ok) throw Error(typeof data.detail === "string" ? data.detail : "请检查授权条件");
      this.orders = data.orders;
      this.mode = data.mode;
    },
    async start() {
      if (this.busy) return;
      this.err = "";
      this.shown = 0;
      const p = this.p;
      if (!Number.isInteger(p.budget) || p.budget < 1 || p.budget > 10000) {
        this.err = "预算请填 1 至 10000 的整数";
        return;
      }
      if (!p.s && (!p.date || p.date < "2026-01-01" || p.date > "2099-12-28")) {
        this.err = "请选择有效出发日期";
        return;
      }
      this.busy = true;
      try {
        for (const l of this.q.log) {
          await wait(470);
          this.shown++;
        }
        await wait(420);
        if (this.q.error) throw Error(this.q.error);
        if (this.q.price > this.available) throw Error("可用积分不足，无法托管");
        const id = "HQ-" + crypto.randomUUID().slice(0, 8).toUpperCase();
        await this.submit({ action: "open", id, params: p });
        this.selected = id;
        this.drawer = true;
        const mode = this.flow[this.s];
        if(mode !== "manual") {
          await wait(1250);
          await this.submit({action:mode==="ok"?"accept":"issue",id});
          if(this.order.status==="争议中"){
            await wait(1900);
            await this.submit({action:mode==="repair"?"fix":"refund",id});
          }
        }
      } catch (e) {
        this.err = e.message;
      } finally {
        this.busy = false;
      }
    },
    async act(action) {
      this.busy = true;
      this.err = "";
      try {
        await this.submit({ action, id: this.selected });
      } catch (e) {
        this.err = e.message;
      } finally {
        this.busy = false;
      }
    },
    async submit(cmd) {
      if (this.local) return this.sync(cmd);
      const apply = () => {
        this.reload();
        const { action, id, params } = cmd;
        let list;
        if (action === "open") {
          const { price, x, error } = quote(params);
          if (error || price > this.available) throw Error(error || "余额不足");
          list = [
            {
              id,
              s: this.s,
              params: JSON.parse(JSON.stringify(params)),
              price,
              item: x.id,
              at: Date.now(),
              status: "待交付",
              held: price,
              paid: 0,
              refund: 0,
              events: [{ title: "授权并托管 " + price + " 分" }],
            },
            ...this.orders,
          ];
        } else {
          const o = step(this.order, action);
          o.events = [
            ...o.events,
            {
              title: {
                accept: "验收付款",
                issue: o.s < 2 ? "未履约，全额退款" : "两项结清，冻结第三项",
                fix: "已补正并结清",
                refund: "超时部分退款",
              }[action],
            },
          ];
          list = this.orders.map((a) => (a.id === id ? o : a));
        }
        localStorage.setItem(key, JSON.stringify(list));
        this.orders = list;
      };
      if (navigator.locks) await navigator.locks.request(key, apply);
      else apply();
    },
    save(name, text) {
      let a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
      a.download = name;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 3000);
    },
    delivery() {
      const y = this.y,
        o = this.order,
        n = o.paid === o.price ? 3 : 2;
      if (o.s === 2)
        return this.save(
          o.id + ".srt",
          y.lines
            .slice(0, n)
            .map(
              ([a, b], i) =>
                i +
                1 +
                "\n00:00:0" +
                i * 3 +
                ",000 --> 00:00:0" +
                (i + 1) * 3 +
                ",000\n" +
                a +
                "\n" +
                b +
                "\n",
            )
            .join("\n"),
        );
      if (o.s === 3) {
        const keys = ["id", "name", "after", "url"];
        if (y.tags.includes("新旧对照")) keys.push("before");
        if (y.tags.includes("附日期")) keys.push("date");
        return this.save(
          o.id + ".csv",
          "\ufeff" +
            [keys, ...y.rows.slice(0, n).map((r) => keys.map((k) => r[k]))]
              .map((row) => row.map((v) => '"' + v.replaceAll('"', '""') + '"').join(","))
              .join("\r\n"),
        );
      }
      this.save(
        o.id + ".txt",
        [
          "合契实验凭证 · 无实际效力",
          o.id,
          y.name,
          o.price + " 积分",
          o.s ? y.store : o.params.date + " 出发",
          ...(y.parts || []).map((a) => a.slice(1).join(" · ")),
        ].join("\n"),
      );
    },
  },
});
app.component("ic", {
  props: { n: String, size: { default: 19 } },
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
      (icons[this.n] || []).map(([k, a]) => Vue.h(k, a)),
    );
  },
});
app.component("bot", {
  props: { seller: Boolean },
  template: '<div class="bot" :class="{seller}"><i></i></div>',
});
app.mount("#app");
