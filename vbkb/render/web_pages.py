"""Web pages: start page with heartbeat and faults, lists, activity, general and the web
page of
the dossier `_Project.html`.

Shape as in the recording of the old program (decision "shape of the web pages as in the
recording"): layout, style and script of the pages, the arrangement of the files by
folder, the
tabs of the dossier. The only template was the output of the recording.

Pure: all inputs come as values, every page is a text; the time of an overview page
("created ...") is passed in. The pages are self-contained (style and script embedded),
need no address on the network and store nothing in the browser. No script sets texts
from
files of the scan computer as HTML; they are set as text.

Links to originals (deliberate deviation from the recording): the web page of the
dossier carries in its script, for every link, the path below the root of the file store
(`data_rel_path`). Opened via `file:`, the link applies as it stands in the HTML; via
`http(s):` it points to the same web server under `DATA_LOCATION` (`/daten/<path>`). No
setting.

The page "AI quota" consists of the core part in the
fixed
format and below it the display of the AI connector as it delivers it (deliberate
deviation
from the recording: only the connector knows fill level and consumption).

The part "Night run" of the start page reads the reconcile file of the
check
program (`reconcile_report`); it appears only if the caller orders it with `NightRun`.
"""

import enum
import html
import json
import re
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from vbkb import domain
from vbkb.base import rel_path_text
from vbkb.render import document_index, reconcile_report, wording
from vbkb.rules import document_rule

# Variable of the heartbeat; the store writes under the same name (`storage.web_folder`),
# the layers must not call each other — a test keeps them equal.
STATE_VARIABLE = "VBKB_STATE"
ICON_DEFAULT = "📁"
ICON_ACTIVITY = "📈"
ICON_FOLDER = "📁"
ICON_AI = "🤖"


@dataclass(frozen=True)
class Names:
    """The file names the pages link to. Only the store knows file names; whoever builds the
    pages passes them in."""

    start_page: str
    activity: str
    case_page: str
    state: str


# --- Shared ---------------------------------------------------------------------------------

# Style of the overview pages (start page, lists, activity, general), as in the recording.
_STYLE = """
:root{--bg:#f7f8fa;--fg:#1f2430;--mut:#5b6472;--card:#fff;--line:#e4e7ec;--acc:#1f6feb}
:root{--open:#a35a00;--fix:#1a7f3c;--red:#b42318}
*{box-sizing:border-box} body{margin:0;font:15px/1.5 -apple-system,Segoe UI,Roboto,Arial,sans-serif;background:var(--bg);color:var(--fg)}
.wrap{max-width:1100px;margin:0 auto;padding:24px}
h1{font-size:22px;margin:0 0 2px} .sub{color:var(--mut);margin:0 0 20px;font-size:13px}
a{color:var(--acc);text-decoration:none} a:hover{text-decoration:underline}
.back{display:inline-block;font-size:15px;font-weight:600;color:var(--acc);border:1px solid var(--acc);border-radius:8px;padding:8px 16px;margin-bottom:18px}
.back:hover{background:var(--acc);color:#fff;text-decoration:none}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin-bottom:24px}
.tile{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.tile .z{font-size:26px;font-weight:600} .tile .l{color:var(--mut);font-size:12px}
.bar{height:10px;background:var(--card);border:1px solid var(--line);border-radius:6px;overflow:hidden;margin:0 0 6px}
.bar-fill{height:100%;background:var(--acc);transition:width .3s}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px}
.card{display:block;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px;color:inherit}
.card:hover{border-color:var(--acc);text-decoration:none}
.card .ic{font-size:30px} .card .t{font-size:17px;font-weight:600;margin:8px 0 2px}
.card .d{color:var(--mut);font-size:13px}
h2.sec{font-size:15px;text-transform:uppercase;letter-spacing:.04em;color:var(--mut);border-bottom:1px solid var(--line);padding-bottom:6px;margin:26px 0 12px}
.filter{display:flex;flex-wrap:wrap;gap:8px 14px;align-items:center;margin-bottom:14px;font-size:13px}
.filter label{display:inline-flex;gap:5px;align-items:center;color:var(--mut)}
#search{flex:1;min-width:200px;padding:8px 11px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--fg);font-size:14px}
.day h3{font-size:13px;color:var(--mut);margin:18px 0 8px;font-weight:600}
.ev{display:grid;grid-template-columns:52px 210px 1fr auto;gap:10px;align-items:baseline;padding:7px 10px;border:1px solid var(--line);border-radius:8px;background:var(--card);margin-bottom:6px}
.ev .time{font-variant-numeric:tabular-nums;color:var(--mut);font-size:13px}
.badge{font-size:12px;font-weight:600;padding:2px 8px;border-radius:20px;white-space:nowrap;width:max-content}
.b-case_new{background:#e7f7ec;color:#1a7f3c} .b-case_supplement{background:#eaf1ff;color:#1f4fbf}
.b-deep_scan_requested{background:#fff3e0;color:#a35a00} .b-deep_scan_executed{background:#f0e9ff;color:#5b34c0}
.ev .det{color:var(--mut);font-size:13px}
.migration{border:2px solid #d4a017;border-radius:10px;background:var(--card);padding:14px 16px;margin-bottom:24px}
.migration h2{margin:0 0 6px;font-size:17px} .migration p{margin:0 0 10px;font-size:13px;color:var(--mut)}
.migration td code{font-size:12px}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden}
th,td{text-align:left;padding:8px 12px;border-bottom:1px solid var(--line);font-size:14px}
th{background:#eef1f5;cursor:pointer;user-select:none;font-size:12px;text-transform:uppercase;letter-spacing:.03em;color:var(--mut)}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums} tr:last-child td{border-bottom:none}
.empty{color:var(--mut);font-style:italic;padding:10px 0}
footer{color:var(--mut);font-size:12px;margin-top:28px;text-align:center}
#state{margin:6px 0 20px;font-size:14px} #state p{margin:0}
#state .st-red{color:var(--red);font-weight:600} #state .st-empty{color:var(--mut)}
#state h2{font-size:17px;margin:12px 0 6px}
#state ul{list-style:none;margin:0;padding:0} #state li{white-space:pre-line;margin:0 0 4px}
#state .st-open{color:var(--open)} #state .st-fixed{color:var(--fix)}
#state h3{font-size:15px;margin:14px 0 6px} #state h4{font-size:13px;margin:10px 0 4px}
#state h4.nr-important{color:var(--red)} #state h4.nr-hint{color:var(--mut)}
.st-button{font:inherit;font-size:13px;padding:4px 12px;border:1px solid var(--line);border-radius:16px;background:var(--card);color:var(--fg);cursor:pointer}
.st-button.on{background:var(--acc);border-color:var(--acc);color:#fff}
#state details{margin:0 0 6px} #state summary{cursor:pointer;font-weight:600}
#state li.nr-important{border-left:3px solid var(--red);padding-left:8px}
#state li.nr-hint{border-left:3px solid var(--line);padding-left:8px}
#state .nr-identifier{font-weight:600} #state .nr-more{color:var(--mut);font-size:12px}
#state .nr-new{font-size:11px;font-weight:600;margin-left:6px;padding:0 6px;border-radius:10px;background:var(--acc);color:#fff}
@media (prefers-color-scheme:dark){:root{--bg:#0f1319;--fg:#e6e9ef;--mut:#8a93a3;--card:#171c24;--line:#2a313c;--acc:#5b9bff}
 :root{--open:#e0a75f;--fix:#5fd48b;--red:#ff7b72}
 th{background:#1e242e}
 .b-case_new{background:#123723;color:#5fd48b} .b-case_supplement{background:#14274d;color:#8fb4ff}
 .b-deep_scan_requested{background:#3a2a10;color:#e0a75f} .b-deep_scan_executed{background:#2a1f4d;color:#b79bff}}
"""  # noqa: E501


def _e(value: object) -> str:
    return html.escape(str(value), quote=True)


def _search_text(*texts: str) -> str:
    """Text for `data-search`. `lower` instead of `comparable`: it must equal what the page makes of
    the typed text, and `toLowerCase` leaves "ß" as it is."""
    return rel_path_text.normal(" ".join(texts).lower())


def _script_json(value: object) -> str:
    """JSON for a `<script>`: `<`, `>` and `&` as `\\u…`, so no text closes the element."""
    raw = json.dumps(value, ensure_ascii=False)
    for char, replace in (("<", "\\u003c"), (">", "\\u003e"), ("&", "\\u0026")):
        raw = raw.replace(char, replace)
    return raw.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def _lang() -> str:
    """The language as HTML `lang`: a country variant with a hyphen and the country in capitals
    (`en_gb` → `en-GB`)."""
    language, _, country = wording.language().partition("_")
    return f"{language}-{country.upper()}" if country else language


def _header(title: str, style: str) -> str:
    return (
        f'<!doctype html>\n<html lang="{_lang()}"><head><meta charset="utf-8">'
        '<meta name="viewport" '
        f'content="width=device-width, initial-scale=1"><title>{_e(title)}</title>'
        f"<style>{style}</style></head><body>"
    )


def _page(title: str, body: str) -> str:
    """An overview page: head with style, the content in `<div class="wrap">`."""
    return f'{_header(title, _STYLE)}<div class="wrap">{body}</div></body></html>'


def _script(trunk: str) -> str:
    return f"<script>\n{trunk.strip()}\n</script>"


def _create(parts: list[str], create: datetime | None) -> str:
    """The subline: parts joined with " · ", then "created <time>" if a time is given."""
    if create is not None:
        parts = [*parts, wording.text("web.create", time=wording.date_time(create))]
    return " · ".join(parts)


def _back(names: Names) -> str:
    back = wording.text("web.back")
    return f'<a class="back" href="{_e(_href(names.start_page))}">{_e(back)}</a>'


def page_name(kind: str, dossier_folder: str = "", page: str = "") -> str:
    """The file name of the list page of a source: `page`, otherwise dossier folder plus
    ".html",
    otherwise the type plus ".html"."""
    if page:
        return page
    return f"{dossier_folder or kind}.html"


def list_title(kind: str, dossier_folder: str = "") -> str:
    """Title of the tile and list of a source: the dossier folder ("Projekte"), otherwise the
    type."""
    return dossier_folder or kind


def _href(rel_path: str) -> str:
    """A relative link; only what splits a link is encoded."""
    for char, replace in (("%", "%25"), ("#", "%23"), ("?", "%3F"), ("\\", "/")):
        rel_path = rel_path.replace(char, replace)
    return rel_path


_URL_SECURE = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-._~/:")


# Location of the file store on the web server that shows the web folder (promise outward).
DATA_LOCATION = "/daten/"
_VOLUME = re.compile(r"[A-Za-z]:(?=/|$)")


def _encoding(path: str) -> str:
    """A path with `/` for an address: spaces, non-ASCII and what splits an address
    (`%`, `#`, `?`, `+` ...) as UTF-8 in `%XX`."""
    return "".join(
        char if char in _URL_SECURE else "".join(f"%{b:02X}" for b in char.encode("utf-8"))
        for char in path
    )


def file_address(path: str) -> str:
    """The `file:///` address of a path; spaces and non-ASCII characters encoded."""
    encoding = _encoding(path.replace("\\", "/"))
    if encoding.startswith("//"):
        return "file:" + encoding
    if encoding.startswith("/"):
        return "file://" + encoding
    return "file:///" + encoding


def data_rel_path(path: str) -> str:
    """The path below the root of the file store, encoded as in `file_address`: without
    drive (`P:`), without server and share of a network path, without leading `/`."""
    rel_path = path.replace("\\", "/")
    if rel_path.startswith("//"):
        parts = rel_path[2:].split("/", 2)
        rel_path = parts[2] if len(parts) == 3 else ""
    elif _VOLUME.match(rel_path):
        rel_path = rel_path[2:]
    return _encoding(rel_path.lstrip("/"))


def web_address(path: str) -> str:
    """The address of a path on the web server that shows the web folder: `/daten/<path>`."""
    return DATA_LOCATION + data_rel_path(path)


def case_text(count: int) -> str:
    """The line of the tile of a source: "n cases · searchable"."""
    if count == 1:
        return wording.text("web.start_page.a_case")
    return wording.text("web.start_page.cases", count=count)


def was_read_text(was_read: int, overall: int) -> str:
    """The line of the tile for free folders: "n of m folders read"."""
    return wording.text("web.start_page.was_read", was_read=was_read, overall=overall)


# --- Start page -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Tile:
    """A card of the start page: a source with a link to its list page. `type` is the
    title of the card (`list_title`)."""

    type: str
    page: str
    line: str
    icon: str = ""
    rank: int = 0


# As in the recording, without the part "Night run"; the wordings come as `T`.
_START_SCRIPT = """
(function(){
 var T=%(texts)s;
 var target=document.getElementById('state'), state=window.%(variable)s;
 function new_(tag,css_class,text){var e=document.createElement(tag);
  if(css_class)e.className=css_class; if(text!==undefined)e.textContent=text; return e;}
 function with_time(pattern,time){return pattern.split('{time}').join(time);}
 var time=state&&typeof state==='object'&&typeof state.time==='string'?Date.parse(state.time):NaN;
 var pulse=!(isNaN(time)||typeof state.time_text!=='string'||typeof state.alarm_min!=='number'
    ||!Array.isArray(state.incident));
 if(!pulse)target.appendChild(new_('p','st-red',T.missing));
 else target.appendChild(Date.now()-time>state.alarm_min*60000
  ?new_('p','st-red',with_time(T.quiet,state.time_text))
  :new_('p','st-time',with_time(T.last,state.time_text)));
 target.appendChild(new_('h2','',T.faults));
 var operation=new_('div','');
 target.appendChild(operation);
 operation.appendChild(new_('h3','',T.operation));
 if(!pulse)operation.appendChild(new_('p','st-empty',T.without_state));
 else if(!state.incident.length)operation.appendChild(new_('p','st-empty',T.none));
 else{var list=new_('ul','');
  state.incident.forEach(function(v){var fix=!!(v&&v.fix);
   var text=String((v&&v.text)||'');
   list.appendChild(new_('li',fix?'st-fixed':'st-open',(fix?'✓ ':'⚠ ')+text));
  });
  operation.appendChild(list);}
%(night)s})();
"""

# Part "Night run" (faults sheet 4.3) as in the recording, plus "Reset" of the filters;
# the wordings come as `N`. It hangs at the end of the start script, after the part "Operation".
_NIGHT_SCRIPT = """
 var N=%(texts)s, a=window.%(variable)s;
 function fill(m,w){
  return m.replace(/\\{(\\w+)\\}/g,function(x,n){return n in w?String(w[n]):x;});}
 function two(n){return (n<10?'0':'')+n;}
 var now=new Date(Date.now());
 var today=new Date(now.getFullYear(),now.getMonth(),now.getDate());
 function day(iso){var m=/^(\\d{4})-(\\d\\d)-(\\d\\d)/.exec(typeof iso==='string'?iso:'');
  return m?new Date(+m[1],m[2]-1,+m[3]):null;}
 function date(d){return fill(N.date,{d:two(d.getDate()),m:two(d.getMonth()+1),y:d.getFullYear()});}
 function days(d){return Math.round((today-d)/86400000);}
 function since(d){var n=days(d);
  return fill(N.since,{date:date(d),duration:n<1?N.since_today:n===1?N.since_a_day
   :fill(N.since_days,{count:n})});}
 var bar=new_('div','filter'), night=new_('div','');
 target.insertBefore(bar,operation); target.appendChild(night);
 var buttons=[[N.all,'all'],[T.operation,'operation'],[N.title,'night']].map(function(x){
  var k=new_('button','st-button',x[0]); k.type='button'; k.setAttribute('data-area',x[1]);
  k.addEventListener('click',function(){area(x[1]);}); bar.appendChild(k); return k;});
 function area(w){buttons.forEach(function(k){
   k.className='st-button'+(k.getAttribute('data-area')===w?' on':'');});
  operation.hidden=w==='night'; night.hidden=w==='operation';}
 area('all');

 night.appendChild(new_('h3','',N.title));
 var k=a&&typeof a==='object'?a.header:null;
 if(!(k&&typeof k==='object'&&day(k.begin)&&Array.isArray(a.findings))){
  night.appendChild(new_('p','st-empty',N.none_report));return;}
 if(days(day(k.begin))>1)night.appendChild(new_('p','st-red',
  fill(N.outage,{date:date(day(k.begin))})));
 var clock=/T(\\d\\d:\\d\\d)/.exec(k.begin), facts=[];
 if(typeof k.folder==='number')facts.push(fill(N.folder,{count:k.folder}));
 if(typeof k.dossiers==='number')facts.push(k.everything===false&&typeof k.dossier_all==='number'
  ?fill(N.dossier_selection,{count:k.dossiers,all:k.dossier_all}):fill(N.dossiers,{count:k.dossiers}));
 var header_line=new_('p','st-time');
 var title=fill(N.report_date,{time:date(day(k.begin))+(clock?', '+clock[1]:'')});
 if(typeof a.report==='string'&&/^Reconcile\\/Reconcile_\\d{4}-\\d\\d-\\d\\d\\.md$/.test(a.report)){
  var ref=new_('a','',title); ref.setAttribute('href',a.report);
  header_line.appendChild(ref);}
 else header_line.appendChild(new_('span','',title));
 if(facts.length)header_line.appendChild(new_('span','',' · '+facts.join(' · ')));
 night.appendChild(header_line);
 var not=k.not_check&&typeof k.not_check==='object'?k.not_check:{};
 Object.keys(not).forEach(function(type){
  var what=type===N.ledger_key?N.ledger:type;
  night.appendChild(new_('p','st-open',fill(N.not_check,{what:what,reason:not[type]})));});
 (Array.isArray(k.error)?k.error:[]).forEach(function(f){
  night.appendChild(new_('p','st-open',String(f)));});
 var old=parseInt(target.getAttribute('data-old-starting-at-days'),10);
 var all=a.findings.filter(function(b){return b&&typeof b==='object';}).map(function(b){
  return {identifier:String(b.identifier||''),important:b.weight==='important',
   sentence:String(b.sentence||''),
   type:String(b.type||''),extra:String(b.extra||''),since:day(b.since)||today,new:b.new===true};});
 var choice=new_('select',''); choice.id='nr-effect';
 [['important',N.only_important],['hint',N.only_hint],['all',N.all_findings]].forEach(function(x){
  var o=new_('option','',x[1]); o.value=x[0]; choice.appendChild(o);});
 choice.value='important';
 var starting_at=new_('input',''); starting_at.type='date'; starting_at.id='nr-since';
 var back=new_('button','st-button',N.back_set); back.type='button';
 var filter=new_('div','filter'), l1=new_('label','',N.effect+' ');
 var l2=new_('label','',N.new_since+' ');
 l1.appendChild(choice); l2.appendChild(starting_at);
 filter.appendChild(l1); filter.appendChild(l2); filter.appendChild(back);
 var content=new_('div','');
 if(all.length)night.appendChild(filter);
 night.appendChild(content);
 function ordering(x,y){return (y.important-x.important)||(y.since-x.since)
  ||(x.identifier<y.identifier?-1:x.identifier>y.identifier?1:0);}
 function line(b){var li=new_('li',b.important?'nr-important':'nr-hint');
  li.appendChild(new_('span','nr-identifier',b.identifier));
  li.appendChild(new_('span','nr-sentence',' '+b.sentence));
  if(b.new)li.appendChild(new_('span','nr-new',N.new));
  li.appendChild(new_('div','nr-more',[b.type,b.extra,since(b.since)].filter(Boolean).join(' · ')));
  return li;}
 function display(){
  content.textContent='';
  if(!all.length){content.appendChild(new_('p','st-empty',N.none_findings));return;}
  var w=choice.value, from=day(starting_at.value);
  var view=all.filter(function(b){return (w==='all'||(w==='important')===b.important)
   &&(!from||b.since>=from);}).sort(ordering);
  if(!view.length){content.appendChild(new_('p','st-empty',N.none_selection));return;}
  var young=view.filter(function(b){return days(b.since)<=old;});
  var older=view.filter(function(b){return days(b.since)>old;});
  [[true,N.important],[false,N.hints]].forEach(function(g){
   var part=young.filter(function(b){return b.important===g[0];}); if(!part.length)return;
   content.appendChild(new_('h4',g[0]?'nr-important':'nr-hint',g[1]));
   var row=[], per=Object.create(null);
   part.forEach(function(b){if(!per[b.identifier]){per[b.identifier]=[];row.push(b.identifier);}
    per[b.identifier].push(b);});
   row.forEach(function(kn){var bs=per[kn], d=new_('details','nr-group'), ul=new_('ul','');
    var n=bs.filter(function(b){return b.new;}).length;
    d.open=true;
    d.appendChild(new_('summary','',n?fill(N.group_new,{identifier:kn,count:bs.length,new:n})
     :fill(N.group,{identifier:kn,count:bs.length})));
    bs.forEach(function(b){ul.appendChild(line(b));}); d.appendChild(ul); content.appendChild(d);});
  });
  if(older.length){var d=new_('details','nr-old'), ul=new_('ul','');
   d.appendChild(new_('summary','',older.length===1?fill(N.older_a,{days:old})
    :fill(N.older_more,{count:older.length,days:old})));
   older.forEach(function(b){ul.appendChild(line(b));}); d.appendChild(ul);
   content.appendChild(d);}
 }
 choice.addEventListener('change',display); starting_at.addEventListener('change',display);
 starting_at.addEventListener('input',display);
 back.addEventListener('click',function(){choice.value='important';starting_at.value='';display();});
 display();
"""
_NIGHT_KEY = "web.night_run."


@dataclass(frozen=True)
class NightRun:
    """Part "Night run" of the start page: the name of the reconcile file (the store knows it)
    and
    from how many days on a hit stands folded as old (`reconcile.old_starting_at_days`)."""

    file: str
    old_starting_at_days: int

    def __post_init__(self) -> None:
        if self.old_starting_at_days < 0:
            raise ValueError(
                f"old_starting_at_days must not be negative: {self.old_starting_at_days}"
            )


def _night_script() -> str:
    texts: dict[str, str] = {
        key[len(_NIGHT_KEY) :]: template
        for key, template in wording.CORE.per_language[wording.language()].items()
        if key.startswith(_NIGHT_KEY)
    }
    texts["ledger"] = wording.text("reconcile.report.ledger")
    texts["ledger_key"] = reconcile_report.LEDGER
    return _NIGHT_SCRIPT % {
        "texts": _script_json(texts),
        "variable": reconcile_report.VARIABLE,
    }


def _card(page: str, icon: str, title: str, line: str) -> str:
    return (
        f'<a class="card" href="{_e(_href(page))}"><div class="ic">{_e(icon)}</div>'
        f'<div class="t">{_e(title)}</div><div class="d">{_e(line)}</div></a>'
    )


def start_page(
    *,
    names: Names,
    title: str,
    tiles: Iterable[Tile],
    days: int,
    locked: int = 0,
    create: datetime | None = None,
    ai_page: str | None = None,
    night_run: NightRun | None = None,
) -> str:
    """`index.html`: heading, place for heartbeat and faults (loads `_state.js`),
    subline with the time of the page, cards: first the activity, then (with `ai_page`, the
    name of the page "AI quota") the AI, then one per source by rank; below it the note
    on the blocklist.

    `locked`: number of folders in the blocklist; their names never appear on the page.
    `night_run`: with it the page also loads the reconcile file and shows under "Faults" the
    filters "All · Operation · Night run" and the part "Night run"; without it only
    operation.
    """
    texts = {
        "last": wording.text("state.last", time="{time}"),
        "quiet": wording.text("state.quiet", time="{time}"),
        "missing": wording.text("state.missing"),
        "none": wording.text("incident.none"),
        "without_state": wording.text("incident.without_state"),
        "faults": wording.text("web.start_page.faults"),
        "operation": wording.text("web.start_page.operation"),
    }
    script = _START_SCRIPT % {
        "texts": _script_json(texts),
        "variable": STATE_VARIABLE,
        "night": _night_script() if night_run else "",
    }
    manifests = [
        _card(
            names.activity,
            ICON_ACTIVITY,
            wording.text("web.start_page.activity_title"),
            wording.text("web.start_page.activity_text", days=days),
        )
    ]
    if ai_page:
        manifests.append(
            _card(
                ai_page,
                ICON_AI,
                wording.text("web.ai.title"),
                wording.text("web.ai.manifest"),
            )
        )
    manifests += [
        _card(k.page, k.icon or ICON_DEFAULT, k.type, k.line)
        for k in sorted(tiles, key=lambda k: k.rank)
    ]
    subline = _create([wording.text("web.start_page.subline")], create)
    files = [names.state]
    slot = '<div id="state"></div>'
    if night_run:
        files.append(night_run.file)
        slot = (
            f'<div id="state" data-old-starting-at-days="{int(night_run.old_starting_at_days)}'
            f'"></div>'
        )
    parts = [
        f"<h1>{_e(title)}</h1>",
        slot,
        *(f'<script src="{_e(_href(file))}" charset="utf-8"></script>' for file in files),
        _script(script),
        f'<p class="sub">{_e(subline)}</p>',
        f'<div class="cards">{"".join(manifests)}</div>',
    ]
    if locked:
        sentence = (
            wording.text("web.start_page.locked_a")
            if locked == 1
            else wording.text("web.start_page.locked_more", count=locked)
        )
        parts.append(f'<p class="sub">{_e(sentence)}</p>')
    return _page(wording.text("web.start_page.title"), "".join(parts))


# --- Page "AI quota" ------------------------------------------------------------------------


class AiCondition(enum.StrEnum):
    """How things stand with the AI, with priority in this order."""

    DISABLED = "disabled"
    LOGOUT = "logout"
    HALTED = "halted"
    RUNNING_NOT = "running_not"
    OK = "ok"


_CONDITION_TRIGGER = {
    AiCondition.DISABLED: domain.FaultTrigger.AI_FROM,
    AiCondition.LOGOUT: domain.FaultTrigger.LOGOUT,
    AiCondition.HALTED: domain.FaultTrigger.HALTED,
}


@dataclass(frozen=True)
class AiSession:
    """A running AI session: name of the dossier (empty for work without a dossier), category,
    step
    and start; what the session does not reveal is empty."""

    dossier: str
    category: domain.AiCategory | None = None
    step: domain.AiStep | None = None
    since: datetime | None = None


@dataclass(frozen=True)
class AiWait:
    """A refusal by the AI connector for a category: until when (empty: without time) and why."""

    category: domain.AiCategory
    until: datetime | None = None
    reason: str | None = None


@dataclass(frozen=True)
class AiRequest:
    """A pending dossier request: name of the dossier (otherwise the case, as requested), the
    text size of the core documents in KB (empty: not yet read in) and whether it waits."""

    dossier: str
    size_kb: int | None = None
    wait: AiWait | None = None


@dataclass(frozen=True)
class AiLegacy:
    """The dormant cases, when "prepare legacy" is on: filled, open, forecast."""

    filled: int
    open: int
    forecast: str


@dataclass(frozen=True)
class AiPage:
    """The core part of the page and the display of the connector.

    `condition` with `since` and `reason` of the fault; `connector`: name of the connector
    (empty: AI switched off); `maintenance`: the refusal for maintenance; `initial_fill`: the
    refusal for the category `legacy` while an initial fill of a resting case is open;
    `legacy`: empty while the resting cases never prepared rest; `display`: text of the
    connector, unread.
    """

    condition: AiCondition
    connector: str | None
    display: str = ""
    since: datetime | None = None
    reason: str | None = None
    run_end: Sequence[AiSession] = ()
    requests: Sequence[AiRequest] = ()
    maintenance: AiWait | None = None
    parties: int = 0
    initial_fill: AiWait | None = None
    legacy: AiLegacy | None = None


def ai_wait_text(wait: AiWait, now: datetime, key: str = "web.ai.wait") -> str:
    """ "waiting until 12:00: <reason>" or, without a time, "waiting: <reason>"; `key` names
    the text without a time, `<key>_until` the one with it."""
    reason = wording.shortened(wait.reason or wording.text("incident.without_reason"))
    if wait.until is None:
        return wording.text(key, reason=reason)
    time = wording.time_of_day(wait.until, now)
    return wording.text(f"{key}_until", time=time, reason=reason)


def _ai_condition_text(page: AiPage) -> str:
    if page.connector is None and page.since is None:
        return wording.text("web.ai.without_connector")
    trigger = _CONDITION_TRIGGER.get(page.condition)
    if trigger is not None and page.since is not None:
        return wording.incident_open(trigger, page.reason or "", page.since)
    if page.condition is AiCondition.RUNNING_NOT:
        return wording.text("web.ai.condition_running_not")
    return wording.text("web.ai.condition_ok")


def _ai_session_text(session: AiSession, now: datetime) -> str:
    parts = [
        session.dossier,
        wording.text(f"ai.category.{session.category.value}") if session.category else "",
        wording.text(f"ai.step.{session.step.value}") if session.step else "",
    ]
    if session.since is not None:
        time = wording.time_of_day(session.since, now)
        parts.append(wording.text("web.ai.since", time=time))
    return " · ".join(t for t in parts if t)


def _ai_display(display: str) -> str:
    """The display of the connector, escaped line by line: lines with "- " as a list
    under the line before, all others as a paragraph. Nothing in it is read."""
    parts: list[str] = []
    points: list[str] = []

    def list_close() -> None:
        if points:
            parts.append(f"<ul>{''.join(points)}</ul>")
            points.clear()

    for line in display.splitlines():
        if line.startswith("- "):
            points.append(f"<li>{_e(line[2:])}</li>")
            continue
        list_close()
        if line.strip():
            parts.append(f"<p>{_e(line)}</p>")
    list_close()
    return "".join(parts)


def ai_page(*, names: Names, page: AiPage, now: datetime) -> str:
    """`AI-Quota.html`: at the top the core part (condition, what is running, what comes next:
    requests with size and waiting time, maintenance, waiting legacy, state of the legacy),
    below it the display of the connector with its name, unread. Without a time for the page:
    it is rewritten only if the content changed. `now` is needed only for times of day
    ("12:00" today, "Thu 10:00")."""
    title = wording.text("web.ai.title")

    def section(key: str) -> str:
        return f'<h2 class="sec">{_e(wording.text(key))}</h2>'

    def paragraph(bold: str, remainder: str) -> str:
        return f"<p><b>{_e(bold)}</b>: {_e(remainder)}</p>"

    parts = [
        _back(names),
        f"<h1>{_e(title)}</h1>",
        f'<p class="sub">{_e(wording.text("web.ai.subline"))}</p>',
        f"<p>{_e(_ai_condition_text(page))}</p>",
        section("web.ai.running"),
    ]
    if page.run_end:
        parts += [f"<p>{_e(_ai_session_text(s, now))}</p>" for s in page.run_end]
    else:
        parts.append(f'<p class="empty">{_e(wording.text("web.ai.running_none"))}</p>')

    parts.append(section("web.ai.naechstes"))
    requests = wording.text("web.ai.requests")
    parts.append(paragraph(requests, wording.text("web.ai.open", count=len(page.requests))))
    points = []
    for request in page.requests:
        line = [request.dossier]
        if request.size_kb is not None:
            line.append(wording.text("web.ai.size", kb=request.size_kb))
        if request.wait is not None:
            line.append(ai_wait_text(request.wait, now))
        points.append(f"<li>{_e(' · '.join(line))}</li>")
    if points:
        parts.append(f"<ul>{''.join(points)}</ul>")
    maintenance = [wording.text("web.ai.parties", count=page.parties)]
    if page.maintenance is not None:
        maintenance.append(ai_wait_text(page.maintenance, now))
    parts.append(paragraph(wording.text("web.ai.maintenance"), " · ".join(maintenance)))
    if page.initial_fill is not None:
        initial_fill = ai_wait_text(page.initial_fill, now, "web.ai.initial_fill_wait")
        parts.append(f"<p>{_e(initial_fill)}</p>")
    if page.legacy is None:
        legacy = wording.text("web.ai.legacy_rests")
    else:
        legacy = wording.text(
            "web.ai.legacy_state",
            filled=page.legacy.filled,
            open=page.legacy.open,
            forecast=page.legacy.forecast,
        )
    parts.append(paragraph(wording.text("web.ai.legacy"), legacy))

    if page.connector is not None:
        name = wording.text("web.ai.connector", name=page.connector)
        parts.append(f'<h2 class="sec">{_e(name)}</h2>')
        parts.append(_ai_display(page.display))
    parts.append(f"<footer>{_e(wording.text('web.ai.fusszeile'))}</footer>")
    return _page(title, "".join(parts))


# --- Lists ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Column:
    """A column of the list from the config: header field, heading, whether it is a filter."""

    field: str
    title: str
    filter: bool = False


@dataclass(frozen=True)
class Line:
    """A case of the list. `ref`: path to the web page of the dossier, relative to the web
    folder;
    `values`: header fields of the dossier; `filed_under`: the folders above the case."""

    num: str
    name: str
    ref: str
    values: Mapping[str, str] = field(default_factory=dict)
    count_documents: int | None = None
    incorporated_until: str | None = None
    filed_under: str = ""


def dossier_ref(names: Names, dossier_folder: str, folder_name: str) -> str:
    """The link from the web folder to the web page of a dossier, e.g.
    `../Projekte/6436 Torfeldaue/<name of the case page>`."""
    return f"../{dossier_folder}/{folder_name}/{names.case_page}"


_LIST_SCRIPT = """
(function(){
 var status={}, search='';
 document.querySelectorAll('.f-st').forEach(function(c){status[c.value]=c.checked;
   c.addEventListener('change',function(){status[c.value]=c.checked;enabled();});});
 var s=document.getElementById('search');
 if(s)s.addEventListener('input',function(){search=s.value.toLowerCase().normalize('NFC');enabled();});
 function enabled(){
  document.querySelectorAll('tbody tr').forEach(function(r){
   var ok=(status[r.dataset.status]!==false)&&(!search||r.dataset.search.indexOf(search)>=0);
   r.style.display=ok?'':'none';});
 }
 document.querySelectorAll('th').forEach(function(th,i){
  th.addEventListener('click',function(){
   var tb=th.closest('table').querySelector('tbody');
   var lines=[].slice.call(tb.querySelectorAll('tr')); var num=th.classList.contains('num');
   th._asc=!th._asc;
   lines.sort(function(a,b){var x=a.children[i].textContent.trim(),y=b.children[i].textContent.trim();
    if(num){x=parseFloat(x)||0;y=parseFloat(y)||0;return th._asc?x-y:y-x;}
    return th._asc?x.localeCompare(y):y.localeCompare(x);});
   lines.forEach(function(z){tb.appendChild(z);});});
 });
})();
"""  # noqa: E501


def list_page(
    *,
    names: Names,
    kind: str,
    lines: Sequence[Line],
    columns: Sequence[Column] = (),
    create: datetime | None = None,
) -> str:
    """The searchable list of the cases of a source, in the given order: No., name
    as a link in a new tab, the columns of the config, number of documents, "Incorporated
    up to".
    `type`: title of the list. One checkbox per value of the filter column; the search
    finds No.,
    name, "Filed under" and the columns without a filter; a click on the column head sorts.
    "Filed under" is only there if a case of the list has a folder above it."""
    filter_column = next((s for s in columns if s.filter), None)
    with_folder = any(line.filed_under for line in lines)
    fixed = [wording.text("web.list.num"), wording.text("web.list.name")]
    if with_folder:
        fixed.append(wording.text("web.list.filed_under"))
    search_fields = fixed + [s.title for s in columns if not s.filter]
    together = (
        ", ".join(search_fields[:-1]) + wording.text("web.list.search_and") + search_fields[-1]
        if len(search_fields) > 1
        else search_fields[0]
    )
    header = "".join(f"<th>{_e(k)}</th>" for k in (*fixed, *(s.title for s in columns)))
    header += f'<th class="num">{_e(wording.text("web.list.documents"))}</th>'
    header += f"<th>{_e(wording.text('web.list.incorporated'))}</th>"
    body = []
    for line in lines:
        values = [line.values.get(s.field, "") for s in columns]
        folder = [line.filed_under] if with_folder else []
        search = _search_text(
            line.num,
            line.name,
            *folder,
            *(w for s, w in zip(columns, values, strict=True) if not s.filter),
        )
        filter_value = line.values.get(filter_column.field, "") if filter_column else ""
        cells = [
            f"<td>{_e(line.num)}</td>",
            f'<td><a href="{_e(_href(line.ref))}" target="_blank" rel="noopener">'
            f"{_e(line.name)}</a></td>",
            *(f"<td>{_e(w)}</td>" for w in (*folder, *values)),
            '<td class="num">'
            + ("" if line.count_documents is None else _e(line.count_documents))
            + "</td>",
            f"<td>{_e(line.incorporated_until or '')}</td>",
        ]
        body.append(
            f'<tr data-status="{_e(filter_value)}" data-search="{_e(search)}">{"".join(cells)}</tr>'
        )
    checkbox = ""
    if filter_column:
        value_per = dict.fromkeys(
            z.values.get(filter_column.field, "")
            for z in lines
            if z.values.get(filter_column.field)
        )
        checkbox = "".join(
            f'<label><input type="checkbox" class="f-st" value="{_e(w)}" checked> {_e(w)}</label>'
            for w in value_per
        )
    parts = [
        _back(names),
        f"<h1>{_e(kind)}</h1>",
        f'<p class="sub">{_e(_create([case_text(len(lines))], create))}</p>',
        f'<div class="filter"><input type="search" id="search" placeholder="'
        f'{_e(wording.text("web.list.search", fields=together))}">{checkbox}</div>',
        f"<table><thead><tr>{header}</tr></thead><tbody>{''.join(body)}</tbody></table>",
        _script(_LIST_SCRIPT),
    ]
    return _page(kind, "".join(parts))


# --- Activity -------------------------------------------------------------------------------


class ActivityType(enum.StrEnum):
    NEW = "new"
    SUPPLEMENT = "supplement"
    DEEP_SCAN = "deep_scan"


# Type of the event on the page (class and filter value as in the recording); "Deep scan
# requested" has a filter, but no event yet.
_TYPES_OF_PAGE = (
    "case_new",
    "case_supplement",
    "deep_scan_requested",
    "deep_scan_executed",
)
_PAGE_TYPE = {
    ActivityType.NEW: "case_new",
    ActivityType.SUPPLEMENT: "case_supplement",
    ActivityType.DEEP_SCAN: "deep_scan_executed",
}


@dataclass(frozen=True)
class Activity:
    """An event of the activity: a case was newly taken in, supplemented or read in depth."""

    time: datetime
    type: ActivityType
    dossier_id: str
    folder_name: str


def activity(attempts: Iterable[domain.Attempt], *, now: datetime, days: int) -> list[Activity]:
    """The events of the last `days` days from the attempts of the ledger, newest first.

    A successful attempt of type `case` is the first of its dossier → new, afterwards
    supplemented;
    a successful attempt of type `depth_case` is a deep scan. The end is what counts.
    """
    seen: set[str] = set()
    all_: list[Activity] = []
    for attempt in sorted(attempts, key=lambda v: v.id):
        if (
            attempt.type not in (domain.AttemptType.CASE, domain.AttemptType.DEPTH_CASE)
            or attempt.result is not domain.Result.OK
            or attempt.end is None
            or attempt.dossier_id is None
            or not isinstance(attempt.unit, domain.AttemptCase)
        ):
            continue
        if attempt.type is domain.AttemptType.DEPTH_CASE:
            kind = ActivityType.DEEP_SCAN
        else:
            kind = ActivityType.SUPPLEMENT if attempt.dossier_id in seen else ActivityType.NEW
            seen.add(attempt.dossier_id)
        all_.append(Activity(attempt.end, kind, attempt.dossier_id, attempt.unit.folder_name))
    limit = now - timedelta(days=days)
    return sorted((t for t in all_ if t.time >= limit), key=lambda t: t.time, reverse=True)


_ACTIVITY_SCRIPT = """
(function(){
 var types={}, search='';
 document.querySelectorAll('.f-type').forEach(function(c){types[c.value]=c.checked;
   c.addEventListener('change',function(){types[c.value]=c.checked;enabled();});});
 var s=document.getElementById('search');
 if(s)s.addEventListener('input',function(){search=s.value.toLowerCase().normalize('NFC');enabled();});
 function enabled(){
  document.querySelectorAll('.ev').forEach(function(ev){
   var ok=(types[ev.dataset.type]!==false)&&(!search||ev.dataset.search.indexOf(search)>=0);
   ev.style.display=ok?'':'none';});
  document.querySelectorAll('.day').forEach(function(t){
   t.style.display=t.querySelectorAll('.ev:not([style*="none"])').length?'':'none';});
 }
})();
"""


def activity_page(
    *,
    names: Names,
    events: Sequence[Activity],
    days: int,
    refs: Mapping[str, str] | None = None,
    create: datetime | None = None,
) -> str:
    """`Activity.html`: tiles with the figures, the timeline with search and filter by type,
    the events grouped by day, the newest day first, within it the newest first. Without
    events neither tiles nor timeline. `refs`: dossier ID → link to the dossier."""
    refs = refs or {}
    title = wording.text("web.activity.title")
    subline = _create([wording.text("web.activity.subline", days=days)], create)
    parts = [
        _back(names),
        f"<h1>{_e(title)}</h1>",
        f'<p class="sub">{_e(subline)}</p>',
    ]
    if not events:
        parts.append(f'<p class="empty">{_e(wording.text("web.activity.nothing"))}</p>')
        return _page(title, "".join(parts))
    figure = Counter(e.type for e in events)
    parts.append(
        '<div class="tiles">'
        + "".join(
            f'<div class="tile"><div class="z">{figure[kind]}</div>'
            f'<div class="l">{_e(wording.text(f"web.activity.figure_{kind.value}"))}</div></div>'
            for kind in ActivityType
        )
        + "</div>"
    )
    parts.append(f'<h2 class="sec">{_e(wording.text("web.activity.timeline"))}</h2>')
    parts.append(
        f'<div class="filter"><input type="search" id="search" placeholder="'
        f'{_e(wording.text("web.activity.search"))}">'
        + "".join(
            f'<label><input type="checkbox" class="f-type" value="{kind}" checked> '
            f"{_e(wording.text(f'web.activity.{kind}'))}</label>"
            for kind in _TYPES_OF_PAGE
        )
        + "</div>"
    )
    to_day: dict[str, list[Activity]] = {}
    for event in sorted(events, key=lambda e: e.time, reverse=True):
        to_day.setdefault(wording.date_text(event.time), []).append(event)
    for day, items in to_day.items():
        lines = []
        for e in items:
            kind = _PAGE_TYPE[e.type]
            name = _e(e.folder_name)
            if e.dossier_id in refs:
                name = f'<a href="{_e(_href(refs[e.dossier_id]))}" target="_blank">{name}</a>'
            lines.append(
                f'<div class="ev" data-type="{kind}" '
                f'data-search="{_e(_search_text(e.folder_name))}">'
                f'<span class="time">{e.time:%H:%M}</span><span class="badge b-{kind}">'
                f"{_e(wording.text(f'web.activity.{kind}'))}</span><span>{name}</span></div>"
            )
        parts.append(f'<div class="day"><h3>{_e(day)}</h3>{"".join(lines)}</div>')
    parts.append(_script(_ACTIVITY_SCRIPT))
    return _page(title, "".join(parts))


# --- General --------------------------------------------------------------------------------


@dataclass(frozen=True)
class FreeFolder:
    """A free folder without a dossier in the page "General"; full text and state come as text.
    `not_readable`: pairs (path, reason)."""

    name: str
    documents: int
    full_text: str
    state: str
    ref: str = ""
    not_readable: Sequence[tuple[str, str]] = ()


def general_page(*, names: Names, units: Sequence[FreeFolder]) -> str:
    """`General.html`: per free folder name, documents, full text, state; for unreadable files
    the block "Not readable (n)" with "path — reason" and the note about "try again". In the
    style of the overview pages (the recording has no such page)."""
    header = [wording.text(f"web.general.{s}") for s in ("name", "documents", "full_text", "state")]
    lines, not_readable = [], []
    for unit in units:
        name = _e(unit.name)
        if unit.ref:
            name = f'<a href="{_e(_href(unit.ref))}" target="_blank">{name}</a>'
        cells = [name, _e(unit.documents), _e(unit.full_text), _e(unit.state)]
        lines.append("<tr>" + "".join(f"<td>{z}</td>" for z in cells) + "</tr>")
        if unit.not_readable:
            points = "".join(
                f"<li>{_e(path)} — {_e(reason)}</li>" for path, reason in unit.not_readable
            )
            not_readable.append(
                f'<h2 class="sec">{_e(unit.name)}</h2><h3>'
                f"{_e(wording.text('web.general.not_readable', count=len(unit.not_readable)))}"
                f"</h3><ul>{points}</ul>"
                f"<p>{_e(wording.text('web.general.once_more', name=unit.name))}</p>"
            )
    title = wording.text("web.general.title")
    body = "".join(
        [
            _back(names),
            f"<h1>{_e(title)}</h1>",
            "<table><thead><tr>" + "".join(f"<th>{_e(k)}</th>" for k in header) + "</tr></thead>",
            "<tbody>" + "".join(lines) + "</tbody></table>",
            *not_readable,
        ]
    )
    return _page(title, body)


# --- Markdown -------------------------------------------------------------------------------

_WIKILINK = re.compile(r"\[\[([^\]|#]*)(?:[#|]([^\]]*))?\]\]")
_COMMENT = re.compile(r"%%.*?%%", re.DOTALL)
_CODE = re.compile(r"`([^`]+)`")
_REFERENCE = re.compile(r"&amp;(#\d+;)")  # `&#42;`, after escaping: a character without effect
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_ITALIC = re.compile(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])")
_HEADING = re.compile(r"(#{1,6})\s+(.*?)\s*#*\s*$")
_LIST = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")
_BOX = re.compile(r"^\[!(\w+)\][+-]?[ \t]*(.*)$")
_SEPARATOR = re.compile(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")


def _inline(line: str) -> str:
    line = _WIKILINK.sub(lambda t: t[2] if "|" in t[0] else t[1], line)
    pieces = _CODE.split(line)
    result = []
    for number, piece in enumerate(pieces):
        if number % 2:
            result.append(f"<code>{_e(piece)}</code>")
            continue
        masked = _REFERENCE.sub(r"&\1", _e(piece))
        masked = _BOLD.sub(r"<strong>\1</strong>", masked)
        result.append(_ITALIC.sub(r"<em>\1</em>", masked))
    return "".join(result)


def markdown_html(source: str) -> str:
    """A simple Markdown as HTML: headings, paragraphs, lists, tables, emphasis,
    callout boxes (`> [!type] Title` as a quote with bold type, as in the recording);
    wikilinks appear as text. Everything is escaped."""
    lines = _COMMENT.sub("", source.replace("\r\n", "\n")).split("\n")
    return _blocks(lines)


def _blocks(lines: Sequence[str]) -> str:
    output: list[str] = []
    paragraph: list[str] = []

    def paragraph_finish() -> None:
        if paragraph:
            output.append("<p>" + "<br>\n".join(_inline(z.strip()) for z in paragraph) + "</p>")
            paragraph.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            paragraph_finish()
        elif (hit := _HEADING.fullmatch(line.strip())) and line.lstrip().startswith("#"):
            paragraph_finish()
            level = len(hit[1])
            output.append(f"<h{level}>{_inline(hit[2])}</h{level}>")
        elif re.fullmatch(r"\s*([-*_])(\s*\1){2,}\s*", line):
            paragraph_finish()
            output.append("<hr>")
        elif line.lstrip().startswith(">"):
            paragraph_finish()
            end = _citation_end(lines, i)
            output.append(_citation([re.sub(r"^\s*> ?", "", z) for z in lines[i:end]]))
            i = end - 1
        elif "|" in line and i + 1 < len(lines) and _SEPARATOR.match(lines[i + 1]):
            paragraph_finish()
            end = i + 2
            while end < len(lines) and "|" in lines[end] and lines[end].strip():
                end += 1
            output.append(_table(lines[i], lines[i + 2 : end]))
            i = end - 1
        elif _LIST.match(line):
            paragraph_finish()
            end = _list_end(lines, i)
            points: list[tuple[str, bool]] = []  # (line, at a blank line)
            to_empty_line = False
            for z in lines[i:end]:
                if not z.strip():
                    points[-1] = (points[-1][0], True)
                    to_empty_line = True
                elif _LIST.match(z):
                    points.append((z, to_empty_line))
                    to_empty_line = False
            output.append(_list(points))
            i = end - 1
        else:
            paragraph.append(line)
        i += 1
    paragraph_finish()
    return "\n".join(output)


def _list_end(lines: Sequence[str], beginning: int) -> int:
    """The end of the list from `beginning`: list items and indented continuation lines; blank
    lines belong to it if a list item follows again (as in the recording)."""
    end = beginning
    while end < len(lines):
        line = lines[end]
        if _LIST.match(line) or (line.startswith("  ") and line.strip()):
            end += 1
            continue
        further = end
        while further < len(lines) and not lines[further].strip():
            further += 1
        if further == end or further == len(lines) or not _LIST.match(lines[further]):
            return end
        end = further
    return end


def _is_box(line: str) -> bool:
    return _BOX.match(re.sub(r"^\s*> ?", "", line).strip()) is not None


def _citation_end(lines: Sequence[str], beginning: int) -> int:
    """The end of the quote from `beginning`; callout boxes with only blank lines between them
    belong to one quote (as in the recording)."""
    end = beginning
    while end < len(lines) and lines[end].lstrip().startswith(">"):
        end += 1
    if not _is_box(lines[beginning]):
        return end
    while True:
        further = end
        while further < len(lines) and not lines[further].strip():
            further += 1
        if further == end or further == len(lines) or not _is_box(lines[further]):
            return end
        end = further
        while end < len(lines) and lines[end].lstrip().startswith(">"):
            end += 1


def _citation(lines: Sequence[str]) -> str:
    """A quote. Callout boxes as in the recording: per box a paragraph that begins with
    "<strong>type:</strong>" and the rest of the header line; the lines below stand raw
    (hyphens as text), only escaped and emphasized; a blank line begins a new paragraph."""
    if not lines or _BOX.match(lines[0].strip()) is None:
        return f"<blockquote>\n{_blocks(lines)}\n</blockquote>"
    paragraphs: list[list[str]] = []
    for line in lines:
        line = line.strip()
        if box := _BOX.match(line):
            remainder = line[box.end(1) + 1 :]
            paragraphs.append([f"<strong>{_e(box[1].lower())}:</strong>{_inline(remainder)}"])
        elif not line:
            paragraphs.append([])
        else:
            paragraphs[-1].append(_inline(line))
    content = "\n".join("<p>" + "\n".join(a) + "</p>" for a in paragraphs if a)
    return f"<blockquote>\n{content}\n</blockquote>"


def _cells(line: str) -> list[str]:
    line = line.strip().removeprefix("|").removesuffix("|")
    return [z.strip() for z in re.split(r"(?<!\\)\|", line)]


def _table(header: str, lines: Sequence[str]) -> str:
    html_header = "".join(f"<th>{_inline(z)}</th>" for z in _cells(header))
    html_lines = [
        "<tr>" + "".join(f"<td>{_inline(z)}</td>" for z in _cells(line)) + "</tr>" for line in lines
    ]
    return (
        f"<table><thead><tr>{html_header}</tr></thead><tbody>"
        + "".join(html_lines)
        + "</tbody></table>"
    )


_NUMBER_POINT = re.compile(r"(\d+)\.\s+(.*)")


def _list(points: Sequence[tuple[str, bool]]) -> str:
    """A list as in the recording: indentation under four spaces stays in the same flat
    list, only every four spaces creates a sublist; an item "- 1. ..." becomes its own
    numbered
    list in the item (`start` from a number other than 1). Blank lines between items do not
    end the list; an item directly before or after one (at a blank line) stands as its own
    paragraph `<li>\\n<p>…</p>\\n</li>`."""
    output: list[str] = []
    stack: list[tuple[int, str]] = []  # (level, tag)
    for line, at_empty_line in points:
        hit = _LIST.match(line)
        level, mark, content = len(hit[1].expandtabs(4)) // 4, hit[2], hit[3]
        day = "ol" if mark[0].isdigit() else "ul"
        while stack and level < stack[-1][0]:
            output.append(f"</li>\n</{stack.pop()[1]}>\n")
        if stack and level == stack[-1][0]:
            output.append("</li>\n")
        else:
            output.append(f"\n<{day}>\n" if stack else f"<{day}>\n")
            stack.append((level, day))
        point = _point(content)
        output.append(f"<li>\n<p>{point}</p>\n" if at_empty_line else f"<li>{point}")
    closing = [f"</li>\n</{day}>" for _, day in reversed(stack)]
    return "".join(output) + "\n".join(closing)


def _point(content: str) -> str:
    number = _NUMBER_POINT.fullmatch(content)
    if number is None:
        return _inline(content)
    start = "" if int(number[1]) == 1 else f' start="{int(number[1])}"'
    return f"\n<ol{start}>\n<li>{_inline(number[2])}</li>\n</ol>\n"


def _preformatted(source: str) -> str:
    return f'<pre class="raw">{_e(source)}</pre>'


# --- Web page of the dossier ----------------------------------------------------------------

# Badge per extension: class and label as in the recording; Office files open with
# the program protocol.
_WORKROOM = {
    "excel": ("ms-excel", {"xlsx", "xlsm", "xlsb", "xls", "csv"}),
    "word": ("ms-word", {"docx", "docm", "doc", "rtf"}),
    "ppt": ("ms-powerpoint", {"pptx", "pptm", "ppt"}),
}
_BADGE_TITLE = {"excel": "Excel", "word": "Word", "ppt": "PPT", "pdf": "PDF"}
_BADGE = {
    "pdf": "pdf",
    **{extension: kind for kind, (_, ends) in _WORKROOM.items() for extension in ends},
}

# Style of the web page of the dossier, as in the recording; plus the button "Copy path"
# and the preformatted block.
_DOSSIER_STYLE = """
:root{--bg:#f7f8fa;--fg:#1f2430;--mut:#5b6472;--card:#fff;--line:#e4e7ec;--acc:#1f6feb}
*{box-sizing:border-box} body{margin:0;font:15px/1.55 -apple-system,Segoe UI,Roboto,Arial,sans-serif;background:var(--bg);color:var(--fg)}
.wrap{max-width:900px;margin:0 auto;padding:24px}
h1{font-size:22px;margin:0 0 2px} .meta{color:var(--mut);font-size:13px;margin:0 0 12px}
a{color:var(--acc);text-decoration:none} a:hover{text-decoration:underline}
.tabs{position:sticky;top:0;background:var(--bg);display:flex;gap:6px;padding:10px 0;margin-bottom:14px;border-bottom:1px solid var(--line);z-index:5}
.tab{font-size:14px;font-weight:600;padding:8px 16px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--mut);cursor:pointer}
.tab.active{background:var(--acc);color:#fff;border-color:var(--acc)}
.view{display:none} .view.active{display:block}
.hub{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:6px 20px}
.hub h1{font-size:19px;margin:16px 0 6px} .hub h2{font-size:16px;margin:20px 0 8px;border-bottom:1px solid var(--line);padding-bottom:4px}
.hub h3{font-size:14px;margin:14px 0 6px;color:var(--mut)}
.hub table{width:100%;border-collapse:collapse;margin:10px 0;font-size:13px}
.hub th,.hub td{border:1px solid var(--line);padding:5px 8px;text-align:left;vertical-align:top}
.hub th{background:#eef1f5} .hub code{background:#eef1f5;padding:1px 4px;border-radius:4px;font-size:12px}
.hub blockquote{border-left:3px solid var(--acc);margin:10px 0;padding:2px 14px;background:#eaf1ff;border-radius:0 8px 8px 0}
.warn-link{margin:0 0 12px}
.warn-link button{width:100%;text-align:left;cursor:pointer;font:inherit;font-weight:600;
 padding:9px 14px;border:1px solid #e0a75f;border-left:4px solid #c15400;border-radius:8px;
 background:#fff6e8;color:#7a4a00}
.warn-link button:hover{background:#ffeed3}
.hint{margin:0 0 12px;padding:9px 14px;border:1px solid var(--line);border-left:4px solid var(--acc);
 border-radius:8px;background:#eaf1ff;font-size:14px;font-weight:600}
h2.sec{font-size:15px;text-transform:uppercase;letter-spacing:.04em;color:var(--mut);border-bottom:1px solid var(--line);padding-bottom:6px;margin:6px 0 10px}
#search{width:100%;padding:9px 12px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--fg);font-size:14px;margin-bottom:14px}
.grp{background:var(--card);border:1px solid var(--line);border-radius:10px;margin-bottom:10px;padding:2px 4px}
.grp>summary{cursor:pointer;padding:9px 12px;font-weight:600;font-size:14px} .grp .n{color:var(--mut);font-weight:400;font-size:12px}
.doc{display:flex;flex-wrap:wrap;align-items:center;gap:0 8px;padding:2px 14px;border-top:1px solid var(--line);font-size:13px}
.doc .kw{flex-basis:100%;color:var(--mut);font-size:12px;line-height:1.35;padding-bottom:2px}
.doc .without-kw{color:var(--mut);font-size:11px;font-style:italic}
.doc .app{font-size:10px;font-weight:600;color:var(--mut);border:1px solid var(--line);border-radius:4px;padding:0 5px}
.doc .app.b-excel{color:#1a7f3c;border-color:#1a7f3c} .doc .app.b-word{color:#1f4fbf;border-color:#1f4fbf}
.doc .app.b-pdf{color:#c0392b;border-color:#c0392b} .doc .app.b-ppt{color:#c15400;border-color:#c15400}
.doc .copy{font:inherit;font-size:10px;padding:0 5px;border:1px solid var(--line);border-radius:4px;background:var(--card);color:var(--mut);cursor:pointer} .raw{white-space:pre-wrap}
footer{color:var(--mut);font-size:12px;margin-top:28px;text-align:center}
@media (prefers-color-scheme:dark){:root{--bg:#0f1319;--fg:#e6e9ef;--mut:#8a93a3;--card:#171c24;--line:#2a313c;--acc:#5b9bff}
 .hub th,.hub code{background:#1e242e} .hub blockquote{background:#14274d}
 .warn-link button{background:#2e2312;border-color:#7a5320;border-left-color:#e0a75f;color:#e0a75f}
 .warn-link button:hover{background:#3a2c16}
 .hint{background:#14274d}
 .doc .app.b-excel{color:#5fd48b;border-color:#2f6f4a} .doc .app.b-word{color:#8fb4ff;border-color:#3a5a9f}
 .doc .app.b-pdf{color:#ff8a7a;border-color:#8f3a30} .doc .app.b-ppt{color:#e0a75f;border-color:#7a5320}}
"""  # noqa: E501
_DOSSIER_SCRIPT = """
(function(){
 document.querySelectorAll('.tab').forEach(function(t){
  t.addEventListener('click',function(){
   document.querySelectorAll('.tab').forEach(function(x){x.classList.remove('active');});
   document.querySelectorAll('.view').forEach(function(x){x.classList.remove('active');});
   t.classList.add('active');
   document.getElementById('view-'+t.dataset.view).classList.add('active');
   window.scrollTo(0,0);});
 });
 document.querySelectorAll('[data-goto]').forEach(function(b){
  b.addEventListener('click',function(){
   var t=document.querySelector('.tab[data-view="'+b.dataset.goto+'"]');
   if(t)t.click();});
 });
 var s=document.getElementById('search');
 if(s)s.addEventListener('input',function(){
  var q=s.value.toLowerCase().normalize('NFC');
  document.querySelectorAll('.doc').forEach(function(d){
   d.style.display=(!q||d.dataset.search.indexOf(q)>=0)?'':'none';});
  document.querySelectorAll('.grp').forEach(function(g){
   var view=g.querySelectorAll('.doc:not([style*="none"])').length;
   g.style.display=view?'':'none'; if(q)g.open=true;});
 });
 document.querySelectorAll('[data-path]').forEach(function(k){
  k.addEventListener('click',function(){var f=document.createElement('textarea');
   f.value=k.dataset.path; document.body.appendChild(f); f.select();
   document.execCommand('copy'); document.body.removeChild(f);});
 });
 var O=%(location)s;
 var D=%(data)s;
 if(/^https?:$/.test(location.protocol))document.querySelectorAll('a[href]').forEach(function(a){
  var w=D[a.getAttribute('href')]; if(typeof w==='string')a.setAttribute('href',O+w);});
})();
"""
# Deliberate deviation from the recording: the last lines carry for every link to
# an original the path below the root of the file store. Under `file:` the link stays
# as it stands in the HTML; under `http(s):` it points to the same web server under `/daten/<path>`.


def _header_and_text(markdown: str) -> tuple[dict[str, str], str]:
    """The header block of a page (`key: value`) and the text after it."""
    markdown = markdown.replace("\r\n", "\n")
    if not markdown.startswith("---\n"):
        return {}, markdown
    end = markdown.find("\n---", 4)
    if end < 0:
        return {}, markdown
    header = {}
    for line in markdown[4:end].split("\n"):
        key, separator, value = line.partition(":")
        if separator:
            header[key.strip()] = value.strip()
    remainder = markdown[end + 4 :]
    return header, remainder.split("\n", 1)[1] if "\n" in remainder else ""


def _header_value(value: str) -> str:
    """The value of a header field as text: without quotation; `null` and `~` empty."""
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1].strip()
    return "" if value in ("null", "~") else value


def _date(value: str | None) -> str | None:
    """A day of the header (`YYYY-MM-DD`, also with time) in the date form of the set language
    (`time.date`); empty, `null` or no day is `None`."""
    if not value or value == "null":
        return None
    try:
        day = date.fromisoformat(value.strip("'\" ")[:10])
    except ValueError:
        return None
    return wording.text("time.date", time=day)


def file_ref(path: str, extension: str) -> str:
    """How a link opens a file: Office files with the program protocol, everything else
    via the `file:///` address."""
    address = file_address(path)
    extension = extension.lower().lstrip(".")
    for log, extensions in _WORKROOM.values():
        if extension in extensions:
            return f"{log}:ofe|u|{address}"
    return address


def _file_line(
    files: Iterable[domain.ManifestEntry], loose: Collection[str]
) -> list[domain.ManifestEntry]:
    """The real files: what counts as a document (one copy of a content that lies only in the
    archive), without series members and mail attachments; same checksum once with the
    shortest
    path; without a checksum the file stays; sorted by path."""
    real = [
        d
        for d in document_rule.tally(files, loose)
        if d.series is None
        and (d.archive is not None or document_index.ARCHIVE_SEPARATOR not in d.rel_path)
    ]
    shortest: dict[str, domain.ManifestEntry] = {}
    for file in sorted(real, key=lambda d: (len(d.rel_path), d.rel_path.casefold(), d.rel_path)):
        if file.checksum:
            shortest.setdefault(file.checksum, file)
    keep = [d for d in real if not d.checksum or shortest[d.checksum] is d]
    return sorted(keep, key=lambda d: (d.rel_path.casefold(), d.rel_path))


def dossier_page(
    *,
    names: Names,
    kind: str,
    num: str | None,
    name: str,
    folder_path: str,
    files: Iterable[domain.ManifestEntry],
    series_list: Iterable[document_index.Series] = (),
    loose: Collection[str] = (),
    with_text: Collection[str] = (),
    keywords: Mapping[str, Sequence[str]] | None = None,
    case_page: str | None = None,
    parties: str | None = None,
    depth: int = 2,
    web_folder: str = "Web",
    back_refs: Sequence[tuple[str, str]] = (),
    converter: Callable[[str], str] | None = markdown_html,
    header_fields: Collection[str] = (),
    parties_title: str | None = None,
    errors: str | None = None,
) -> str:
    """`_Project.html` of a dossier or a free folder.

    Header line: case type `type`, the values of the `header_fields` from the header of
    `_Project.md` (only with a value, in the order of the header), state of incorporation,
    back links. Tabs "📄 Project overview" (only with `case_page`, the text of
    `_Project.md`),
    "🗂 Files (n)" (always, arranged by folders
    of the first level, the series after them), "Parties" (only with `parties`, the text
    of `_Parties.md`). `folder_path`: folder of the case on the file store, for the links
    of the files. `depth`: levels from the memory to this page, for the back links to
    `<web_folder>/index.html` and the `back_refs` (title, page in the web folder).
    `converter`: Markdown to HTML; without it the text stands escaped in a preformatted
    block.
    `parties_title`: title of the section of the case page with the part `parties` (from the
    page shape); its heading gets `data-part="parties"`, the link follows after it.
    `errors`: the line on documents the AI has given up; it stands above the files instead of the
    note on missing keywords (the case page has it in its own section).
    """
    keywords = keywords or {}
    lines = _file_line(files, loose)
    # A free folder (no case page) never gets keywords, no AI runs there.
    hint = _keyword_hint(lines, with_text, keywords) if case_page is not None else ""
    given_up = (errors or "").strip()
    if given_up:
        hint = ""  # given up is not "not yet"
    hint_html = f'<p class="hint">{_e(hint)}</p>' if hint else ""
    files_hint = f'<p class="hint">{_e(given_up)}</p>' if given_up else hint_html
    convert = converter or _preformatted
    header: dict[str, str] = {}
    views: list[tuple[str, str, str]] = []  # (name, label, content)
    ref = ""
    parties_html = None
    if parties is not None:
        _, parties_text = _header_and_text(parties)
        parties_html = convert(parties_text)
        title = _contradiction_title(parties_text)
        if title:
            ref = (
                '<div class="warn-link"><button type="button" data-goto="parties">'
                f"{_e(title)}</button></div>"
            )
    if case_page is not None:
        header, remainder = _header_and_text(case_page)
        index_ref = wording.text("web.index_ref")  # as `case_page` writes it
        remainder = "\n".join(z for z in remainder.split("\n") if z.strip() != index_ref)
        view = hint_html + _project_view(_mark_parties(convert(remainder), parties_title), ref)
        views.append(("hub", wording.text("web.dossier.reiter_project"), view))
    data: dict[str, str] = {}
    document_html = _documents(
        folder_path, lines, series_list, keywords, with_text, files_hint, data
    )
    views.append(
        ("docs", wording.text("web.dossier.reiter_files", count=len(lines)), document_html)
    )
    if parties_html is not None:
        parties_view = f'<div class="hub">{parties_html}</div>'
        views.append(("parties", wording.text("web.dossier.reiter_parties"), parties_view))

    title = " — ".join(t for t in (num, name) if t)
    path_up = "../" * depth
    meta = [_e(kind)] if kind else []
    meta += [
        _e(value)
        for field, raw in header.items()
        if field in header_fields and (value := _header_value(raw))
    ]
    if date := _date(header.get("incorporated_until")):
        meta.append(_e(wording.text("web.dossier.incorporated_until", date=date)))
    if date := _date(header.get("still_not_incorporated")):
        meta.append(_e(wording.text("web.dossier.still_not", date=date)))
    meta += [
        f'<a href="{_e(path_up + web_folder)}/{_e(_href(page))}">{_e(caption)}</a>'
        for caption, page in (
            (wording.text("web.dossier.start"), names.start_page),
            *back_refs,
        )
    ]
    buttons = "".join(
        f'<button class="tab{" active" if i == 0 else ""}" data-view="{n}">{_e(b)}</button>'
        for i, (n, b, _) in enumerate(views)
    )
    fields = "".join(
        f'<div id="view-{n}" class="view{" active" if i == 0 else ""}">{content}</div>'
        for i, (n, _, content) in enumerate(views)
    )
    body = "".join(
        [
            f"<h1>{_e(title)}</h1>",
            f'<p class="meta">{" · ".join(meta)}</p>',
            f'<div class="tabs">{buttons}</div>',
            fields,
            f"<footer>{html.escape(wording.text('web.dossier.fusszeile'), quote=False)}</footer>",
        ]
    )
    return (
        f'{_header(title, _DOSSIER_STYLE)}<div class="wrap">{body}</div>'
        f"{_script(_dossier_script(data))}</body></html>"
    )


def _dossier_script(data: Mapping[str, str]) -> str:
    """The script of the web page of the dossier with the paths below the root for each link."""
    return _DOSSIER_SCRIPT % {
        "location": _script_json(DATA_LOCATION),
        "data": _script_json(dict(data)),
    }


def _contradiction_title(parties_text: str) -> str | None:
    """The title of the box "Contradictions ..." of the parties page; `None` without the box."""
    for line in parties_text.split("\n"):
        if not line.lstrip().startswith(">"):
            continue
        box = _BOX.match(re.sub(r"^\s*> ?", "", line).strip())
        if box and box[2].startswith(wording.text("parties.contradictions")):
            return box[2].strip()
    return None


def _mark_parties(project_html: str, title: str | None) -> str:
    """The heading of the section with the part `parties` (title from the page shape) gets
    the marker `data-part="parties"`; without a title or hit the HTML stays."""
    if not title:
        return project_html
    return project_html.replace(
        f"<h2>{_inline(title)}</h2>", f'<h2 data-part="parties">{_inline(title)}</h2>', 1
    )


def _project_view(project_html: str, ref: str) -> str:
    """The page in the box `hub`; the link to the contradictions stands after the heading
    of the section `parties`, not above the box."""
    if ref:
        heading = re.search(r'<h2 data-part="parties">.*?</h2>', project_html)
        if heading:
            end = heading.end()
            project_html = project_html[:end] + ref + project_html[end:]
            ref = ""
    return f'{ref}<div class="hub">{project_html}</div>'


def _keyword_hint(
    lines: Sequence[domain.ManifestEntry],
    with_text: Collection[str],
    keywords: Mapping[str, Sequence[str]],
) -> str:
    with_ = [z for z in lines if z.checksum in with_text]
    if not with_:
        return ""
    if not keywords:
        return wording.text("web.dossier.none_directory")
    missing = sum(1 for z in with_ if z.checksum not in keywords)
    if not missing:
        return ""
    if missing == 1:
        return wording.text("web.dossier.nachzuegler_a")
    return wording.text("web.dossier.nachzuegler_more", count=missing)


def _folder_of_first_layer(rel_path: str) -> str:
    """The first-level folder of a path; empty = the file lies directly in the case."""
    header, separator, _ = rel_path.partition("/")
    return header if separator else ""


def _documents(
    folder_path: str,
    lines: Sequence[domain.ManifestEntry],
    series_list: Iterable[document_index.Series],
    keywords: Mapping[str, Sequence[str]],
    with_text: Collection[str],
    hint_html: str,
    data: dict[str, str],
) -> str:
    """Tab "Files": per first-level folder a group (by name, uppercase before
    lowercase; the files directly in the case last), within it the files by path regardless
    of case; then per series a line with its folder, by folder
    and pattern (by character). `data` gets the path below the root for each link."""
    base = folder_path.replace("\\", "/").rstrip("/")
    groups: dict[str, list[str]] = {}
    for file in lines:
        extension = file.extension.lower().lstrip(".") or file.name.rpartition(".")[2].lower()
        kind = _BADGE.get(extension)
        words = [w for w in keywords.get(file.checksum, ()) if w]
        if file.archive is None:
            located, name = file.rel_path, file.name
            ref = file_ref(f"{base}/{located}", extension)
        else:  # the link opens the outer archive
            located = file.rel_path.split(document_index.ARCHIVE_SEPARATOR)[0]
            name = wording.text(
                "web.dossier.in_archive", name=file.name, archive=located.rpartition("/")[2]
            )
            ref = file_ref(f"{base}/{located}", located.rpartition(".")[2])
        path = f"{base}/{located}"
        data[ref] = data_rel_path(path)
        parts = [f'<a href="{_e(ref)}">{_e(name)}</a>']
        if kind:
            parts.append(f'<span class="app b-{kind}">{_BADGE_TITLE[kind]}</span>')
        parts.append(
            f'<button type="button" class="copy" data-path="{_e(path)}">'
            f"{_e(wording.text('web.dossier.path'))}</button>"
        )
        if words:
            parts.append(f'<div class="kw">{_e(" · ".join(words))}</div>')
        elif file.checksum in with_text and file.checksum not in keywords and keywords:
            without = wording.text("web.dossier.without_keywords")
            parts.append(f'<span class="without-kw">{_e(without)}</span>')
        search = _search_text(file.rel_path, *words)
        groups.setdefault(_folder_of_first_layer(located), []).append(
            f'<div class="doc" data-search="{_e(search)}">{"".join(parts)}</div>'
        )
    row = sorted(g for g in groups if g)  # by character, as in the recording
    if "" in groups:
        row.append("")
    stem_folder = wording.text("web.dossier.stem_folder")
    group_html = "".join(
        f'<details class="grp" open><summary>{_e(group or stem_folder)} <span class="n">'
        f"{len(groups[group])}</span></summary>{''.join(groups[group])}</details>"
        for group in row
    )
    series_parts = []
    for s in sorted(series_list, key=lambda s: (s.rel_path, s.pattern)):
        folder = f"{base}/{s.rel_path}" if s.rel_path else base
        ref = file_address(folder)
        data[ref] = data_rel_path(folder)
        series_parts.append(
            f'<div class="doc" data-search="{_e(_search_text(s.rel_path))}"><a href="{_e(ref)}">'
            f'{ICON_FOLDER} {_e(s.rel_path or stem_folder)}</a><span class="app">'
            f"{_e(wording.text('web.dossier.series', count=s.count, pattern=s.pattern))}"
            f"</span></div>"
        )
    series_html = "".join(series_parts)
    heading = wording.text("web.dossier.documents", count=len(lines))
    search = wording.text("web.dossier.search")
    return "".join(
        [
            f'<h2 class="sec">{_e(heading)}</h2>',
            hint_html,
            f'<input type="search" id="search" placeholder="{_e(search)}">',
            group_html,
            series_html,
        ]
    )
