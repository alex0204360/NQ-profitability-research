"""Build the portable, offline decision browser from the frozen replay ledgers."""
from __future__ import annotations

import argparse
import base64
from collections import defaultdict
import csv
import gzip
import json
import math
from pathlib import Path


HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
CAPACITY = HERE.parent / "capacity" / "results"
EDITOR = HERE.parent / "neuron_editor" / "results" / "editor_days.json"


def read_rows(path):
    with gzip.open(path, "rt", newline="") as handle:
        yield from csv.DictReader(handle)


def session_clock(value):
    """Time on the archived New York session clock, expressed as minutes after 00:00."""
    if not value:
        return None
    return 60 * int(value[11:13]) + int(value[14:16])


def field(value):
    if value in ("", None):
        return None
    if value in ("True", "False"):
        return value == "True"
    try:
        number = float(value)
    except ValueError:
        return value
    if not math.isfinite(number):
        return None
    return int(number) if number.is_integer() else float(f"{number:.10g}")


def pack(decisions_path, editor_path):
    decision_fields = None
    decisions = {}
    for row in read_rows(decisions_path):
        if decision_fields is None:
            decision_fields = tuple(row)
        key = (row["date"], int(row["delay"]), row["trade_id"])
        if key in decisions:
            raise ValueError(f"Duplicate decision {key}")
        decisions[key] = [field(row[name]) for name in decision_fields]

    trade_keys = ("date", "delay", "trade_id", "side", "entry_time", "entry", "entry_scale",
                  "entry_forecast", "exit_time", "exit", "reason", "panel")
    trades = []
    for row in read_rows(CAPACITY / "trades.csv.gz"):
        if row["model"] != "original":
            continue
        key = (row["date"], int(row["delay"]), row["trade_id"])
        trades.append([*[field(row[name]) for name in trade_keys], decisions.pop(key, None)])
    if decisions:
        raise ValueError(f"{len(decisions)} decision rows have no original trade")
    trades.sort(key=lambda trade: (trade[11] == "external", trade[0], trade[4], trade[1]))

    bar_keys = ("open", "high", "low", "close", "volume", "reservoir", "stock",
                "hold_long", "hold_short")
    bars = defaultdict(list)
    for row in read_rows(CAPACITY / "scores.csv.gz"):
        bars[row["date"]].append([session_clock(row["bar_start"]),
                                  *[field(row[name]) for name in bar_keys]])
    if set(bars) != {trade[0] for trade in trades}:
        raise ValueError("Session sets differ between the original trade and price ledgers")
    return {
        "tradeKeys": [*trade_keys, "decision"], "decisionKeys": decision_fields,
        "barKeys": ["time", *bar_keys], "trades": trades, "bars": bars,
        "editor": json.loads(editor_path.read_text()),
    }


HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="Offline replay of the MNQ auction reward experiment.">
<title>Auction Reward · Decision Replay</title>
<style>
:root {
  color-scheme:dark; --bg:#090f18; --card:#101a28; --line:#263448; --soft:#a3b2c6;
  --ink:#eaf1f9; --cyan:#67e1ce; --violet:#c1a8ff; --amber:#ffd480; --blue:#75aef7;
  --mono:ui-monospace,SFMono-Regular,Consolas,"Liberation Mono",monospace;
}
* { box-sizing:border-box }
[hidden] { display:none !important }
body { margin:0; background:radial-gradient(ellipse at 72% -20%,#142b3b 0,transparent 50%),var(--bg); color:var(--ink); font-family:Inter,system-ui,sans-serif; }
button,select,input { font:inherit; color:inherit }
button,select { cursor:pointer }
button:focus-visible,select:focus-visible,input:focus-visible,svg:focus-visible,summary:focus-visible { outline:2px solid var(--cyan); outline-offset:3px }
main { max-width:1512px; margin:auto; padding:28px 36px 36px }
header { display:flex; justify-content:space-between; gap:16px; align-items:center; border-bottom:1px solid var(--line); padding-bottom:22px }
.brand { display:flex; gap:14px; align-items:center }
.mark { width:46px; height:46px; border-radius:12px; border:1px solid #33615e; background:#143837; display:grid; place-items:center; flex:none }
h1,h2,h3,p { margin:0 }
h1 { font-size:clamp(24px,3vw,38px); letter-spacing:-.05em; line-height:1.05 }
h2 { font-size:19px; letter-spacing:-.024em }
h3 { font-size:15px }
.sub { color:var(--soft); margin-top:6px; font-size:13px }
.chip { display:inline-flex; align-items:center; gap:7px; white-space:nowrap; color:var(--cyan); font:11px var(--mono); text-transform:uppercase; letter-spacing:.09em; border:1px solid #285754; background:#112e2d; border-radius:999px; padding:8px 11px }
.chip::before { content:""; border-radius:50%; width:6px; height:6px; background:currentColor }
.toolbar { display:grid; grid-template-columns:1fr .82fr .72fr 1fr 1.45fr auto; gap:10px; align-items:end; padding:19px 0 16px }
label .field-label,.eyebrow { display:block; font:11px var(--mono); letter-spacing:.085em; text-transform:uppercase; color:var(--soft) }
select,input[type=search],button { border:1px solid var(--line); background:var(--card); border-radius:8px; padding:9px 10px; }
select,input[type=search] { margin-top:6px; width:100%; min-width:0 }
button:hover { border-color:var(--cyan) }
button:disabled { opacity:.38; cursor:default; border-color:var(--line) }
.nav { display:flex; gap:6px }
.nav button { min-width:38px; font-size:16px }
.context { min-height:47px; display:flex; align-items:center; justify-content:space-between; gap:12px; padding:0 0 13px; flex-wrap:wrap }
.context strong { font:600 14px var(--mono) }
.context span { color:var(--soft); font-size:12px }
.toggle { display:flex; align-items:center; gap:8px; cursor:pointer; font-size:13px; color:var(--amber) }
input[type=checkbox] { accent-color:var(--amber); width:17px; height:17px }
.columns { display:grid; grid-template-columns:minmax(0,1.62fr) minmax(0,1fr); gap:14px }
.card { background:var(--card); border:1px solid var(--line); border-radius:13px; overflow:hidden; min-width:0 }
.card-heading { padding:19px 20px 9px; display:flex; align-items:baseline; justify-content:space-between; gap:10px; flex-wrap:wrap }
.section-caption { color:var(--soft); font:11px var(--mono); }
.brain { margin-bottom:14px }
.pipeline { padding:12px 19px 19px; display:grid; grid-template-columns:repeat(5,minmax(0,1fr)); gap:15px }
.node { position:relative; min-height:103px; text-align:left; padding:12px; background:#131f30; color:var(--ink); border:1px solid #2b3b51; border-radius:9px; display:flex; flex-flow:column; gap:7px; align-items:flex-start }
.node:not(:last-child)::after { content:"→"; position:absolute; left:calc(100% + 3px); top:42%; color:#659189; font:13px var(--mono); }
.node[aria-pressed=true] { border-color:var(--cyan); background:#142e34; box-shadow:inset 0 2px var(--cyan) }
.node strong { font-size:13px }
.node .big { font:600 clamp(14px,1.5vw,20px) var(--mono); color:var(--cyan); overflow-wrap:anywhere; }
.node .tiny { color:var(--soft); font-size:11px }
.hero-metrics { display:grid; grid-template-columns:repeat(3,1fr); margin:10px 19px 8px; border:1px solid var(--line); border-radius:8px; }
.hero-metrics>div { padding:10px; }
.hero-metrics>div+div { border-left:1px solid var(--line); }
.hero-metrics b { display:block; margin-top:5px; font:600 clamp(13px,1.5vw,20px) var(--mono); }
#chart { display:block; width:100%; min-height:138px; touch-action:pan-y; outline-offset:-3px; cursor:crosshair; }
#chart text { font:11px var(--mono); fill:var(--soft); }
.legend { display:flex; flex-wrap:wrap; gap:6px 16px; padding:0 19px 10px; color:var(--soft); font-size:11px; }
.legend span::before { content:""; display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:6px; background:var(--point); }
#cursor { min-height:47px; padding:11px 19px; font:11px/1.6 var(--mono); color:var(--soft); border-top:1px solid var(--line) }
#cursor b { color:var(--ink); font-weight:500 }
.detail-body { padding:4px 20px 18px }
.rows { margin:8px 0 0; }
.rows>div { display:grid; grid-template-columns:minmax(0,1fr) auto; gap:10px; padding:8px 0; border-bottom:1px solid var(--line); font-size:12px; }
.rows dt { color:var(--soft) }
.rows dd { margin:0; font:12px var(--mono); text-align:right }
.detail-body p,.outcome p { color:var(--soft); font-size:13px; line-height:1.5; margin:6px 0 10px; }
.scope { padding:7px 9px; border-radius:6px; color:var(--cyan); background:#163137; font:11px var(--mono); display:inline-block }
.member { display:flex; height:11px; border-radius:4px; overflow:hidden; margin-top:12px }
.cells { display:grid; grid-template-columns:1fr 1fr; gap:8px; margin-top:12px }
.cells>div { padding:9px; border:1px solid var(--line); border-radius:8px }
.editor { margin:12px 19px 0; display:flex; gap:9px 16px; flex-wrap:wrap; align-items:center; padding:11px 13px; border:1px solid #43385b; background:#211c32; border-radius:8px; }
.editor b { color:var(--violet); }
.editor details { color:var(--soft); font-size:12px; flex-basis:100%; }
.editor details p { margin-top:7px; line-height:1.5; }
.outcome { margin-top:14px; padding:15px 19px; border-color:#695837 }
.outcome h2 { color:var(--amber); }
.outcome .rows { display:grid; grid-template-columns:repeat(3,1fr); gap:0 18px }
.foot { padding:12px 2px 0; color:var(--soft); font:11px/1.5 var(--mono) }
.foot details { margin-top:11px; }
.foot summary { cursor:pointer; }
.foot p { margin-top:6px; max-width:88ch; }
.empty { color:var(--soft); padding:40px; display:none }
@media(max-width:990px) {
  main { padding:20px }
  .toolbar { grid-template-columns:repeat(3,minmax(0,1fr)) }
}
@media(max-width:760px) {
  .columns { grid-template-columns:1fr }
  .pipeline { display:flex; overflow:auto; scroll-snap-type:x mandatory; }
  .node { min-width:140px; scroll-snap-align:start }
  .chip { display:none }
  .outcome .rows { grid-template-columns:1fr; }
}
@media(max-width:420px) {
  main { padding:12px }
  .toolbar { grid-template-columns:repeat(2,minmax(0,1fr)) }
  .hero-metrics { margin-inline:9px; }
  .hero-metrics>div { padding:7px; }
}
.practice {display:flex;align-items:center;justify-content:space-between;gap:15px;flex-wrap:wrap;padding:18px 20px;margin-top:14px}
.practice p {margin:5px 0 0;color:var(--soft);line-height:1.45}
.practice-buttons {display:flex;gap:8px;flex-wrap:wrap}
.practice button {padding:8px 12px;border-radius:6px;color:var(--ink);border:1px solid var(--line);background:var(--card);cursor:pointer}
.practice button:not(:disabled):hover {border-color:var(--cyan)}
.practice button:disabled {opacity:.5;cursor:default}
</style>
</head>
<body>
<main>
<header>
  <div class="brand">
    <div class="mark" aria-hidden="true"><svg width="28" height="28" viewBox="0 0 28 28" fill="none"><path d="M2 17h5l3-8 4 13 4-16 3 11h5" stroke="#67e1ce" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/></svg></div>
    <div><h1>Auction Reward</h1><p class="sub">MNQ decision replay · Frozen original positions</p></div>
  </div>
  <span class="chip">Offline replay</span>
</header>
<section class="toolbar" aria-label="Choose a trade">
  <label><span class="field-label">Panel</span><select id="panel"><option value="">Both panels</option><option value="discovery">Discovery 40</option><option value="external">External 60</option></select></label>
  <label><span class="field-label">Session date</span><select id="date"></select></label>
  <label><span class="field-label">Fill delay</span><select id="delay"><option value="">Both delays</option><option value="0">Delay 0</option><option value="1">Delay 1</option></select></label>
  <label><span class="field-label">Search trades</span><input type="search" id="search" placeholder="Time, side, action"></label>
  <label><span class="field-label">Trade</span><select id="trade"></select></label>
  <div class="nav"><button id="prev" aria-label="Previous trade" title="Previous trade (Left arrow)">←</button><button id="next" aria-label="Next trade" title="Next trade (Right arrow)">→</button></div>
</section>
<div class="context">
  <div><strong id="context">Loading replay…</strong> <span id="count"></span></div>
  <label class="toggle"><input type="checkbox" id="hindsight"> Reveal retrospective outcomes</label>
</div>
<div id="empty" class="empty">No trades match the current filters.</div>
<div id="content" hidden>
  <section class="card brain" aria-labelledby="brain-heading">
    <div class="card-heading"><h2 id="brain-heading">Decision circuit</h2><span class="section-caption">Select a layer to inspect its values</span></div>
    <div id="editor" class="editor" hidden></div>
    <div id="pipeline" class="pipeline" role="group" aria-label="Decision layers"></div>
  </section>
  <div class="columns">
    <section class="card" aria-labelledby="market-heading">
      <div class="card-heading"><h2 id="market-heading">Price replay</h2><span class="section-caption">1-minute MNQ · New York time</span></div>
      <div id="metrics" class="hero-metrics"></div>
      <svg id="chart" viewBox="0 0 760 372" tabindex="0" role="group" aria-label="Price candlesticks and raw parent forecast in points. Use left and right arrows to inspect bars."></svg>
      <div id="legend" class="legend"></div>
      <div id="cursor"></div>
    </section>
    <section class="card" aria-labelledby="detail-heading">
      <div class="card-heading"><h2 id="detail-heading"></h2><span class="scope">At decision</span></div>
      <div class="detail-body" id="detail"></div>
    </section>
  </div>
  <section class="card practice" aria-labelledby="practice-heading">
    <div><h2 id="practice-heading">Try the decision</h2><p id="practice-message" aria-live="polite"></p></div>
    <div class="practice-buttons"><button id="pick-hold">Hold to original exit</button><button id="pick-exit">Exit early</button></div>
    <span id="practice-score" class="section-caption"></span>
  </section>
  <section id="outcome" class="card outcome" aria-labelledby="outcome-heading" hidden>
    <h2 id="outcome-heading">Retrospective outcome</h2>
    <div id="outcome-body"></div>
  </section>
</div>
<div class="foot">
  <span id="total"></span> · Arrow keys browse trades. With the chart focused, they step through bars.
  <details><summary>Replay definitions</summary>
    <p>Delay 0 fills at the first open after the decision close. Delay 1 fills one minute later. Labels mature after the whole session. The two reward cells each carry a prior mass of 16 with mean zero and second moment one.</p>
    <p>Signed holding value is in points in the original position’s direction. Positive realized exit advantage means the matched early exit improved on the original exit. The margin subtracts one interpolated standard error from the mean normalized exit advantage. The threshold is zero.</p>
    <p>The parent forecast strip shows the raw reservoir forecast in points, where positive favors long and negative favors short. The position-signed figure multiplies that forecast by the original position’s direction. Parent stock is the stored reservoir state. The circuit remains fixed at the first eligible discretionary close while the chart cursor inspects individual bars.</p>
  </details>
</div>
</main>
<script id="payload" type="application/octet-stream">__PAYLOAD__</script>
<script>
"use strict";
const get = id => document.getElementById(id);
const time = ts => ts ? ts.slice(11,16) : "—";
const min = ts => ts ? Number(ts.slice(11,13))*60 + Number(ts.slice(14,16)) : null;
const clock = m => String(Math.floor(m/60)).padStart(2,"0")+":"+String(m%60).padStart(2,"0");
const value = (v, places=3) => Number.isFinite(v) ? v.toFixed(places) : "—";
const signed = (v, places=2) => Number.isFinite(v) ? (v > 0 ? "+" : "") + value(v,places) : "—";
const percent = v => Number.isFinite(v) ? value(v*100,1)+"%" : "—";
const money = v => Number.isFinite(v) ? (v<0?"−":v>0?"+":"")+"$"+Math.abs(v).toFixed(2) : "—";
const escapeHtml = s => String(s ?? "—").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
const rows = list => '<dl class="rows">'+list.map(([key,val]) => '<div><dt>'+escapeHtml(key)+'</dt><dd>'+escapeHtml(val)+'</dd></div>').join("")+'</dl>';
const object = (keys, vals) => Object.fromEntries(keys.map((k,i) => [k,vals[i]]));
const panelOf = t => t.panel === "external" ? "external" : "discovery";
const panelName = t => panelOf(t) === "external" ? "External 60" : "Discovery 40";
const policyNames = {parent:"Original",pooled:"Pooled",price:"Price",joint:"Joint",always:"Always exit",unguarded:"Unguarded joint"};
const actionOf = t => !t.decision ? "No eligible decision" : t.decision.joint_exit ? "Exit" : "Hold";
const price = v => value(v,2);
const at = (bars,ts) => bars.find(b => b.time === min(ts));
const pt = v => Number.isFinite(v) ? signed(v)+" pts" : "—";
const label = ([name,v]) => '<div><span class="eyebrow">'+name+'</span><b>'+v+'</b></div>';
const barLegend = (color,text) => '<span style="--point:'+color+'">'+text+'</span>';
let data, allTrades, shown=[], selected, chartBars=[], chartX, cursor, plottedLayer=2;
const colors = {entry:"#75aef7",decision:"#67e1ce",alt:"#ffd480",original:"#c1a8ff"};
const dget = (d,...keys) => {
  for (const key of keys) if (d[key] !== undefined && d[key] !== null) return d[key];
  return null;
};

function setOptions(select, choices, current) {
  select.replaceChildren(...choices.map(([key,text]) => new Option(text,key)));
  if (choices.some(([key]) => key === current)) select.value = current;
}

function refresh(resetDate=false) {
  const panel = get("panel").value, delay = get("delay").value;
  const query = get("search").value.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const base = allTrades.filter(t => (!panel || panelOf(t)===panel) && (!delay || String(t.delay)===delay));
  const dates = Array.from(new Set(base.map(t => t.date))).sort();
  setOptions(get("date"), [["","All dates"],...dates.map(date => [date,date])], resetDate ? "" : get("date").value);
  const date = get("date").value;
  shown = base.filter(t => (!date || t.date === date) && query.every(q =>
    [t.trade_id,t.date,t.side,actionOf(t),panelName(t),"delay "+t.delay].join(" ").toLowerCase().includes(q)));
  setOptions(get("trade"), shown.map(t => [String(t.index), t.date+" · "+time(t.entry_time)+" · "+t.side+" · D"+t.delay+" · "+actionOf(t)]), String(selected?.index));
  selectTrade(shown.find(t => t.index===selected?.index) || shown[0]);
}

function selectTrade(trade) {
  if (selected?.index !== trade?.index) get("hindsight").checked=false;
  selected = trade;
  get("content").hidden = !trade;
  get("empty").style.display = trade ? "none" : "block";
  get("trade").disabled = !trade;
  const idx = shown.indexOf(trade);
  get("prev").disabled = idx <= 0;
  get("next").disabled = idx < 0 || idx >= shown.length-1;
  if (!trade) {
    get("context").textContent = "No matching trade";
    get("count").textContent = "";
    return;
  }
  get("trade").value = String(trade.index);
  const ts = trade.decision?.bar_start;
  get("context").textContent = trade.date+" · "+trade.side.toUpperCase()+" · Entry "+time(trade.entry_time);
  get("count").textContent = " / "+(ts ? "Decision "+time(ts)+" bar" : "No eligible decision")+" / "+(idx+1)+" of "+shown.length;
  draw();
}

const practiceLog = new Map();
const reviewedDates = new Set();
const latestSeen = new Map();

function practice(t, hindsight) {
  const d=t.decision, minute=min(d?.bar_start || t.entry_time), date=t.date;
  if (hindsight) reviewedDates.add(date);
  const laterViewed=(latestSeen.get(date) ?? -1)>minute;
  latestSeen.set(date,Math.max(latestSeen.get(date) ?? -1,minute));
  const prior=practiceLog.get(date);
  const eligible=Boolean(d && !prior && !reviewedDates.has(date) && !laterViewed);
  const total=[...practiceLog.values()].reduce((sum,item)=>sum+item.reward,0);
  get("practice-score").textContent=practiceLog.size+" scored this visit · "+money(total)+" vs holding";
  let message="Choose before revealing the outcome. One scored choice per date.";
  if (prior?.index===t.index) message="Your choice: "+prior.choice+" · "+money(prior.reward)+" versus holding.";
  else if (prior) message="You already scored a decision on this date.";
  else if (!d) message="This position had no eligible early-exit decision.";
  else if (reviewedDates.has(date)) message="You have viewed outcomes for this date. Choose another date to score.";
  else if (laterViewed) message="Later bars from this date were already shown. Choose a later decision or a new date.";
  get("practice-message").textContent=message;
  for (const [id,choice] of [["pick-hold","Hold"],["pick-exit","Exit"]]) {
    const button=get(id);
    button.disabled=!eligible;
    button.onclick=()=>{
      if (!eligible || practiceLog.has(date) || reviewedDates.has(date)) return;
      const reward=choice==="Exit" ? -2*d.realized_hold_pts : 0;
      practiceLog.set(date,{index:t.index,choice,reward});
      get("hindsight").checked=true;
      draw();
    };
  }
}

function draw() {
  if (!selected) return;
  const t = selected, d = t.decision;
  const hindsight = get("hindsight").checked;
  practice(t,hindsight);
  const bars = data.bars[t.date];
  const bar = at(bars,d?.bar_start || t.entry_time);
  const parent = Number.isFinite(bar?.reservoir) ? (t.side==="long"?1:-1)*bar.reservoir : null;

  get("metrics").innerHTML = [
    ["Challenger holding value",pt(d?.joint_hold_pts)],
    [d?"Parent signed forecast":"Parent at entry bar",pt(parent)],
    ["Challenger action",actionOf(t)]
  ].map(label).join("");

  const p = d?.x_volume ?? null;
  const a = Number.isFinite(p) ? (1-p)/2 : null;
  const joint = Number.isFinite(a) ? a*d.mu_minus + (1-a)*d.mu_plus : null;
  const gate = d ? d.joint_edge-d.joint_se : null;
  const delta = d ? dget(d,"novelty","signed_novelty") : null;
  const editor = data.editor[panelOf(t)==="external"?"external60":"discovery40"]?.[t.date];
  const editorAction = d && editor && editor.selected !== "parent" && (editor.selected === "always" ||
    (editor.selected === "unguarded" ? d.joint_edge > 0 : d[editor.selected+"_exit"]));
  get("editor").hidden = !editor;
  if (editor) {
    const details = Object.entries(editor.scores).map(([policy,score]) => [policyNames[policy] ?? policy,money(score)]);
    const wasOpen=get("editor").querySelector("details")?.open;
    get("editor").innerHTML = '<span class="eyebrow">Session editor</span><b>'+escapeHtml(policyNames[editor.selected] ?? editor.selected)+
      "</b><span>"+(editorAction?"Exit early":"Follow original")+" · "+editor.prior_days+" prior sessions</span>"+
      "<details"+(wasOpen?" open":"")+"><summary>Prior-session policy scores</summary>"+
      "<p>For each policy, drop the strongest day at each fill delay and take the lower remaining cumulative reward across delays.</p>"+rows(details)+"</details>";
  }
  const parts = [
    ["Range & volume",signed(delta,3),"Signed range novelty"],
    ["Smoothed sensors",signed(p,3),"Volume sensor"],
    ["Reward memory",d?String(d.prior_n):"—","Prior decisions"],
    ["Holding forecast",pt(d?.joint_hold_pts),"Signed points"],
    ["Decision gate",actionOf(t),d ? signed(gate,4)+" after margin" : "Original path only"]
  ];
  get("pipeline").replaceChildren(...parts.map(([name,number,sub],i) => {
    const node = document.createElement("button");
    node.className = "node";
    node.setAttribute("aria-pressed", String(i===plottedLayer));
    node.innerHTML = '<strong>'+escapeHtml(name)+'</strong><span class="big">'+escapeHtml(number)+'</span><span class="tiny">'+escapeHtml(sub)+'</span>';
    node.onclick = () => {
      plottedLayer=i;
      for (const [j,peer] of Array.from(get("pipeline").children).entries()) peer.setAttribute("aria-pressed",String(i===j));
      detail();
    };
    return node;
  }));
  const prev = bar && bars.find(b => b.time === bar.time-1);
  function detail() {
    get("detail-heading").textContent = parts[plottedLayer][0];
    const root = get("detail");
    if (!d) {
      root.innerHTML = "<p>This original position had no eligible discretionary close. The challenger issued no forecast or exit order.</p>"+rows([["Entry time",time(t.entry_time)],["Entry fill",price(t.entry)],["Entry scale",value(t.entry_scale,3)+" pts"],["Parent forecast at entry bar",pt(parent)],["Parent stock at entry bar",value(bar?.stock,6)]]);
      return;
    }
    const participation = dget(d,"participation_y","participation");
    const sensorInput = Number.isFinite(participation) && Number.isFinite(delta) ? Math.max(-1,Math.min(1,participation*delta)) : null;
    const above = prev ? Math.max(0,bar.high-Math.max(bar.low,prev.high)) : 0;
    const below = prev ? Math.max(0,Math.min(bar.high,prev.low)-bar.low) : 0;
    const minCell = ["Prior mass", "Prior reward sum", "Prior squared reward sum","Posterior mean", "Standard error"];
    const cell = s => {
      const mass = d["mass_"+s], mean = d["mu_"+s], se = d["se_"+s];
      const sum = Number.isFinite(mass) && Number.isFinite(mean) ? (16+mass)*mean : null;
      const sumSq = Number.isFinite(sum) && Number.isFinite(se) ? (16+mass)*(mean*mean+(16+mass)*se*se)-16 : null;
      return rows(minCell.map((name,i) => [name,value([mass,sum,sumSq,mean,se][i],4)]));
    };
    const cellHTML = a===null ? "" : '<div class="member" aria-label="Reward cell membership"><i style="width:'+a*100+'%;background:#75aef7"></i><i style="width:'+(1-a)*100+'%;background:#67e1ce"></i></div><div class="cells"><div><h3>− cell · '+percent(a)+'</h3>'+cell("minus")+'</div><div><h3>+ cell · '+percent(1-a)+'</h3>'+cell("plus")+'</div></div>';
    const slides = [
      ['The close compares this bar’s range with the immediately preceding minute. The novel width is signed in the position’s direction.',[
        ["Current high / low",price(bar?.high)+" / "+price(bar?.low)],
        ["Previous high / low",price(prev?.high)+" / "+price(prev?.low)],
        ["Range above prior high",value(above)],
        ["Range below prior low",value(below)],
        ["Bar volume",value(bar?.volume,0)],["Prior volume EMA",value(dget(d,"volume_ema","prior_volume_ema","prior_mean_volume","prior_ema"),2)],
        ["Signed novelty",signed(delta,4)],["Volume participation V / (V + EMA)",percent(participation===null?null:participation/2)]
      ]],
      ['The price sensor smooths signed novelty. The volume sensor first scales novelty by twice the participation and clips it to [−1,+1]. Each sensor averages its prior state with its current input.',[
        ["Prior price sensor",signed(dget(d,"prior_x_price","previous_x_price") ?? (Number.isFinite(delta)?2*d.x_price-delta:null),4)],
        ["Prior volume sensor",signed(dget(d,"prior_x_volume","previous_x_volume") ?? (Number.isFinite(sensorInput)?2*d.x_volume-sensorInput:null),4)],
        ["Measured bars from entry",d.measured_bars],["Price sensor input",signed(delta,4)],["Clipped volume sensor input",signed(sensorInput,4)],
        ["Smoothed price sensor",signed(d.x_price,4)],["Smoothed volume sensor",signed(p,4)]
      ]],
      ['Volume sensor memberships interpolate the two cells. Only decisions from completed sessions contribute to the measured evidence.',[["Eligible prior decisions",String(d.prior_n)],["Pseudo-observations per cell","16"]],cellHTML],
      ['Negating the mean normalized exit advantage and multiplying by the entry scale gives the signed holding forecast.',[
        ["Entry scale",value(d.entry_scale,3)+" pts"],["Interpolated exit advantage",signed(joint,5)],
        ["Challenger signed holding value",pt(d.joint_hold_pts)],["Parent signed forecast",pt(parent)],["Parent stored stock",value(bar?.stock,6)],
        ["Parent support margin",pt(t.side==="long"?bar?.hold_long:bar?.hold_short)]
      ]],
      ['Exit when mean exit advantage minus its interpolated standard error exceeds zero. Otherwise continue the original position.',[
        ["Mean normalized exit advantage",signed(joint,5)],["Interpolated standard error",value(d.joint_se,5)],
        ["Net margin",signed(gate,5)],["Threshold","0"],["Challenger action",actionOf(t)]
      ]]
    ];
    const [explanation,metrics,extra=""] = slides[plottedLayer];
    root.innerHTML = "<p>"+explanation+"</p>"+rows(metrics)+extra;
  }
  detail();

  get("outcome").hidden = !hindsight;
  if (hindsight) {
    const advantage = d && Number.isFinite(d.next_executable_price) && Number.isFinite(d.original_exit_price)
      ? (t.side==="long"?1:-1)*(d.next_executable_price-d.original_exit_price) : null;
    const executable = d && Number.isFinite(d.next_executable_price) ? time(d.next_executable_time)+" @ "+price(d.next_executable_price) : "—";
    get("outcome-body").innerHTML = "<p>Observed after the decision. The alternative and original fills use the same frozen entry and trade direction.</p>"+
      rows([["Alternative executable open",executable],["Original exit",time(t.exit_time)+" @ "+price(t.exit)],
        ["Joint challenger matched exit",d?.joint_exit ? executable : time(t.exit_time)+" @ "+price(t.exit)],
        ["Potential exit advantage",pt(advantage)],
        ["Realized holding outcome",pt(d?.realized_hold_pts)],["Joint challenger reward",money(d?.joint_reward_usd)],
        ...(editor ? [["Editor matched exit",editorAction ? executable : time(t.exit_time)+" @ "+price(t.exit)],["Editor reward",money(editorAction ? 2*advantage : 0)]] : []),
        ["Original exit reason",t.reason]]);
  }
  drawChart(bars,t,d,hindsight);
}

function drawChart(bars,t,d,hindsight) {
  const entry = min(t.entry_time);
  const decision = min(d?.bar_start);
  const end = hindsight ? Math.max(min(t.exit_time), min(d?.next_executable_time) ?? 0) : decision ?? entry;
  chartBars = bars.filter(b => b.time >= entry-10 && b.time <= end+(hindsight?6:0));
  const plotStart = Math.max(bars[0].time,entry-10);
  const plotEnd = Math.max(end+(hindsight?6:0),plotStart+2);
  const svg = get("chart");
  const top = 19, bottom = 244, left = 69, right = 741;
  const stripTop = 265, stripBottom = 331;
  chartX = m => left+(m-plotStart)/(plotEnd-plotStart)*(right-left);
  const prices = chartBars.flatMap(b => [b.high,b.low]).concat(t.entry);
  if (hindsight) prices.push(t.exit,...(Number.isFinite(d?.next_executable_price)?[d.next_executable_price]:[]));
  const lo = Math.min(...prices), hi = Math.max(...prices);
  const pad = Math.max((hi-lo)*.09,1);
  const y = v => bottom-(v-(lo-pad))/(hi-lo+2*pad)*(bottom-top);
  const svgParts = [];
  svgParts.push('<rect x="'+left+'" y="'+top+'" width="'+(right-left)+'" height="'+(bottom-top)+'" fill="#0c1725"/>');
  svgParts.push('<rect x="'+left+'" y="'+stripTop+'" width="'+(right-left)+'" height="'+(stripBottom-stripTop)+'" fill="#0c1725"/>');
  svgParts.push('<text x="'+left+'" y="259" style="font-size:10px;fill:#9bc5fc">PARENT RAW FORECAST · PTS</text>');
  const forecastLimit=Math.max(1,...chartBars.map(bar=>Math.abs(bar.reservoir ?? 0)))*1.07;
  const forecastY = v => stripBottom-(v+forecastLimit)/(2*forecastLimit)*(stripBottom-stripTop);
  for (const level of [-forecastLimit,0,forecastLimit]) {
    const py=forecastY(level);
    svgParts.push('<path d="M'+left+' '+py+'H'+right+'" stroke="'+(level===0?"#6993bf":"#263448")+'" stroke-dasharray="2 4"/><text x="62" y="'+(py+4)+'" text-anchor="end">'+signed(level,1)+'</text>');
  }
  let forecastPath="", lastTime=null;
  for (const bar of chartBars) {
    if (Number.isFinite(bar.reservoir)) {
      forecastPath += (lastTime===bar.time-1?"L":"M")+chartX(bar.time)+" "+forecastY(bar.reservoir);
      lastTime=bar.time;
    }
  }
  svgParts.push('<path id="parent-raw-trace" d="'+forecastPath+'" fill="none" stroke="#9bc5fc" stroke-width="1.65"/>');
  if (decision !== null) svgParts.push('<rect x="'+chartX(entry)+'" y="'+top+'" width="'+Math.max(0,chartX(decision)-chartX(entry))+'" height="'+(bottom-top)+'" fill="#67e1ce" opacity=".058"/>');
  if (hindsight && decision !== null) svgParts.push('<rect x="'+chartX(decision)+'" y="'+top+'" width="'+(right-chartX(decision))+'" height="'+(bottom-top)+'" fill="#ffd480" opacity=".035"/>');
  for (let i=0;i<=4;i++) {
    const v = lo-pad+i*(hi-lo+2*pad)/4, py=y(v);
    svgParts.push('<path d="M'+left+' '+py+'H'+right+'" stroke="#263448" stroke-dasharray="2 4"/><text x="62" y="'+(py+4)+'" text-anchor="end">'+price(v)+'</text>');
  }
  const intervals=[1,2,5,10,15,30,60];
  const step=intervals.find(i => i >= (plotEnd-plotStart)/7) || 120;
  for(let m=Math.ceil(plotStart/step)*step; m<=plotEnd; m+=step) {
    const px = chartX(m);
    svgParts.push('<path d="M'+px+' '+top+'V'+bottom+'" stroke="#263448" opacity=".5"/><text x="'+px+'" y="356" text-anchor="middle">'+clock(m)+'</text>');
  }
  const candle = Math.min(14, Math.max(2,(right-left)/(plotEnd-plotStart)*.56));
  for (const bar of chartBars) {
    const px = chartX(bar.time), fill = bar.close >= bar.open ? "#73b8aa" : "#a881a1";
    svgParts.push('<path d="M'+px+' '+y(bar.high)+'V'+y(bar.low)+'" stroke="'+fill+'" opacity=".83"/><rect x="'+(px-candle/2)+'" y="'+y(Math.max(bar.close,bar.open))+'" width="'+candle+'" height="'+Math.max(1,Math.abs(y(bar.close)-y(bar.open)))+'" fill="'+fill+'" rx="1"/>');
  }
  const points = [[entry,t.entry,colors.entry,"Entry"]];
  if (d) points.push([decision,at(bars,d.bar_start)?.close,colors.decision,"Decision"]);
  if (hindsight && Number.isFinite(d?.next_executable_price)) points.push([min(d.next_executable_time),d.next_executable_price,colors.alt,"Alternative fill"]);
  if (hindsight) points.push([min(t.exit_time),t.exit,colors.original,"Original exit"]);
  for (const [m,v,color,name] of points) {
    if (!Number.isFinite(m) || !Number.isFinite(v)) continue;
    const px=chartX(m), py=y(v);
    svgParts.push('<path d="M'+px+' '+top+'V'+bottom+'" stroke="'+color+'" stroke-width="1" stroke-dasharray="4 4" opacity=".7"/><circle cx="'+px+'" cy="'+py+'" r="5" fill="'+color+'" stroke="#09111d" stroke-width="2"><title>'+name+' '+clock(m)+' @ '+price(v)+'</title></circle>');
  }
  svgParts.push('<line id="crosshair" y1="'+top+'" y2="'+stripBottom+'" stroke="#a3b2c6" stroke-dasharray="2 3" opacity=".6" pointer-events="none"/>');
  svg.innerHTML = svgParts.join("");
  get("legend").innerHTML = points.map(([,v,color,name]) => Number.isFinite(v) ? barLegend(color,name) : "").join("");
  cursor = chartBars.findIndex(b => b.time === (decision ?? entry));
  inspect(Math.max(cursor,0));
  svg.onpointermove = e => {
    if (!chartBars.length) return;
    const svgCoordinates=new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());
    const pointed=svgCoordinates.x;
    const index=chartBars.reduce((best,bar,i) => Math.abs(chartX(bar.time)-pointed) < Math.abs(chartX(chartBars[best].time)-pointed) ? i : best,0);
    inspect(index);
  };
  svg.onclick = () => svg.focus();
  svg.onkeydown = e => {
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
      e.preventDefault();
      e.stopPropagation();
      inspect(Math.min(chartBars.length-1,Math.max(0,cursor+(e.key==="ArrowRight"?1:-1))));
    }
  };
}

function inspect(index) {
  const b = chartBars[index], t = selected;
  if (!b) return;
  cursor = index;
  const x = chartX(b.time);
  get("crosshair").setAttribute("x1",x);
  get("crosshair").setAttribute("x2",x);
  const sign = t.side==="long"?1:-1;
  const forecast = Number.isFinite(b.reservoir) ? pt(sign*b.reservoir) : "—";
  const held = b.time>=min(t.entry_time) && b.time<min(t.exit_time);
  const support = sign===1?b.hold_long:b.hold_short;
  get("cursor").innerHTML = [
    ["Bar",clock(b.time)],["O / H / L / C",[b.open,b.high,b.low,b.close].map(price).join(" / ")],
    ["Parent raw forecast",pt(b.reservoir)],["Position-signed",forecast],["Stock",value(b.stock,6)],
    ["Original held at close",held?"Yes":"No"],["Support margin",pt(support)]
  ].map(([k,v]) => k+' <b>'+escapeHtml(v)+'</b>').join(" &nbsp;·&nbsp; ");
}

async function boot() {
  const compressed=Uint8Array.from(atob(get("payload").textContent),s=>s.charCodeAt(0));
  const stream=new Blob([compressed]).stream().pipeThrough(new DecompressionStream("gzip"));
  data=JSON.parse(await new Response(stream).text());
  allTrades=data.trades.map((vals,index) => {
    const trade=object(data.tradeKeys,vals);
    trade.index=index;
    if (trade.decision) trade.decision=object(data.decisionKeys,trade.decision);
    return trade;
  });
  for (const date of Object.keys(data.bars)) data.bars[date]=data.bars[date].map(vals=>object(data.barKeys,vals));
  selected=allTrades.find(t=>t.decision?.prior_n>0) || allTrades[0];
  const scored=allTrades.filter(t=>t.decision).length;
  get("total").textContent=Object.keys(data.bars).length+" sessions · "+allTrades.length+" original positions · "+scored+" scored · "+(allTrades.length-scored)+" without a decision";
  get("panel").onchange=()=>refresh(true);
  get("date").onchange=()=>refresh();
  get("delay").onchange=()=>refresh();
  get("search").oninput=()=>refresh();
  get("trade").onchange=()=>selectTrade(allTrades[Number(get("trade").value)]);
  get("hindsight").onchange=draw;
  get("prev").onclick=()=>selectTrade(shown[Math.max(0,shown.indexOf(selected)-1)]);
  get("next").onclick=()=>selectTrade(shown[Math.min(shown.length-1,shown.indexOf(selected)+1)]);
  document.addEventListener("keydown",e=>{
    if (e.target.closest("input,select,button,summary")) return;
    if (e.key==="ArrowLeft" || e.key==="ArrowRight") {
      const button=get(e.key==="ArrowLeft"?"prev":"next");
      if (!button.disabled) {
        e.preventDefault();
        button.click();
      }
    }
  });
  refresh();
}
boot().catch(error => {
  get("context").textContent="Replay data could not be loaded.";
  get("count").textContent=error.message;
  console.error(error);
});
</script>
</body>
</html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--decisions", type=Path, default=RESULTS / "decisions.csv.gz")
    parser.add_argument("--output", type=Path, default=RESULTS / "explorer.html")
    parser.add_argument("--editor", type=Path, default=EDITOR)
    args = parser.parse_args()
    data = json.dumps(pack(args.decisions, args.editor), separators=(",", ":"), allow_nan=False).encode()
    payload = base64.b64encode(gzip.compress(data, mtime=0)).decode()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(HTML.replace("__PAYLOAD__", payload), encoding="utf-8")
    print(f"{args.output} ({args.output.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
