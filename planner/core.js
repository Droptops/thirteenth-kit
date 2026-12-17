"use strict";

// Local planning only. A recommendation is never a receipt or a purchase.
(() => {
  const header = "room,students,cap,hold";
  const maxBytes = 64 * 1024;

  function checkSize(count) {
    if (count < 1 || count > 200) {
      throw new Error("Include 1 to 200 classrooms below the header.");
    }
  }

  function validate(rows) {
    if (!Array.isArray(rows)) throw new Error("Expected a list of classrooms.");
    checkSize(rows.length);
    const codes = new Set();
    for (let i = 0; i < rows.length; i++) {
      const {room, students, cap, hold} = rows[i] ?? {};
      const line = "Row " + (i + 2) + ". ";
      if (typeof room !== "string" || !/^[A-Z]{1,3}[0-9]{0,3}$/.test(room)) {
        throw new Error(line + "Use an anonymous code with 1–3 capital letters followed by up to 3 digits.");
      }
      if (codes.has(room)) throw new Error(line + "Each room code must be unique.");
      codes.add(room);
      if (!Number.isInteger(students) || students < 1 || students > 500) {
        throw new Error(line + "Enter a headcount from 1 to 500.");
      }
      if (!Number.isInteger(cap) || cap < 0 || cap > 1_000_000) {
        throw new Error(line + "Enter a cap from 0 to 1000000 whole dollars.");
      }
      if (!Number.isInteger(hold) || hold < 0 || hold > cap) {
        throw new Error(line + "Enter a hold from 0 up to the room's cap in whole dollars.");
      }
    }
  }

  function integer(value, field, row) {
    if (!/^(0|[1-9][0-9]*)$/.test(value)) {
      throw new Error("Row " + row + ". Use a whole number for " + field +
        " without a sign, spaces, currency symbol or leading zeroes.");
    }
    return Number(value);
  }

  function parse(text) {
    if (typeof text !== "string") throw new Error("Choose a UTF-8 CSV file.");
    const bom = text.startsWith("\uFEFF");
    // All accepted content is ASCII except the optional three-byte UTF-8 BOM.
    if (text.length + (bom ? 2 : 0) > maxBytes) {
      throw new Error("Choose a CSV of at most 64 KiB.");
    }
    const lines = text.slice(bom ? 1 : 0).split(/\r\n?|\n/);
    if (lines.at(-1) === "") lines.pop();
    // This CSV dialect only permits alphanumeric cells. Any embedded delimiter,
    // quote or line break is invalid even inside a quoted field.
    const cells = line => line.split(",").map(s => {
      if (s.length >= 2 && s.startsWith('"') && s.endsWith('"')) return s.slice(1, -1);
      return s;
    });
    if (!lines.length || cells(lines[0]).join(",") !== header) {
      throw new Error("Start the CSV with this exact header — " + header + ".");
    }
    checkSize(lines.length - 1);
    const rows = lines.slice(1).map((line, i) => {
      const row = i + 2;
      const fields = cells(line);
      if (fields.length !== 4) throw new Error("Row " + row + ". Include exactly four fields.");
      return {
        room: fields[0],
        students: integer(fields[1], "students", row),
        cap: integer(fields[2], "cap", row),
        hold: integer(fields[3], "hold", row),
      };
    });
    validate(rows);
    return rows;
  }

  function plan(rows) {
    validate(rows);
    return rows.map(({room, students, cap, hold}) => {
      const available = cap - hold;
      const premium = students * 20;
      const standard = students * 18;
      const base = {room, students, cap, hold, available};
      if (premium <= available) {
        return {...base, status: "ready", item: "premium", total: premium, gap: 0};
      }
      if (standard <= available) {
        return {...base, status: "review", item: "standard", total: standard, gap: 0};
      }
      return {...base, status: "short", item: null, total: 0, gap: standard - available};
    });
  }

  const planner = Object.freeze({parse, plan});
  if (typeof module === "object" && module.exports) module.exports = planner;
  else window.KitPlanner = planner;
})();
