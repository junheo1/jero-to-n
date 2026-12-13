// Inline the computed CSS of every SVG element as presentation attributes, then drop <style>.
// For SVGs whose CSS uses selectors normalize_svg.py cannot apply (Mermaid: "#id .node rect").
// Usage: node inline_svg_styles.mjs <chrome> in.svg out.svg
// Run with NODE_PATH pointing at the node_modules that holds puppeteer-core.
import { readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(process.env.NODE_PATH ? process.env.NODE_PATH + "/" : import.meta.url);
const puppeteer = require("puppeteer-core");

const [chrome, src, dst] = process.argv.slice(2);
if (!dst) {
  console.error("usage: inline_svg_styles.mjs <chrome> in.svg out.svg");
  process.exit(2);
}
const PROPS = ["fill", "fill-opacity", "stroke", "stroke-width", "stroke-dasharray", "stroke-opacity",
  "opacity", "font-family", "font-size", "font-weight", "font-style", "text-anchor",
  "dominant-baseline", "marker-start", "marker-end", "display", "visibility"];

const browser = await puppeteer.launch({ executablePath: chrome, headless: true,
  args: ["--no-sandbox", "--disable-gpu"] });
try {
  const page = await browser.newPage();
  await page.setContent(`<!doctype html><html><body>${readFileSync(src, "utf8")}</body></html>`);
  const out = await page.evaluate((props) => {
    const svg = document.querySelector("svg");
    const hex = (v) => v.replace(/rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)/g,
      (_, r, g, b, a) => (a !== undefined && Number(a) === 0) ? "none"
        : "#" + [r, g, b].map((x) => Number(x).toString(16).padStart(2, "0")).join("").toUpperCase());
    const skip = new Set(["style", "defs", "marker", "title", "desc", "script"]);
    const all = [svg, ...svg.querySelectorAll("*")];
    // read every computed style first: removing a parent's class would change its children's styles
    const plan = [];
    for (const el of all) {
      if (skip.has(el.tagName.toLowerCase()) || el.closest("defs")) continue;
      const cs = getComputedStyle(el);
      const pcs = el.parentElement && el !== svg ? getComputedStyle(el.parentElement) : null;
      const inherited = new Set(["fill", "fill-opacity", "stroke", "stroke-width", "stroke-dasharray",
        "stroke-opacity", "font-family", "font-size", "font-weight", "font-style", "text-anchor",
        "dominant-baseline", "visibility"]);
      const attrs = [];
      for (const p of props) {
        let v = cs.getPropertyValue(p);
        // text runs inherit from their <text>; repeating anchors per tspan breaks the layout
        if (pcs && el.tagName.toLowerCase() === "tspan" && inherited.has(p) && pcs.getPropertyValue(p) === v) continue;
        if (!v || v === "normal" && p !== "font-weight") continue;
        if (p.startsWith("marker") && v === "none") continue;
        if (p === "display" && v !== "none") continue;
        if (p === "visibility" && v === "visible") continue;
        if (p.startsWith("marker")) v = v.replace(/url\("?#?([^")]*)"?\)/, (_, id) => `url(#${id.split("#").pop()})`);
        attrs.push([p, hex(v)]);
      }
      plan.push([el, attrs]);
    }
    const markerFills = [...svg.querySelectorAll("marker *")].map((m) => [m, hex(getComputedStyle(m).getPropertyValue("fill"))]);
    for (const [el, attrs] of plan) {
      for (const [p, v] of attrs) el.setAttribute(p, v);
      el.removeAttribute("class");
      el.removeAttribute("style");
    }
    for (const [m, fill] of markerFills) {
      m.setAttribute("fill", fill);
      m.removeAttribute("class");
      m.removeAttribute("style");
    }
    svg.querySelectorAll("style").forEach((s) => s.remove());
    svg.removeAttribute("style");
    return new XMLSerializer().serializeToString(svg);
  }, PROPS);
  writeFileSync(dst, out);
} finally {
  await browser.close();
}
