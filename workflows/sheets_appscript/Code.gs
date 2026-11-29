/**
 * Antigravity CRSI + SIM Master Ledger Apps Script Helper.
 * Safe, non-destructive helper for formatting SIM_Ledger and computing Score_Delta.
 */

const SIM_SHEET_NAME = "SIM_Master_Ledger";

function onOpen() {
  SpreadsheetApp.getUi()
    .createMenu("Antigravity CRSI")
    .addItem("Compute Missing Score Deltas", "computeMissingDeltas")
    .addItem("Format Verdict Colors", "formatVerdictColors")
    .addItem("Show SIM Summary", "summarizeSimStats")
    .addToUi();
}

function getTargetSheet_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  return ss.getSheetByName(SIM_SHEET_NAME) || ss.getSheets()[0];
}

function computeMissingDeltas() {
  const sheet = getTargetSheet_();
  const lastRow = sheet.getLastRow();
  if (lastRow < 2) return 0;

  // Columns: K=11 (Baseline), L=12 (Candidate), M=13 (Score_Delta)
  const values = sheet.getRange(2, 11, lastRow - 1, 3).getValues();
  let updated = 0;
  for (let i = 0; i < values.length; i++) {
    const base = values[i][0];
    const cand = values[i][1];
    const delta = values[i][2];
    if (typeof base === "number" && typeof cand === "number" && delta === "") {
      sheet.getRange(i + 2, 13).setValue(Number((cand - base).toFixed(4)));
      updated++;
    }
  }
  return updated;
}

function formatVerdictColors() {
  const sheet = getTargetSheet_();
  const lastRow = sheet.getLastRow();
  if (lastRow < 2) return;

  // Column N=14 (Verdict)
  const range = sheet.getRange(2, 14, lastRow - 1, 1);
  const verdicts = range.getValues();
  const colors = verdicts.map(([v]) => {
    if (v === "Accepted") return ["#d9ead3"];
    if (v === "Rejected") return ["#f4cccc"];
    if (v === "Baseline") return ["#cfe2f3"];
    return ["#ffffff"];
  });
  range.setBackgrounds(colors);
}

function summarizeSimStats() {
  const sheet = getTargetSheet_();
  const lastRow = sheet.getLastRow();
  const counts = { Accepted: 0, Rejected: 0, Baseline: 0 };
  if (lastRow >= 2) {
    const verdicts = sheet.getRange(2, 14, lastRow - 1, 1).getValues();
    verdicts.forEach(([v]) => {
      if (counts[v] !== undefined) counts[v]++;
    });
  }
  const msg = `Total: ${Math.max(0, lastRow - 1)} | Accepted: ${counts.Accepted} | Rejected: ${counts.Rejected} | Baseline: ${counts.Baseline}`;
  SpreadsheetApp.getUi().alert("CRSI SIM Summary", msg, SpreadsheetApp.getUi().ButtonSet.OK);
  return msg;
}
