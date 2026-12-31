const scenes = ["旅行预订", "智能商城", "Agent 协作", "资料采购"],
  marks = ["Plane", "ShoppingBag", "Bot", "BookOpen"],
  needs = [
    ["直飞", "近车站", "含导览"],
    ["主动降噪", "次日达", "七天退换"],
    [],
    ["原文链接", "新旧对照", "附日期"],
  ];
function negotiate(p) {
  let ask = 120,
    offer = Math.min(60, Math.floor(p.budget / 3) * 3),
    chat = [];
  for (let n = 1; n <= 5; n++) {
    chat.push([0, "第 " + n + " 轮报价，三段共 " + offer + " 积分。"]);
    if (offer >= p.floor) {
      chat.push([1, "接受报价 " + offer + " 积分，托管后交付三段双语字幕。"]);
      return { chat, price: offer };
    }
    ask = Math.max(p.floor, ask - 9);
    chat.push([1, "低于接单底价，建议 " + ask + " 积分。"]);
    const next = Math.min(offer + 12, ask, Math.floor(p.budget / 3) * 3);
    if (next === offer) break;
    offer = next;
  }
  chat.push([0, "在授权额度内无法达成一致，停止协商。"]);
  return { chat, price: 0 };
}
function quote(p) {
  const { s, target, tags, budget } = p,
    all = catalog.filter(
      (x) => x.s === s && (target < 0 || (s === 0 ? x.city === catalog[target].city : x.id === target)),
    );
  const good = all.filter((x) => tags.every((t) => x.tags.includes(t))).sort((a, b) => a.price - b.price);
  const x = good[0] || all[0],
    { chat, price } = s === 2 ? negotiate(p) : { chat: [], price: x.price };
  const error = !good.length
    ? "没有符合全部要求的选项，请修改条件。"
    : !price
      ? "双方未达成一致，未扣款。"
      : price > budget
        ? "最低符合报价超出预算 " + (price - budget) + " 积分，已拦截。"
        : "";
  return {
    x,
    chat,
    price,
    error,
    log:
      s === 2
        ? chat.map(([a, m]) => (a ? "译舟" : "小契") + " · " + m)
        : [
            "读取单次授权，上限 " + budget + " 积分",
            "检查 " + all.length + " 个候选，排除 " + (all.length - good.length) + " 个条件不符的选项",
            good.length ? "按总价升序选择 " + x.name + " · " + price + " 积分" : "未匹配到可用方案",
          ],
  };
}
function step(o, action) {
  const s = { ...o },
    v = o.price / 3;
  if (s.status === "待交付") {
    if (action === "accept") Object.assign(s, { paid: s.price, held: 0, status: "已结清" });
    else if (action === "issue" && o.s < 2)
      Object.assign(s, { held: 0, refund: s.price, status: "全额退款" });
    else if (action === "issue") Object.assign(s, { held: v, paid: 2 * v, status: "争议中" });
    else throw Error("订单状态已更新");
  } else if (s.status === "争议中" && ["fix", "refund"].includes(action)) {
    Object.assign(s, {
      held: 0,
      paid: action === "fix" ? s.price : 2 * v,
      refund: action === "fix" ? 0 : v,
      status: action === "fix" ? "已结清" : "部分退款",
    });
  } else throw Error("该订单已处理");
  return s;
}
