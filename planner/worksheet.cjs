"use strict";

// Both comparison arms receive the same validated roster in the same order.
// Only the assisted worksheet adds the two proposed answers.
const {parse, plan} = require("./core.js");

async function readRoster() {
  const chunks = [];
  let size = 0;
  for await (const chunk of process.stdin) {
    size += chunk.length;
    if (size > 65536) throw new Error("Choose a CSV of at most 64 KiB.");
    chunks.push(chunk);
  }
  // Preserve any leading BOM so the shared parser removes exactly one.
  const decoder = new TextDecoder("utf-8", {fatal:true, ignoreBOM:true});
  let text;
  try {
    text = decoder.decode(Buffer.concat(chunks));
  } catch {
    throw new Error("Choose a UTF-8 CSV file.");
  }
  return parse(text);
}

async function main() {
  const mode = process.argv[2];
  if (process.argv.length !== 3 || !["manual", "assisted"].includes(mode)) {
    throw new Error("Usage: node planner/worksheet.cjs manual|assisted < roster.csv");
  }
  const roster = await readRoster();
  const assisted = mode === "assisted";
  const rows = assisted ? plan(roster) : roster;
  const lines = ["room,students,cap,hold" + (assisted ? ",suggested_item,suggested_total" : "")];
  for (const {room, students, cap, hold, item, total} of rows) {
    const cells = [room, students, cap, hold];
    if (assisted) cells.push(item ?? "stop", total);
    lines.push(cells.join(","));
  }
  process.stdout.write(lines.join("\n") + "\n");
}

main().catch(error => {
  process.stderr.write(error.message + "\n");
  process.exitCode = 1;
});
