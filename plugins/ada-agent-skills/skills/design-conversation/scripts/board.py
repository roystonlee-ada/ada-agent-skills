#!/usr/bin/env python3
"""Draw an ADA-DESIGN block as a local design board, outside Ada Architect.

    python3 board.py <instance> <file>   file holds the ADA-DESIGN block, or its JSON
    python3 board.py <instance> -        read it from stdin

Writes ~/.ada-architect/<instance>/boards/<work>.html (always the latest round)
and <work>-r<round>.html (kept for reference). Opens the board once, then reloads
the same browser tab on later rounds (Chrome or Safari on a Mac). Every turn, scenario and
the board have a comment field, and the top bar's Copy button copies all comments
for pasting into chat. Comments survive a reload and are kept per round.
stderr ends in `done` or an `error:` line.
"""
from __future__ import annotations

import base64
import html
import json
import pathlib
import re
import subprocess
import sys
import webbrowser

BLOCK_RE = re.compile(r"<<<ADA-DESIGN>>>\s*(\{.*?\})\s*<<<END-ADA-DESIGN>>>", re.S)
HOME = pathlib.Path.home() / ".ada-architect"
# Keep these in step with references/channel-features.md.
# Web Chat and the Messaging SDK: buttons, hidden keyboard input, progress messages.
BUTTONS = ("web", "messaging sdk", "sdk")
# Channels with quick replies, as (prefixes, most options, most characters per label).
QUICK_REPLY_LIMITS = (
    (BUTTONS, 10, 256),
    (("messenger", "instagram", "line"), 10, 20),
    (("whatsapp",), 3, 20),
    (("x (twitter)", "twitter"), 10, 36),
    (("telegram", "viber", "sunshine", "zendesk"), 10, 128),
)
WHATSAPP_MENU_OPTIONS = 10
WHATSAPP_MENU_LABEL = 24
# Every other channel, and any ask past a channel's limits, gets the values as a plain list to type back.
SOCIAL = ("messenger", "whatsapp", "instagram", "line", "telegram", "viber", "x (twitter)", "twitter", "apple messages", "sms")
EMAIL = ("email",)
VOICE = ("voice", "phone")
VOICE_TURN_WORDS = 30
e = html.escape


def load(text: str) -> dict:
    m = BLOCK_RE.search(text)
    return json.loads(m.group(1) if m else text)


def is_social(channel: str) -> bool:
    return channel == "x" or channel.startswith(SOCIAL)


def channel_matches(channel: str, prefixes: tuple) -> bool:
    return channel == "x" and "x (twitter)" in prefixes or channel.startswith(prefixes)


def quick_reply_style(channel: str, options: list) -> str:
    """How an ASK's options reach the customer on one channel: buttons, menu or typed."""
    c = channel.lower()
    for prefixes, most_options, most_label in QUICK_REPLY_LIMITS:
        if not channel_matches(c, prefixes):
            continue
        longest = max((len(str(o)) for o in options), default=0)
        if len(options) <= most_options and longest <= most_label:
            return "buttons"
        if prefixes == ("whatsapp",) and len(options) <= WHATSAPP_MENU_OPTIONS and longest <= WHATSAPP_MENU_LABEL:
            return "menu"
        return "typed"
    return "typed"


def problems(design: dict) -> list[str]:
    """Check basic board limits and the shape of review translations."""
    out = []
    scenarios = design.get("scenarios") or []
    if not design.get("work") or not design.get("title"):
        out.append("needs `work` and `title`")
    if not 3 <= len(scenarios) <= 6:
        out.append(f"{len(scenarios)} scenarios; the board expects 3 to 6")
    channels = [str(c).lower() for c in (design.get("channels") or ["Web chat"])]
    writes_first = any(is_social(c) or c.startswith(EMAIL) for c in channels)
    can_hide = all(c.startswith(BUTTONS) for c in channels)
    voice = any(c.startswith(VOICE) for c in channels)
    voice_only = all(c.startswith(VOICE) for c in channels)
    for s in scenarios:
        alternates = s.get("paths") or []
        if voice:
            for path in [s, *alternates]:
                out.extend(voice_problems(path, voice_only))
        ids = set()
        for path in alternates:
            path_id = path.get("id")
            if not path_id or path_id in ids:
                out.append(f"scenario {s.get('id')}: each alternate needs a unique id")
            ids.add(path_id)
            if not all(path.get(field) for field in ("title", "entry", "expect", "turns")):
                out.append(f"path {path_id}: needs a title, entry, expect and turns")
        for path in [s, *alternates]:
            for t in path.get("turns") or []:
                if t.get("who") == "bot" and t.get("text", "").count("?") > 1:
                    out.append(f"path {path.get('id')}: a bot turn asks more than one question")
                if "options_translation" in t and len(t["options_translation"] or []) != len(t.get("options") or []):
                    out.append(f"path {path.get('id')}: translate each option in order")
        for path in [s, *alternates]:
            sid = path.get("id")
            turns = path.get("turns") or []
            if writes_first and turns and turns[0].get("who") != "customer":
                out.append(f"scenario {sid}: on email and social channels the customer writes first; start with the customer")
            for t in turns:
                if t.get("card"):
                    if t.get("who") != "bot":
                        out.append(f"scenario {sid}: only agent turns show a card")
                    if not t.get("text"):
                        out.append(f"scenario {sid}: a card turn keeps a short text line, so the facts survive when the picture fails")
                    out.extend(card_problems(t["card"], f"scenario {sid}"))
                if t.get("who") != "bot":
                    continue
                if t.get("text", "").count("?") > 1:
                    out.append(f"scenario {sid}: a bot turn asks more than one question")
                options = t.get("options") or []
                if options and not 2 <= len(options) <= 5:
                    out.append(f"scenario {sid}: {len(options)} options; use 2 to 5")
                long = [o for o in options if len(str(o)) > 20]
                if long:
                    out.append(f"scenario {sid}: option labels over 20 characters: {', '.join(map(str, long))}")
                if t.get("progress") and not can_hide:
                    out.append(f"scenario {sid}: progress messages show on Web Chat and the Messaging SDK only")
                if t.get("hide_keyboard"):
                    if not options:
                        out.append(f"scenario {sid}: hide_keyboard needs options to tap")
                    elif not can_hide:
                        out.append(f"scenario {sid}: hide_keyboard works on Web Chat and the Messaging SDK only; other channels keep the message box")
    return out


def voice_problems(path: dict, voice_only: bool) -> list[str]:
    """A spoken turn must end in one short question until the last line, and never repeat itself."""
    out, asked = [], set()
    sid = path.get("id")
    bot = [t for t in path.get("turns") or [] if t.get("who") == "bot" and t.get("text")]
    for i, t in enumerate(bot):
        text = t["text"]
        if i < len(bot) - 1 and "?" not in text:
            out.append(f"scenario {sid}: on voice a turn with no question leaves a silence the caller fills; "
                       f"open the next question with it, unless it is a short hold line before a slow action: {text[:60]!r}")
        if len(text.split()) > VOICE_TURN_WORDS:
            out.append(f"scenario {sid}: a spoken turn over {VOICE_TURN_WORDS} words invites a cut-in: {text[:60]!r}")
        key = re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()
        if "?" in text and key in asked:
            out.append(f"scenario {sid}: a question repeated word for word; ask it again in fewer words: {text[:60]!r}")
        asked.add(key)
        if voice_only and t.get("options"):
            out.append(f"scenario {sid}: voice shows no buttons; say up to three choices in the question")
    return out


def channel_card(channels: list[str]) -> str:
    """One row per channel: what references/channel-features.md says it shows."""
    rows = []
    for name in channels:
        c = name.lower()
        rich = c.startswith(BUTTONS)
        if c.startswith("whatsapp"):
            quick = "up to 3 buttons; a list menu for 4 to 10 options"
        elif c.startswith(BUTTONS):
            quick = "buttons"
        elif any(channel_matches(c, p) for p, _, _ in QUICK_REPLY_LIMITS):
            limit = next(n for p, n, _ in QUICK_REPLY_LIMITS if channel_matches(c, p))
            chars = next(m for p, _, m in QUICK_REPLY_LIMITS if channel_matches(c, p))
            quick = f"buttons, up to {limit} of {chars} characters; past that, a plain list of the values to type back"
        else:
            quick = "plain list of the values to type back"
        chips = [
            ("Quick replies", quick),
            ("Typing", "can be hidden on an ask" if rich else "always open"),
            ("Who starts", "customer, no greeting" if is_social(c) or c.startswith(EMAIL) else "greeting, or customer with a start event"),
            ("Progress messages", "if turned on" if rich else "none"),
        ]
        if c.startswith(EMAIL):
            chips.append(("Each reply", "one email: answer, next step, one question"))
        rows.append(f"<div class='ch'><b>{e(name)}</b>" + "".join(
            f"<span class='cf'><i>{e(k)}</i> {e(v)}</span>" for k, v in chips) + "</div>")
    return "<h2>What these channels show</h2><div class='card'>" + "".join(rows) + "</div>"


CARD_WIDTH, CARD_HEIGHT = 480, 360
CARD_LIMITS = {"title": 26, "subtitle": 52, "status": 12, "label": 18, "value": 18, "cells": 6}
CARD_STATUS_COLOURS = (
    ("CANCEL", "#E5484D"), ("FAIL", "#E5484D"),
    ("HOLD", "#F5A524"), ("QUOTE", "#F5A524"), ("PENDING", "#F5A524"), ("OPEN", "#F5A524"), ("DELAY", "#F5A524"),
    ("TICKET", "#34B262"), ("PAID", "#34B262"), ("SAVED", "#34B262"), ("VOID", "#34B262"), ("REFUND", "#34B262"),
    ("ON TIME", "#34B262"), ("ISSUED", "#34B262"), ("CORRECTED", "#34B262"), ("OK", "#34B262"),
)


def card_problems(card: dict, where: str) -> list[str]:
    out = []
    if not card.get("alt"):
        out.append(f"{where}: a card needs `alt`, the words a screen reader and the text fallback use")
    if card.get("src"):
        return out
    cells = card.get("cells") or []
    if len(cells) > CARD_LIMITS["cells"]:
        out.append(f"{where}: {len(cells)} card cells; the card shows 6")
    for field in ("title", "subtitle", "status"):
        if len(str(card.get(field) or "")) > CARD_LIMITS[field]:
            out.append(f"{where}: card {field} over {CARD_LIMITS[field]} characters")
    for label, value in cells:
        if len(str(label)) > CARD_LIMITS["label"] or len(str(value)) > CARD_LIMITS["value"]:
            out.append(f"{where}: card cell '{label}' over {CARD_LIMITS['label']} characters")
    return out


def card_status_colour(status: str) -> str:
    upper = status.upper()
    return next((colour for key, colour in CARD_STATUS_COLOURS if key in upper), "#8A9099")


def card_svg(card: dict) -> str:
    ink, muted = "#2F3238", "#7A7F87"
    width = CARD_WIDTH
    cells = (card.get("cells") or [])[:CARD_LIMITS["cells"]]
    height = min(CARD_HEIGHT, 112 + max((len(cells) + 1) // 2, 1) * 76)
    status = str(card.get("status") or "").upper()
    parts = [f'<rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="12" fill="#FFFFFF" stroke="#E6E8EC"/>',
             f'<text x="24" y="46" font-size="24" font-weight="700" fill="{ink}">{e(str(card.get("title") or "–"))}</text>',
             f'<text x="24" y="72" font-size="14" fill="{muted}">{e(str(card.get("subtitle") or ""))}</text>']
    if status:
        pill = 24 + int(len(status) * 9.2)
        parts.append(f'<rect x="{width - 20 - pill}" y="24" width="{pill}" height="28" rx="14" fill="{card_status_colour(status)}"/>')
        parts.append(f'<text x="{width - 20 - pill / 2}" y="43" font-size="13" font-weight="700" fill="#FFFFFF" text-anchor="middle">{e(status)}</text>')
    parts.append(f'<line x1="24" y1="96" x2="{width - 24}" y2="96" stroke="#EEF0F2" stroke-width="1.5"/>')
    for i, (label, value) in enumerate(cells):
        x = 24 if i % 2 == 0 else width // 2 + 8
        y = 136 + (i // 2) * 76
        parts.append(f'<text x="{x}" y="{y}" font-size="13" font-weight="700" fill="{muted}">{e(str(label).upper())}</text>')
        parts.append(f'<text x="{x}" y="{y + 28}" font-size="20" font-weight="600" fill="{ink}">{e(str(value) or "–")}</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img" aria-label="{e(str(card.get("alt") or ""))}" '
            f'font-family="Montserrat, Arial, sans-serif">' + "".join(parts) + "</svg>")


def card_html(card: dict) -> str:
    image = card.get("data") or card.get("src")
    if image:
        body = f"<img src='{e(str(image))}' alt='{e(str(card.get('alt') or ''))}'>"
    else:
        body = card_svg(card)
    return f"<div class='cardimg'>{body}<div class='cardcap'>Image card: {e(str(card.get('alt') or ''))}</div></div>"


def embed_cards(design: dict, base: pathlib.Path) -> None:
    for scenario in design.get("scenarios") or []:
        for path in [scenario, *(scenario.get("paths") or [])]:
            for turn in path.get("turns") or []:
                card = turn.get("card") or {}
                src = card.get("src")
                if src and not str(src).startswith(("http", "data:")):
                    file = (base / src).resolve()
                    if file.is_file():
                        card["data"] = "data:image/png;base64," + base64.b64encode(file.read_bytes()).decode()


def bubble(turn: dict, channel: str, index: str, translation_language: str, email: bool = False) -> str:
    who = turn.get("who")
    speaker = {"customer": "Customer email" if email else "Customer", "system": "System"}.get(who, "Reply email" if email else "Agent")
    if who == "bot" and turn.get("progress"):
        speaker = "Progress message"
    turn_class = (who or "") + (" prog" if turn.get("progress") else "")
    parts = []
    if turn.get("text"):
        original = e(turn["text"]).replace("\n", "<br>")
        parts.append(f"<div class='original'>{original}</div>")
    if turn.get("image"):
        parts.append(f"<div class='img'>Photo: {e(turn['image'])}</div>")
    if turn.get("card"):
        parts.append(card_html(turn["card"]))
    options = turn.get("options") or []
    if who != "system" and options:
        style = quick_reply_style(channel, options)
        chips = "".join(f"<span>{e(o)}</span>" for o in options)
        if style == "buttons":
            parts.append(f"<div class='opts'>{chips}</div>")
            if turn.get("hide_keyboard") and channel.lower().startswith(BUTTONS):
                parts.append("<div class='img'>Typing off: tap an option</div>")
        elif style == "menu":
            rows = "".join(f"<li>{e(o)}</li>" for o in options)
            parts.append(f"<div class='menu'><b>List menu</b><ul>{rows}</ul></div>")
        else:
            parts.append("<div class='list'>" + "<br>".join(e(str(o)) for o in options) + "</div>")
    translation = e(turn.get("translation") or "").replace("\n", "<br>")
    translated_options = "".join(f"<li>{e(label)}</li>" for label in turn.get("options_translation") or [])
    if translated_options:
        translation += f"<ol>{translated_options}</ol>"
    review_copy = f"<div class='translation'><span class='who'>{e(translation_language)}</span><div>{translation}</div></div>" if translation else ""
    return (f"<div class='t {e(turn_class)}' data-turn='{e(index)}'><div class='col'><div class='who'>{speaker}</div>"
            f"<div class='bub'>{''.join(parts)}{review_copy}</div>"
            f"<input class='tc' data-k='turn-{e(index)}' placeholder='Comment on this turn'></div></div>")


CSS = """
:root{--bg:#F9F9F9;--card:#fff;--ink:#0A0B0C;--mute:#737373;--line:#E6E6E6;--hover:#FAFAFA;
  --ok:#00543D;--okb:#E4EFEA;--warn:#8A5200;--warnb:#FCF0CC;--now:#146681;--nowb:#E1EEF3;--chip:#EFEFEF;
  --font:"Roobert","Inter",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.55 var(--font);-webkit-font-smoothing:antialiased}
a{color:var(--now);text-underline-offset:2px} b{font-weight:500} small,.mute{color:var(--mute)}
:focus-visible{outline:2px solid var(--now);outline-offset:2px;border-radius:4px}
header{padding:28px 0 0} .in{max-width:1152px;margin:0 auto;padding:0 16px}
.eyebrow{display:flex;align-items:center;gap:8px;color:var(--mute);font-size:13px;margin-bottom:10px}
.eyebrow svg{width:18px;height:18px;color:var(--ink)}
h1{margin:0;font-size:30px;line-height:1.2;font-weight:400;letter-spacing:-.02em}
.sub{margin:6px 0 20px;color:var(--mute);font-size:14px}
.bar{position:sticky;top:0;z-index:10;background:var(--bg);border-bottom:1px solid var(--line)}
.bar .in{display:flex;align-items:center;gap:12px}
.tabs{display:flex;gap:4px;overflow-x:auto;flex:1;scrollbar-width:none} .tabs::-webkit-scrollbar{display:none}
.tabs button{background:none;border:0;border-bottom:2px solid transparent;margin-bottom:-1px;color:var(--mute);font:inherit;font-weight:500;padding:10px 14px;cursor:pointer;white-space:nowrap}
.tabs button:hover{color:var(--ink)} .tabs button.on{color:var(--ink);border-bottom-color:var(--ink)}
.cnt{font-size:12px;color:var(--mute);white-space:nowrap}
#copy{font:inherit;font-size:13px;font-weight:500;color:var(--bg);background:var(--ink);border:1px solid var(--ink);border-radius:999px;padding:6px 16px;cursor:pointer;white-space:nowrap}
#copy:hover{opacity:.88} #copy.ok{color:var(--ok);background:var(--okb);border-color:transparent}
.pane{display:none} .pane.on{display:block} .wrap{max-width:1152px;margin:0 auto;padding:8px 16px 48px}
h2{font-size:18px;font-weight:500;letter-spacing:-.01em;margin:28px 0 12px}
.lead{margin:24px 0 0;max-width:820px;font-size:19px;line-height:1.5;letter-spacing:-.005em}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin:12px 0}
.label{font-size:12px;color:var(--mute);margin-bottom:4px}
.b{display:inline-flex;align-items:center;gap:6px;padding:2px 10px;border-radius:999px;font-size:12px;font-weight:500;white-space:nowrap;line-height:1.6}
.b::before{content:"";width:6px;height:6px;border-radius:50%;background:currentColor;flex:none}
.b.ok{background:var(--okb);color:var(--ok)} .b.now{background:var(--nowb);color:var(--now)} .b.warn{background:var(--warnb);color:var(--warn)} .b.mute{background:var(--chip);color:var(--mute)}
.sh{display:flex;gap:10px;align-items:center;flex-wrap:wrap} .sh h2{margin:0}
.chat{display:flex;flex-direction:column;gap:10px;margin:16px 0;max-width:640px}
.t{display:flex} .t.customer{justify-content:flex-end}
.col{max-width:78%;display:flex;flex-direction:column;gap:4px} .customer .col{align-items:flex-end}
.who{font-size:12px;color:var(--mute)}
.bub{padding:9px 13px;border-radius:14px;background:var(--chip)} .customer .bub{background:var(--ink);color:var(--bg)}
.t.system{justify-content:center} .system .bub{background:var(--card);border:1px solid var(--line)}
.translation{border-top:1px solid var(--line);margin-top:8px;padding-top:4px;font-size:13px}
.translation ol{margin:2px 0;padding-left:20px} .customer .translation .who{color:inherit}
.alternate{margin:20px 0;padding:12px 16px;border:1px solid var(--line);border-radius:12px}
.alternate summary{cursor:pointer;font-weight:500}
.opts{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px} .opts span{border:1px solid var(--line);border-radius:999px;padding:2px 12px;font-size:13px;background:var(--card);color:var(--ink)}
.img{font-style:italic;font-size:13px}
.cardimg{margin-top:8px;max-width:340px} .cardimg img,.cardimg svg{display:block;width:100%;height:auto;border-radius:12px;background:#fff}
.cardcap{font-size:12px;color:var(--mute);margin-top:4px}
.list{margin-top:8px}
.menu{margin-top:8px;border:1px solid var(--line);border-radius:10px;padding:6px 12px;background:var(--card)} .menu ul{margin:4px 0 0;padding-left:18px}
.prog .bub{background:transparent;border:1px dashed var(--line);color:var(--mute);font-style:italic;font-size:13px}
.ch{padding:8px 0;border-top:1px solid var(--line)} .ch:first-child{border-top:0} .ch b{display:block;margin-bottom:6px}
.cf{display:inline-block;background:var(--chip);border-radius:999px;padding:2px 10px;margin:0 6px 6px 0;font-size:13px} .cf i{font-style:normal;color:var(--mute)}
.tc{font:inherit;font-size:13px;border:1px dashed var(--line);border-radius:8px;padding:4px 10px;background:var(--card);width:300px;max-width:100%;color:var(--ink)}
.tc:placeholder-shown{color:var(--mute)} .tc:focus{border-style:solid;border-color:var(--mute);outline:none}
.ex{background:var(--okb);color:var(--ok);border-radius:8px;padding:10px 12px;font-size:13px;margin-top:4px}
.chg{background:var(--warnb);color:var(--warn);border-radius:8px;padding:8px 12px;font-size:13px;margin-top:10px}
.warn{background:var(--warnb);color:var(--warn);border-radius:12px;padding:12px 16px;margin:16px 0}
textarea.sc{width:100%;min-height:64px;margin-top:6px;font:inherit;border:1px solid var(--line);border-radius:8px;padding:10px 12px;background:var(--card);color:var(--ink);resize:vertical}
textarea.sc:focus{border-color:var(--mute);outline:none}
ul.nl{margin:0;padding-left:18px} ul.nl li{margin:4px 0}
@media (max-width:760px){header{padding-top:20px} h1{font-size:24px} .lead{font-size:17px} .col{max-width:92%}}
"""

JS = r"""
const KEY='ada-board:'+WORK+':r'+ROUND;
const fields=[...document.querySelectorAll('[data-k]')];
let saved={};try{saved=JSON.parse(localStorage.getItem(KEY)||'{}')}catch(_){}
const count=()=>fields.filter(f=>f.value.trim()).length;
const show=()=>{document.getElementById('n').textContent=count()+' comment'+(count()==1?'':'s')};
fields.forEach(f=>{const id=(f.closest('[data-sc]')||document.body).dataset.sc+'|'+f.dataset.k;f.dataset.id=id;
  if(saved[id])f.value=saved[id];
  f.addEventListener('input',()=>{saved[id]=f.value;try{localStorage.setItem(KEY,JSON.stringify(saved))}catch(_){};show()})});
show();
const tabs=[...document.querySelectorAll('.tabs button')];
function open(id){tabs.forEach(b=>b.classList.toggle('on',b.dataset.tab===id));
  document.querySelectorAll('.pane').forEach(p=>p.classList.toggle('on',p.id==='tab-'+id));
  try{history.replaceState(null,'','#'+id)}catch(_){}}
tabs.forEach(b=>b.addEventListener('click',()=>open(b.dataset.tab)));
if(location.hash&&document.getElementById('tab-'+location.hash.slice(1)))open(location.hash.slice(1));
function build(){
  const out=['Comments on "'+TITLE+'" (work: '+WORK+', round '+ROUND+')',''];
  const all=document.querySelector('[data-k=overall]').value.trim();
  if(all)out.push('Overall: '+all,'');
  document.querySelectorAll('[data-sc]').forEach(sec=>{
    const lines=[];
    const o=sec.querySelector('textarea.sc').value.trim();
    if(o)lines.push('  Overall: '+o);
    sec.querySelectorAll('[data-turn]').forEach(t=>{
      const c=t.querySelector('.tc').value.trim();
      if(c){const who=t.querySelector('.who').textContent.toLowerCase();
        const txt=(t.querySelector('.original,.img')?.textContent||'').trim().slice(0,70);
        lines.push('  Turn '+t.dataset.turn+' ('+who+': "'+txt+'"): '+c)}});
    if(lines.length)out.push(sec.dataset.title+':',...lines,'')});
  if(out.length<=2)out.push('No comments.');
  return out.join('\n').trim()+'\n'}
document.getElementById('copy').addEventListener('click',async()=>{
  const text=build();let ok=false;
  try{await navigator.clipboard.writeText(text);ok=true}catch(_){
    const ta=document.createElement('textarea');ta.value=text;document.body.appendChild(ta);ta.select();
    try{ok=document.execCommand('copy')}catch(_){}ta.remove()}
  const b=document.getElementById('copy');b.textContent=ok?'Copied':'Copy failed';b.classList.toggle('ok',ok);
  setTimeout(()=>{b.textContent='Copy comments';b.classList.remove('ok')},1600)});
"""


LOGO = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 439.11 447.37" fill="currentColor" role="img" aria-label="Ada">\n  <path d="M219.53-.08h0C73.31-.08-.05,130.39,0,216.37v231.02s99.19,0,99.19,0c0-121.48,240.87-121.2,240.87,0,0,0,99.05,0,99.05,0v-230.84C439.11,130.39,365.76-.08,219.53-.08ZM219.6,316.69c-58.42.04-105.79-47.33-105.75-105.75.04-57.44,48.15-105.56,105.6-105.6,58.42-.04,105.79,47.33,105.75,105.75-.04,57.44-48.15,105.56-105.6,105.6Z"/>\n</svg>'


def js(value) -> str:
    """JSON for an inline script: `<`, `>` and `&` escaped so text cannot close the tag."""
    return json.dumps(value).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def render(design: dict, warnings: list[str]) -> str:
    channels = design.get("channels") or ["Web chat"]
    channel = str(channels[0])
    email = str(channels[0]).lower().startswith(EMAIL)
    translation_language = design.get("translation_language") or "English"
    notes = "".join(f"<li>{e(n)}</li>" for n in design.get("notes") or [])
    scenarios = design.get("scenarios") or []
    tabs = ["<button class='on' data-tab='overview'>Overview</button>"]
    panes = []
    for s in scenarios:
        sid = str(s.get("id", ""))
        tabs.append(f"<button data-tab='{e(sid)}'>{e(s.get('title', ''))}</button>")
        turns = "".join(bubble(t, channel, str(i), translation_language, email) for i, t in enumerate(s.get("turns") or [], 1))
        alternates = []
        for path in s.get("paths") or []:
            path_turns = "".join(
                bubble(t, channel, f"{path.get('id', '')}/{i}", translation_language, email)
                for i, t in enumerate(path.get("turns") or [], 1)
            )
            alternates.append(
                f"<details class='alternate'><summary>{e(path.get('title', ''))}</summary>"
                f"<p>{e(path.get('entry', ''))}</p><div class='chat'>{path_turns}</div>"
                f"<div class='ex'><b>Pass looks like:</b> {e(path.get('expect', ''))}</div></details>"
            )
        kind = s.get("kind", "edge")
        badge = {"main": "ok", "edge": "now"}.get(kind, "mute")
        changed = f"<div class='chg'><b>Changed:</b> {e(s['changed'])}</div>" if s.get("changed") else ""
        panes.append(
            f"<section class='pane' id='tab-{e(sid)}' data-sc='{e(sid)}' data-title='{e(s.get('title', ''))}'><div class='wrap'>"
            f"<div class='sh'><h2>{e(s.get('title', ''))}</h2><span class='b {badge}'>{e(kind)}</span></div>{changed}"
            f"<div class='chat'>{turns}</div>"
            f"<div class='ex'><b>Pass looks like:</b> {e(s.get('expect', ''))}</div>"
            f"{''.join(alternates)}"
            f"<div class='card'><div class='label'>Comment on this whole scenario</div>"
            f"<textarea class='sc' data-k='scenario' placeholder='Write a comment'></textarea></div></div></section>")
    warn = ("<div class='warn'><b>Check these board fields:</b><ul class='nl'>"
            + "".join(f"<li>{e(w)}</li>" for w in warnings) + "</ul></div>") if warnings else ""
    work, title = design.get("work", ""), design.get("title", "Design board")
    rnd = design["round"] if isinstance(design.get("round"), int) else 1
    overview = (
        f"<section class='pane on' id='tab-overview'><div class='wrap'>{warn}"
        f"<p class='lead'>{e(design.get('goal', ''))}</p>{channel_card([str(c) for c in channels])}"
        + (f"<h2>Notes</h2><div class='card'><ul class='nl'>{notes}</ul></div>" if notes else "")
        + "<h2>Overall comment</h2><div class='card'><div class='label'>Comment on the whole board</div>"
        "<textarea class='sc' data-k='overall' placeholder='Write a comment'></textarea></div>"
        "<p class='mute'>Press Copy comments, paste into chat, or say \"approved\" to build it.</p></div></section>")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}</title><style>{CSS}</style></head><body>
<header><div class="in"><div class="eyebrow">{LOGO}<span>Design board</span></div><h1>{e(title)}</h1>
<p class="sub">Round {e(str(rnd))} · {e(', '.join(channels))} · {e(work)}</p></div></header>
<div class="bar"><div class="in"><nav class="tabs">{''.join(tabs)}</nav><span class="cnt" id="n">0 comments</span>
<button id="copy" type="button">Copy comments</button></div></div>
{overview}{''.join(panes)}
<script>const WORK={js(work)},ROUND={js(rnd)},TITLE={js(title)};{JS}</script></body></html>"""


def show(path: pathlib.Path) -> None:
    """Reload the board's tab if a browser already has it open, else open it once."""
    url = path.as_uri()
    if sys.platform != "darwin":
        webbrowser.open(url)
        return
    chrome = f'''
tell application "Google Chrome"
  repeat with w in windows
    set i to 0
    repeat with t in tabs of w
      set i to i + 1
      if (URL of t) starts with "{url}" then
        tell t to reload
        set active tab index of w to i
        set index of w to 1
        activate
        return "found"
      end if
    end repeat
  end repeat
end tell
return "none"'''
    safari = f'''
tell application "Safari"
  repeat with w in windows
    repeat with t in tabs of w
      if (URL of t) starts with "{url}" then
        set current tab of w to t
        do JavaScript "location.reload()" in t
        set index of w to 1
        activate
        return "found"
      end if
    end repeat
  end repeat
end tell
return "none"'''
    for app, script in (("Google Chrome", chrome), ("Safari", safari)):
        check = subprocess.run(["osascript", "-e", f'application "{app}" is running'], capture_output=True, text=True)
        if check.stdout.strip() != "true":
            continue
        run = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
        if run.stdout.strip() == "found":
            return
    subprocess.run(["open", str(path)], check=False)


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    instance, source = sys.argv[1], sys.argv[2]
    try:
        text = sys.stdin.read() if source == "-" else pathlib.Path(source).read_text()
        design = load(text)
    except (OSError, ValueError) as err:
        print(f"error: could not read a design block: {err}", file=sys.stderr)
        return 1
    warnings = problems(design)
    embed_cards(design, pathlib.Path.cwd() if source == "-" else pathlib.Path(source).resolve().parent)
    work = re.sub(r"[^a-z0-9-]+", "-", str(design.get("work", "board")).lower()).strip("-") or "board"
    boards = HOME / instance / "boards"
    boards.mkdir(parents=True, exist_ok=True)
    page = render(design, warnings)
    out = boards / f"{work}-r{design['round'] if isinstance(design.get('round'), int) else 1}.html"
    out.write_text(page)
    latest = boards / f"{work}.html"
    latest.write_text(page)
    show(latest)
    print(json.dumps({"board": str(latest), "round_copy": str(out), "scenarios": len(design.get("scenarios") or []), "warnings": warnings}))
    print("done", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
