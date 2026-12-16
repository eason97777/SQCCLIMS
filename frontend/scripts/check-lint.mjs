// Count existing errors once each. Changing the file, rule, or flagged source
// line creates a new finding. Do not disable rules in the regular lint command.
import { readFile } from "node:fs/promises";
import { relative, sep } from "node:path";
import { ESLint } from "eslint";

const baseline = JSON.parse(await readFile(new URL("../lint-baseline.json", import.meta.url), "utf8"));
const reports = await new ESLint().lintFiles(["."]);
let known = 0;
let added = 0;
for (const report of reports) {
  const file = relative(process.cwd(), report.filePath).split(sep).join("/");
  const lines = report.source?.split(/\r?\n/) ?? [];
  for (const issue of report.messages) {
    if (issue.severity !== 2) continue;
    const line = lines[issue.line - 1]?.trim() ?? "";
    const key = [file, issue.ruleId, line].join(" | ");
    const match = baseline.indexOf(key);
    if (!issue.fatal && match !== -1) {
      baseline.splice(match, 1);
      known++;
    } else {
      console.error(`${file}:${issue.line} ${issue.ruleId} ${issue.message}`);
      added++;
    }
  }
}
console.log(`ESLint: ${known} known errors, ${added} new errors.`);
if (baseline.length) console.log("Retire resolved baseline entries:", baseline);
if (added) process.exitCode = 1;
