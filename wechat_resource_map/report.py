# -*- coding: utf-8 -*-
r"""生成单文件离线 HTML 报告（内嵌 JS/CSS/数据）。

复用已验证脚本 build_resource_map_html.py 的交互式前端（暗色主题、
搜索/角色/品类筛选、人脉索引、群资源、事件档案），并做了通用化处理：
- 去除任何具体业务/真人/项目名；
- 内嵌数据时把 ``</`` 转义为 ``<\/``，防止提前闭合 <script> 标签。
"""
from __future__ import annotations

import html as html_mod
import json
from pathlib import Path
from typing import Any, Dict


class ReportRenderer:
    """HTML 报告渲染器。"""

    def render_html(self, resource_map: Dict[str, Any]) -> str:
        """渲染完整 HTML 字符串。"""
        meta = resource_map.get("meta", {})
        data_json = json.dumps(resource_map, ensure_ascii=False)
        # 防止数据中的 "</..." 破坏 <script>：在 JS 字符串/对象字面量里 \/ 等价于 /
        data_json_esc = data_json.replace("</", "<\\/")

        doc = _HTML_TEMPLATE
        doc = doc.replace("@GENERATED@", html_mod.escape(str(meta.get("generated", ""))))
        doc = doc.replace("@N_DB@", html_mod.escape(str(meta.get("n_db_records", 0))))
        doc = doc.replace("@N_PEOPLE@", html_mod.escape(str(meta.get("n_people", 0))))
        doc = doc.replace("@N_GROUPS@", html_mod.escape(str(meta.get("n_groups", 0))))
        doc = doc.replace("@DATA@", data_json_esc)
        return doc

    def write_html(self, resource_map: Dict[str, Any], out_path: Path) -> None:
        """渲染并写出 HTML。"""
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(self.render_html(resource_map), encoding="utf-8")


# ---------------------------------------------------------------------------
# HTML 模板（暗色主题，内嵌 CSS / JS）
# ---------------------------------------------------------------------------
_CSS = r"""
:root{--bg:#0d1117;--panel:#161b22;--panel2:#1c2230;--bd:#30363d;--fg:#e6edf3;--mut:#8b949e;
--acc:#58a6ff;--red:#f85149;--green:#3fb950;--amber:#d29922;--purple:#bc8cff;--teal:#39c5cf;}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);
font-family:-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;font-size:14px;line-height:1.55}
.wrap{max-width:1560px;margin:0 auto;padding:22px 24px 60px}
h1{font-size:24px;margin:0 0 4px}h2{font-size:17px;margin:22px 0 10px;border-left:3px solid var(--acc);padding-left:10px}
.sub{color:var(--mut);font-size:12px;margin-top:2px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:16px 0}
.stat{background:var(--panel);border:1px solid var(--bd);border-radius:10px;padding:13px 15px}
.stat .v{font-size:24px;font-weight:700;color:var(--acc)}.stat .l{color:var(--mut);font-size:12px;margin-top:2px}
.searchbar{position:sticky;top:0;z-index:20;background:linear-gradient(180deg,var(--bg) 80%,transparent);padding:12px 0 8px}
.searchbar input{width:100%;padding:11px 14px;font-size:14px;background:var(--panel2);border:1px solid var(--bd);
color:var(--fg);border-radius:9px;outline:none}
.searchbar input:focus{border-color:var(--acc)}
.tabs{display:flex;gap:6px;flex-wrap:wrap;margin:14px 0 10px}
.tab{background:var(--panel);border:1px solid var(--bd);color:var(--fg);padding:8px 16px;border-radius:8px;cursor:pointer;font-size:13px;user-select:none}
.tab.on{background:var(--acc);color:#06121f;border-color:var(--acc);font-weight:700}
.pane{display:none}.pane.on{display:block}
.chips{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0}
.chip{background:var(--panel);border:1px solid var(--bd);color:var(--mut);padding:4px 11px;border-radius:14px;cursor:pointer;font-size:12px;user-select:none}
.chip.on{background:var(--panel2);color:var(--fg);border-color:var(--acc)}
.badge{display:inline-block;padding:1px 8px;border-radius:10px;font-size:11px;font-weight:600;white-space:nowrap}
.tag{display:inline-block;background:#1b2735;border-left:2px solid var(--acc);padding:1px 7px;margin:2px 3px 0 0;border-radius:3px;color:#b9c7d6;font-size:11px}
.mut{color:var(--mut)}.small{font-size:12px}
.row{background:var(--panel);border:1px solid var(--bd);border-radius:9px;padding:10px 13px;margin:7px 0;cursor:pointer}
.row:hover{border-color:#3a4654}
.row .top{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.row .nm{font-weight:600;font-size:14px}
.row .meta{color:var(--mut);font-size:12px;margin-top:3px;display:flex;gap:12px;flex-wrap:wrap}
.row .detail{display:none;margin-top:9px;padding-top:9px;border-top:1px solid #21262d;font-size:12px;color:#c6d2df}
.row.open .detail{display:block}
.ev{background:#1b2735;border-left:2px solid var(--amber);padding:5px 8px;margin:4px 0;border-radius:4px;color:#d8d3c0;font-size:12px}
.catgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:10px}
.catcard{background:var(--panel);border:1px solid var(--bd);border-radius:9px;padding:13px;cursor:pointer}
.catcard:hover{border-color:var(--acc)}
.catcard .cname{font-weight:600;font-size:13px}
.catcard .ccnt{color:var(--acc);font-size:22px;font-weight:700;margin-top:4px}
.rolecard{display:flex;align-items:center;gap:10px;background:var(--panel);border:1px solid var(--bd);border-radius:9px;padding:11px 14px;margin:7px 0;cursor:pointer}
.rolecard:hover{border-color:var(--acc)}
.rolecard .rcnt{color:var(--acc);font-weight:700;font-size:16px;min-width:40px;text-align:right}
.bar-row{display:flex;align-items:center;gap:10px;margin:5px 0}
.bl{width:180px;color:var(--mut);font-size:12px;text-align:right;flex-shrink:0}
.bar-track{flex:1;height:13px;background:var(--panel2);border-radius:7px;overflow:hidden}
.bar{height:100%;background:linear-gradient(90deg,#1f6feb,#58a6ff);border-radius:7px}
.bn{width:44px;text-align:right;font-size:12px;color:var(--acc);flex-shrink:0}
.note{background:#2a2410;border:1px solid #6b5a14;border-radius:8px;padding:11px 13px;color:#e8d9a0;font-size:12px;margin:12px 0}
.hint{color:var(--mut);font-size:12px;margin:8px 0}
.eventcard{background:var(--panel);border:1px solid var(--bd);border-radius:10px;padding:16px;margin:12px 0}
.eventcard h3{margin:0 0 4px;font-size:16px}
.egoal{color:var(--mut);font-size:12px;margin:6px 0 12px}
.entry{border-left:2px solid var(--bd);padding:8px 0 8px 14px;margin:0 0 4px 6px;position:relative}
.entry::before{content:'';position:absolute;left:-5px;top:14px;width:8px;height:8px;border-radius:50%;background:var(--acc)}
.entry .who{font-weight:600;font-size:13px}
.entry .idn{color:var(--purple);font-size:12px;margin-left:6px}
.entry .said{color:#c6d2df;font-size:12px;margin:3px 0}
.entry .st{font-size:12px}.entry .st b{color:var(--amber)}
.entry .nx{font-size:12px;color:var(--green);margin-top:2px}
.countbar{color:var(--mut);font-size:12px;margin:8px 2px}
footer{color:var(--mut);font-size:11px;margin-top:30px;text-align:center}
"""

_JS = r"""
const D = window.RESOURCE_MAP;
const P = D.people, G = D.groups, EV = D.events, CATS = D.categories, ROLES = D.roles;
let q = '', tab = 'overview', activeRole = '', activeCat = '';

const ROLE_COLOR = {
  '医生/医疗':'#ff9b54','律师/法务':'#bc8cff','投资人/机构':'#d29922','供应链/采购':'#f85149',
  '工程师/技术':'#39c5cf','创始人/企业家':'#e6edf3','销售/渠道/市场':'#3fb950','设计/创意':'#58a6ff',
  '教师/学者':'#8b949e','校友':'#6e7681','政府/机构/协会':'#c9a2e8','公司/企业':'#e6edf3','个人/其他':'#6e7681'
};
function roleColor(r){return ROLE_COLOR[r]||'#6e7681';}
function esc(s){return (s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');}
function matchP(x){
  if(!q) return true;
  const hay = [x.name,x.nick,x.alias,x.company,x.phone,x.role,(x.cats||[]).join(' '),(x.groups||[]).join(' ')].join(' ').toLowerCase();
  return hay.includes(q.toLowerCase());
}
function matchG(g){
  if(!q) return true;
  const hay = [g.name,g.username,(g.cats||[]).join(' '),(g.key_members||[]).join(' ')].join(' ').toLowerCase();
  return hay.includes(q.toLowerCase());
}

function personHTML(x){
  const cats = (x.cats||[]).map(c=>`<span class="tag">${esc(c)}</span>`).join('');
  const meta = [];
  if(x.nick && x.nick!==x.name) meta.push('昵称:'+esc(x.nick));
  if(x.alias) meta.push('微信ID:'+esc(x.alias));
  if(x.company) meta.push('<span class="mut">公司:</span>'+esc(x.company));
  if(x.phone) meta.push('<span class="mut">手机:</span>'+esc(x.phone));
  if(x.last_active) meta.push('活跃:'+esc(x.last_active));
  meta.push('共同群:'+(x.group_count||0));
  const ev = (x.evidence||[]).map(e=>`<div class="ev">${esc(e.date)} ${esc(e.text)}</div>`).join('');
  const grp = (x.groups||[]).length ? `<div class="small mut">共同群：${(x.groups||[]).map(esc).join('、')}</div>` : '';
  return `<div class="row" onclick="this.classList.toggle('open')">
    <div class="top"><span class="nm">${esc(x.name)}</span>
      <span class="badge" style="background:${roleColor(x.role)}22;color:${roleColor(x.role)}">${esc(x.role)}</span>
    </div>
    <div class="meta">${meta.join(' <span class="mut">·</span> ')}</div>
    <div>${cats}</div>
    <div class="detail">${ev}${grp}</div>
  </div>`;
}

function renderPeople(){
  const el = document.getElementById('people-list');
  const arr = P.filter(x=>matchP(x) && (!activeRole||x.role===activeRole) && (!activeCat||(x.cats||[]).includes(activeCat)));
  arr.sort((a,b)=>((a.role!=='个人/其他')-(b.role!=='个人/其他')) || (b.group_count-a.group_count));
  document.getElementById('people-count').textContent = '匹配 '+arr.length+' 人' + (arr.length>400?'（已显示前 400）':'');
  el.innerHTML = arr.slice(0,400).map(personHTML).join('');
}

function renderGroupRow(g){
  const nm = g.name ? esc(g.name) : '<span class="mut">未命名群 <span class="small">('+esc((g.username||'').slice(0,10))+'…)</span></span>';
  const cats = (g.cats||[]).slice(0,4).map(c=>`<span class="tag">${esc(c)}</span>`).join('');
  const km = (g.key_members||[]).length ? '<div class="small mut">关键成员：'+esc((g.key_members||[]).join('、'))+'</div>' : '';
  const ev = (g.evidence||[]).map(e=>`<div class="ev">${esc(e)}</div>`).join('');
  return `<div class="row" onclick="this.classList.toggle('open')">
    <div class="top"><span class="nm">${nm}</span></div>
    <div class="meta"><span>成员 ${g.member_count||0}</span><span>消息 ${g.msg_count||0}</span><span>活跃 ${esc(g.last_date||'')}</span></div>
    <div>${cats}</div>
    <div class="detail">${km}${ev}</div>
  </div>`;
}
function renderGroups(){
  const el = document.getElementById('group-list');
  const arr = G.filter(g=>matchG(g) && (!activeCat||(g.cats||[]).includes(activeCat)));
  arr.sort((a,b)=>(b.msg_count||0)-(a.msg_count||0));
  document.getElementById('group-count').textContent = '匹配 '+arr.length+' 群';
  el.innerHTML = arr.map(renderGroupRow).join('');
}

function renderOverview(){
  const nP = P.length, nG = G.length, nE = EV.length;
  const withRole = P.filter(x=>x.role!=='个人/其他').length;
  const withCat = P.filter(x=>(x.cats||[]).length).length;
  const withEv = P.filter(x=>(x.evidence||[]).length).length;
  document.getElementById('ov-stats').innerHTML =
    `<div class="stat"><div class="v">${nP}</div><div class="l">真实人脉（已排除群成员缓存）</div></div>
     <div class="stat"><div class="v">${withRole}</div><div class="l">有明确商务/专业角色</div></div>
     <div class="stat"><div class="v">${withCat}</div><div class="l">有品类标签</div></div>
     <div class="stat"><div class="v">${withEv}</div><div class="l">有可读资源证据</div></div>
     <div class="stat"><div class="v">${nG}</div><div class="l">重点微信群</div></div>
     <div class="stat"><div class="v">${nE}</div><div class="l">对接事件档案</div></div>`;
  const cc = D.stats.cat_count || {};
  const total = P.length || 1;
  let h = '';
  Object.entries(cc).sort((a,b)=>b[1]-a[1]).forEach(([k,v])=>{
    const pct = Math.round(v/total*100);
    h += `<div class="bar-row"><span class="bl">${esc(k)}</span><div class="bar-track"><div class="bar" style="width:${pct}%"></div></div><span class="bn">${v}</span></div>`;
  });
  document.getElementById('ov-cats').innerHTML = h;
  const rc = D.stats.role_count || {};
  let h2 = '';
  Object.entries(rc).sort((a,b)=>b[1]-a[1]).forEach(([k,v])=>{
    h2 += `<div class="bar-row"><span class="bl">${esc(k)}</span><div class="bar-track"><div class="bar" style="width:${Math.round(v/total*100)}%"></div></div><span class="bn">${v}</span></div>`;
  });
  document.getElementById('ov-roles').innerHTML = h2;
  document.getElementById('ov-internal').innerHTML = D.internal.map(m=>
    `<div class="card" style="background:var(--panel);border:1px solid var(--bd);border-radius:9px;padding:11px;margin:7px 0">
      <div class="nm" style="font-weight:600">${esc(m.name)}</div>
      <div class="small mut">${esc(m.role)}</div></div>`).join('');
}

function renderCategories(){
  const el = document.getElementById('cat-grid');
  const cc = D.stats.cat_count || {};
  el.innerHTML = Object.entries(cc).sort((a,b)=>b[1]-a[1]).map(([k,v])=>{
    return `<div class="catcard" onclick="showCat('${esc(k)}')">
      <div class="cname">${esc(k)}</div><div class="ccnt">${v}</div>
      <div class="small mut">点开看该品类的人与群</div></div>`;
  }).join('');
}
function showCat(c){
  activeCat = c; document.getElementById('cat-active').textContent = '当前品类：'+c;
  const plist = P.filter(x=>(x.cats||[]).includes(c));
  const glist = G.filter(g=>(g.cats||[]).includes(c));
  document.getElementById('cat-people').innerHTML = '<h2>该品类下的人（'+plist.length+'）</h2>' + plist.slice(0,150).map(personHTML).join('');
  document.getElementById('cat-groups').innerHTML = '<h2>该品类下的群（'+glist.length+'）</h2>' + glist.map(renderGroupRow).join('');
}

function renderRoles(){
  const el = document.getElementById('role-grid');
  const rc = D.stats.role_count || {};
  el.innerHTML = ROLES.filter(r=>rc[r]).map(r=>{
    return `<div class="rolecard" onclick="showRole('${esc(r)}')">
      <span class="badge" style="background:${roleColor(r)}22;color:${roleColor(r)}">${esc(r)}</span>
      <span style="flex:1"></span><span class="rcnt">${rc[r]}</span></div>`;
  }).join('');
}
function showRole(r){
  document.getElementById('role-active').textContent = '当前角色：'+r;
  const plist = P.filter(x=>x.role===r);
  document.getElementById('role-people').innerHTML = '<h2>该角色的人（'+plist.length+'）</h2>' + plist.map(personHTML).join('');
}

function renderEvents(){
  const el = document.getElementById('event-list');
  el.innerHTML = EV.map(ev=>{
    const entries = (ev.entries||[]).map(en=>`
      <div class="entry">
        <div><span class="who">${esc(en.who)}</span><span class="idn">${esc(en.identity)}</span></div>
        <div class="said">${esc(en.said)}</div>
        <div class="st"><b>状态：</b>${esc(en.status)}</div>
        <div class="nx"><b>下一步：</b>${esc(en.next)}</div>
      </div>`).join('');
    return `<div class="eventcard">
      <h3>${esc(ev.title)}</h3><div class="small mut">${esc(ev.date)}</div>
      <div class="egoal">诉求：${esc(ev.goal)}</div>${entries}</div>`;
  }).join('');
}

function switchTab(t){
  tab = t;
  document.querySelectorAll('.tab').forEach(x=>x.classList.toggle('on', x.dataset.tab===t));
  document.querySelectorAll('.pane').forEach(x=>x.classList.remove('on'));
  document.getElementById('pane-'+t).classList.add('on');
  if(t==='people') renderPeople();
  if(t==='groups') renderGroups();
}

function buildChips(){
  let hr = '<span class="chip'+(activeRole===''?' on':'')+'" onclick="setRole(\'\')">全部角色</span>';
  ROLES.forEach(r=>{ if((D.stats.role_count||{})[r]) hr += `<span class="chip${activeRole===r?' on':''}" onclick="setRole('${esc(r)}')">${esc(r)}</span>`; });
  document.getElementById('role-chips').innerHTML = hr;
  let hc = '<span class="chip'+(activeCat===''?' on':'')+'" onclick="setCat(\'\')">全部品类</span>';
  CATS.forEach(c=>{ hc += `<span class="chip${activeCat===c?' on':''}" onclick="setCat('${esc(c)}')">${esc(c)}</span>`; });
  document.getElementById('cat-chips').innerHTML = hc;
  document.getElementById('gcat-chips').innerHTML = hc;
}
function setRole(r){activeRole=r;buildChips();renderPeople();}
function setCat(c){activeCat=c;buildChips();renderPeople();renderGroups();}

document.getElementById('q').addEventListener('input', function(e){
  q = e.target.value;
  renderPeople(); renderGroups();
});

renderOverview(); renderCategories(); renderRoles(); renderEvents(); renderPeople(); renderGroups(); buildChips();
"""

_HTML_TEMPLATE = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>微信资源地图 · 人脉 / 群 / 事件</title>
<style>{_CSS}</style></head>
<body><div class="wrap">

<h1>微信资源地图</h1>
<div class="sub">事实索引式 · 全部数据仅存本机 · 生成于 @GENERATED@ · 联系人记录 @N_DB@ 条，其中真实人脉 @N_PEOPLE@ 位</div>

<div class="searchbar"><input id="q" placeholder="搜索：姓名 / 备注 / 微信ID / 公司 / 手机号 / 品类 / 群名 / 角色 …"></div>

<div class="tabs">
  <div class="tab on" data-tab="overview" onclick="switchTab('overview')">总览</div>
  <div class="tab" data-tab="people" onclick="switchTab('people')">人脉索引</div>
  <div class="tab" data-tab="category" onclick="switchTab('category')">按品类</div>
  <div class="tab" data-tab="role" onclick="switchTab('role')">按角色</div>
  <div class="tab" data-tab="groups" onclick="switchTab('groups')">微信群</div>
  <div class="tab" data-tab="events" onclick="switchTab('events')">事件档案</div>
</div>

<div id="pane-overview" class="pane on">
  <h2>概览</h2>
  <div class="stats" id="ov-stats"></div>
  <div class="note"><b>关于口径：</b>微信会把加过的所有群成员都写进本地库（数量远大于真实好友），本图只收录<b>真实人脉 @N_PEOPLE@ 位</b>（有备注 / 聊过 / 单聊过，且已剔除内部名单）。角色为<b>规则初判</b>（依据备注/昵称里的身份词），品类标签来自聊天关键词，均可人工校正。群名已尽力补全，个别已退群/未同步的显示「未命名群」。</div>
  <h2>品类分布（按人，一人可多类）</h2><div id="ov-cats"></div>
  <h2>角色分布</h2><div id="ov-roles"></div>
  <h2>已剥离：内部名单（非外部人脉）</h2>
  <div class="hint">配置在 config.yaml 的 internal_members 名单，不属于「手里的外部人脉」，单列于此，不进入上方索引。</div>
  <div id="ov-internal" style="display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:10px"></div>
</div>

<div id="pane-people" class="pane">
  <h2>人脉索引</h2>
  <div class="hint">按角色筛选：</div><div class="chips" id="role-chips"></div>
  <div class="hint">按品类筛选：</div><div class="chips" id="cat-chips"></div>
  <div class="countbar" id="people-count"></div>
  <div id="people-list"></div>
</div>

<div id="pane-category" class="pane">
  <h2>按品类找资源</h2>
  <div class="hint">点一个品类，下钻该类下的人和群。</div>
  <div class="catgrid" id="cat-grid"></div>
  <div class="countbar" id="cat-active"></div>
  <div id="cat-people"></div>
  <div id="cat-groups"></div>
</div>

<div id="pane-role" class="pane">
  <h2>按角色找资源</h2>
  <div class="hint">区分投资人 / 供应链 / 医生 / 律师 / 工程师 / 创始人 / 销售渠道 / 校友 / 机构 等角色。</div>
  <div id="role-grid"></div>
  <div class="countbar" id="role-active"></div>
  <div id="role-people"></div>
</div>

<div id="pane-groups" class="pane">
  <h2>微信群资源</h2>
  <div class="hint">按品类筛选：</div><div class="chips" id="gcat-chips"></div>
  <div class="countbar" id="group-count"></div>
  <div id="group-list"></div>
</div>

<div id="pane-events" class="pane">
  <h2>事件档案（对接记录）</h2>
  <div class="hint">记录某次对接（找供应商 / 融资 / 找医生 / 找律师等）：谁回复了、说了什么、进展到哪、下一步问什么。可随时回来翻。</div>
  <div id="event-list"></div>
</div>

<footer>数据来源：本机微信本地库（已解密） · 仅存本机，不联网</footer>
</div>
<script>
window.RESOURCE_MAP = @DATA@;
{_JS}
</script></body></html>"""
