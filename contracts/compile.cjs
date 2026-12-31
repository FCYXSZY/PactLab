const fs = require("fs"),
  solc = require("solc");
process.chdir(__dirname);
const input = {
  language: "Solidity",
  sources: { "Trade.sol": { content: fs.readFileSync("Trade.sol", "utf8") } },
  settings: {
    optimizer: { enabled: true, runs: 200 },
    evmVersion: "london",
    outputSelection: { "*": { "*": ["abi", "evm.bytecode.object"] } },
  },
};
const result = JSON.parse(solc.compile(JSON.stringify(input)));
if (result.errors) console.log(result.errors);
const c = result.contracts["Trade.sol"].Trade;
fs.writeFileSync(
  "Trade.json",
  JSON.stringify({ compiler: solc.version(), abi: c.abi, bytecode: "0x" + c.evm.bytecode.object }, null, 2),
);
