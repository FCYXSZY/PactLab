# 合契 PactLab V2 · 智能体交易中枢

基于区块链的 AI Agent 自主交易与争议仲裁系统设计与实现 · 本科毕业设计原型

V2 从个人助理进入交易流程。三个独立服务商进程参与竞价，用户确认后执行实验积分托管、分项核验、退款和限额内改订。核心问题是代理如何在一次授权下处理交易失败。**仅供单机研究和演示，不连接真实交易平台。**

## V2 快速开始

- 推荐 Python 3.12。Windows 运行 `start.cmd`，Linux/macOS 运行 `sh run.sh`。也可以在虚拟环境执行 `python -m pip install -r requirements.txt` 和 `python app.py`。
- 打开 [交易中枢](http://127.0.0.1:8765/v2/) 选择「演示违约改订」，查看合格报价与授权上限，确认后可以暂停或重放。只打开 HTML 文件无法连接后端。
- 每次演示前先关闭旧服务。Windows 可运行 `demo_v2.cmd` 创建独立场次，其余系统通过环境变量 `PACT_HOME` 指定新的空目录。原场次的文件不会被清除。
- [演示脚本、协议与实验边界](docs/V2.md) · [经典工作台](http://127.0.0.1:8765/) · [V1 场景](http://127.0.0.1:8765/scenes/)
- 运行全部测试使用 `python -m unittest discover -s tests -v`。体验版封面由图像模型生成，粒子动画由 Canvas 在本地绘制。三套界面账本独立。

## V1 工作台说明

面向标讯数据采购。单机、单操作员、四类签名账号。卖方、核验方为程序化角色，复核人由操作者切换。仅使用实验积分，请勿导入真实账户或对外开放服务。交易所用的供应商、报价、用户和场景均为虚构，不代表实际机构有交付过失。

## 运行

- 完整软件资料包在 Windows x64 下解压至短路径，保留 Win64 和 PactLab 两个同级目录，双击上一级的启动系统.cmd 后访问工作台根路径。默认只监听 http://127.0.0.1:8765 。首次启动需要解压完整目录，浏览器无响应时看控制台日志。按 Ctrl+C 停止。Win64 为配套的便携环境，非签名安装器，未经原生 Windows 试跑。
- 独立源码可用 Python 3.12 的虚拟环境。Windows 可运行 start.cmd，Linux/macOS 可用 sh run.sh。首次联网安装 PyPI 依赖。也可依次执行 python -m venv .venv、激活虚拟环境、python -m pip install -r requirements.txt、python app.py。服务器不需要 Node。启动时加 --no-browser 可关闭自动打开浏览器。
- 默认使用 Vue 3.5.22、FastAPI、SQLite 与 PyEVM，使用编译好的 Solidity 合约，所有前端资源均在 static。API 交互文档 /docs 的 Swagger UI 资源需要网络，离线请读 docs/openapi.json。数据和链密钥写入 runtime，请勿上传该目录。演示新数据可以设置环境变量 PACT_HOME 指向新空目录，勿同时运行两个进程写同一数据库。
- 首次运行从 10,000 实验积分起步。需要清洁环境时先停止程序，备份整个 runtime 后更换数据目录。外置链或 PostgreSQL 模式请同时保留链、凭据与数据库，不能只换一项。

## 验收路径

1. 点击交易概览的运行示例订单。授权上限 100，60 只含原版本，90 支持更正后版本。自动交付后，日期、包号两项各付 30，金额漏更按争议保留 30。此处将视频的三份资料具体化为一笔标讯的三个可验收字段。
2. 用免费查证并推进到期，预期退款 30，余额 9,940。或在查证前选择卖方补正，预期总付款 90。另建案例选择证据冲突，可分别申辩，再切换为复核人，写明依据后付款或退款。
3. 未核验的争议单可选择联合核验。总数设 33 再计算，最高 21，高于 20。改 34，最高 20，合计 668。确认后支付核验费。未选的参与方是模拟账户，Z-peer 不调用链，不从本账户扣款。勾选实际同源待核验单时会逐单校验和入账，确认按钮给出本地总费用。模拟方只用于展示门槛。优先免费查证，只有附件分散、需要另购核验时再模拟合购。
4. 用同一项目新建第二单，复用现有报告。在授权与证据中撤回报告，未结项暂停，已结清的登记复查。观察报告索引。更换客户端要同意接续，不能修改协议版本。v1 补正期 8 小时，v2 为 12 小时。所有时间按订单独立推进。
5. 在账本审计中核对余额并导出 JSON。可执行 python verify_export.py pact-events.json 离线复核事件签名、顺序与双签条款。需另行比对可信账户列表和末端摘要。导出的地址列表本身不能用作身份信任根，文件不公开分享。
6. 新建委托，选择历史快照可买 60 积分旧版。更正后版本预算降到 75 应放弃。选择逾期未交付，推进到期全额退款。免费证据缺失且卖家未改时先暂停。新订单选择大模型工具调用前先读下文。

## 独立接入

GET /.well-known/agent-card.json 是实验协议清单。GET /api/cases、GET /api/state 查询；POST /api/quote 预览；POST /api/command 写入；POST /api/preview 估算分摊。请求携带 X-Pact: 1 和 application/json。示例见 samples/open.json、client.py、docs/command.schema.json。启动服务后，另开终端执行 python client.py，将实际创建一单、切换客户端、免费核验并超时退款。操作编号必须唯一，相同请求重试返回首次回执，编号复用但输入不同返回 409。

## 模型接入

默认离线规则直接选择符合版本、期限、余额和上限的最低价报价。可设置 PACT_LLM_URL 为本机 OpenAI 兼容的完整 chat/completions 地址，PACT_MODEL 为模型别名，必要时通过 PACT_LLM_KEY 传入令牌。模型只收到预算及已筛选报价的序号、费用和交期。程序二次校验，工具调用出错时拒绝执行。模型与密钥不随包分发。
本次实测使用 llama.cpp b6356 和 Qwen2.5-0.5B-Instruct-Q4_K_M，模型来自 https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF 。模型服务示例命令如下。另一个终端设置 PACT_MODEL=qwen2.5:0.5b，启动应用，选择大模型工具调用。可单独执行 python model_check.py。
```sh
llama-server -m qwen2.5-0.5b-instruct-q4_k_m.gguf --jinja -c 2048 --port 11434 -t 4 --host 127.0.0.1 -a qwen2.5:0.5b
```

## QBFT 与数据库

- 参考环境为 Linux x64、JDK 21、Besu 25.5.0。安装 Java 后，将环境变量 BESU_BIN 设为下载解压后的 bin/besu 绝对路径。发行包位于 https://github.com/hyperledger/besu/releases/tag/25.5.0 。先执行 python network.py，等待 QBFT ready，保持该终端开启。在另一终端中设 PACT_MODE=besu 再运行 python app.py。每次生成 4 个验证者及 4 个实验角色，首次生成后复用。节点 RPC 在 127.0.0.1 的 8551–8554，P2P 为 30311–30314，chainId 29272。停止时先停应用，再 Ctrl+C 停节点。独立的 python qbft_check.py 会使用全新临时网络，先释放以上端口。
- PACT_MODE=evm 为默认本地单机 EVM，重启时从签名日志重新部署和回放，区块哈希可能变化。PACT_MODE=sql 为纯签名数据库对照，不执行合约。切换时勿共用同一数据库。Besu 通过 RPC 使用持久链。
- PostgreSQL 可在任一模式代替 SQLite。请为项目新建空数据库和受限账户，将 PACT_DSN 设为 host=127.0.0.1 port=5432 dbname=pact user=pact password=自定密码 的实际连接串，以环境变量传递，首次启动程序创建 journal、meta 两张表。表结构和启动迁移见 ledger.py。若本机装有 Docker Compose，可设 DB_SECRET 为随机字母数字串，执行 docker compose up --build，启用 PostgreSQL 与本地 EVM 的组合。此便利配置未实机验证。端到端实测为直接运行进程。
- 合约源码 contracts/Trade.sol，伦敦版本字节码和 ABI 在 Trade.json。重新构建请在项目根目录执行 npm install --no-save solc@0.8.30 和 node contracts/compile.cjs。请用新实验目录测试修改过的合约。
- 进程内集中持有实验签名账号，角色切换不是身份认证。费用、授权及内容真伪在链外判断，合约校验角色、规则版本、操作编号、阶段、核验上限和余额守恒。分摊总表存在链外，链上提交摘要和本地各单费用。没有独立机构的真实资金托管或法定仲裁。

## 复现与归档

```sh
python -m unittest discover -s tests -v
python experiment.py
python benchmark.py
```
脚本会重写对应结果，建议另存一份后复现。更多口径见 docs/实验与边界.md。学校归档资料含运行库，公开仓库仅建议提交 PactLab 内源码、文档与脱敏记录；先复查个人信息、第三方许可及 .gitignore，不提交 runtime。未自动联网发布。
