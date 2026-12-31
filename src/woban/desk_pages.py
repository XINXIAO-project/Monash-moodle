"""桌宠打开的那个窗口：每一页长什么样。只管拼 HTML，数据和操作在 desk.py。

页面不加载任何外部东西，只有 SCRIPT 那几行自己的脚本（没有它也都能用）；要改东西的按钮都是带口令的表单（见 desk.py 的 post）。
"""
from __future__ import annotations

import base64
import hashlib
import html
import re
import urllib.parse
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timedelta

from . import __version__, pet_alerts, pet_art, theme
from . import units as unit_names
from .edlib import TOKEN_PAGE
from .pet_looks import DEFAULT, LOOKS
from .pet_moves import MOVES, PACKS, of
from .timestamps import parse_iso
from .units import Unit
from .update_check import ISSUES, LATEST_PAGE

NAMES = {"zh": "安伴", "en": "Anban"}        # 安心的安，陪伴的伴；英文名是它的拼音
OLD_NAMES = {"zh": "窝伴", "en": "Woban"}    # 1.0.5 和更早叫这个：桌面上的图标、开着的窗口还可能是旧名字
# 学期的总评不在 Moodle 上。两个入口都是学校“Your results – when and how”那一页给的
RESULTS, WES_RESULTS = "https://profile.student.monash/course-progress", "https://my.monash.edu/wes/exam/results"
NAME_MAX = 16                                    # 桌宠的名字最多几个字

STYLE = theme.FIND + """
a{color:inherit}h1,h2,h3,p,ul,table{margin:0;padding:0}ul{list-style:none}
button{font:inherit;color:inherit}
main{max-width:1120px;margin:auto;padding:28px 24px 72px}
h1{font-size:36px;line-height:1.15;letter-spacing:-.025em;overflow-wrap:anywhere}h2{font-size:20px;line-height:1.3}
small,.soft{color:var(--soft)}small{font-size:14px}.late{color:var(--late);font-weight:650}
.bar{position:sticky;top:0;z-index:1;background:var(--paper);border-bottom:2px solid var(--ink)}
.bar>div{display:flex;align-items:flex-end;gap:0 4px;max-width:1120px;margin:auto;padding:10px 24px 0}
.bar svg{flex:none;width:60px;height:54px;margin:0 12px 0 -4px}
.bar nav{display:flex;gap:0 4px}.bar a{padding:8px 14px 9px;border-radius:6px 6px 0 0;font-weight:650;text-decoration:none;white-space:nowrap}
.bar a:hover{background:var(--wash)}.bar a[aria-current]{background:var(--ink);color:var(--paper)}
.bar .find{flex:0 1 340px;margin:0 0 8px auto}
.bar .find button{padding:6px 14px}.bar .find input{padding:6px 12px}
.head{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px 32px;margin-bottom:24px}
.head p{flex-basis:100%;margin-top:-6px;color:var(--soft)}
.do{display:inline-block;border:0;border-radius:6px;padding:9px 18px;background:var(--ink);color:var(--paper);font-weight:650;cursor:pointer;text-decoration:none;white-space:nowrap}
.do.quiet{background:var(--wash);color:var(--ink)}.do:hover{opacity:.86}.do:disabled{opacity:.5;cursor:default}
.say{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px 24px;margin-bottom:24px;padding:14px 18px;border-radius:6px;background:var(--wash)}
.say p{flex:1 1 300px}.say b{display:block}
.two{display:grid;grid-template-columns:minmax(0,1fr) 320px;gap:32px 48px}
.narrow>section{margin-bottom:32px}.two h2{margin-bottom:10px}
.days{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));border-bottom:1px solid var(--rule);margin-bottom:12px}
.days>*{min-height:92px;padding:8px 6px 10px 10px;border-right:1px solid var(--rule);text-decoration:none}.days>:last-child{border:0}
.days a:hover{background:var(--wash)}.days span{display:block;font-size:14px;color:var(--soft)}
.days b{display:block;font-size:20px;line-height:1.3}.days i{display:block;height:7px;margin-top:4px;border-radius:2px;background:var(--c)}
.group{display:grid;grid-template-columns:96px minmax(0,1fr);gap:4px 20px;padding:14px 0;border-top:1px solid var(--rule)}
.days+.group{border-top:0}p.group{display:block}
.drafts{margin-bottom:24px}.group h3{font-size:16px;line-height:1.5}.group h3 small{display:block;font-weight:400}
.line{display:grid;grid-template-columns:84px minmax(0,1fr) auto;gap:2px 14px;align-items:baseline;width:100%;padding:7px 8px;margin:0 -8px;border:0;border-radius:4px;background:none;text-align:left;text-decoration:none;overflow-wrap:anywhere}
a.line,button.line{cursor:pointer}a.line:hover,button.line:hover{background:var(--wash)}a.line:hover .t,button.line:hover .t{text-decoration:underline;text-underline-offset:3px}
.line .unit{grid-column:1;grid-row:1/span 2}.line .t{grid-column:2;grid-row:1}
.line small{grid-column:2}.line .end{grid-column:3;grid-row:1;white-space:nowrap;text-align:right}.narrow .line{grid-template-columns:minmax(0,1fr)}.narrow .line>*{grid-column:1;grid-row:auto}
.list>li{border-top:1px solid var(--rule);padding:3px 0}.list>li:last-child{border-bottom:1px solid var(--rule)}
.unit i{display:block;font-style:normal}.narrow .unit i{display:inline}.narrow .unit i+i::before{content:" / "}
.bar nav i{margin-left:3px;font-style:normal;font-weight:400;color:var(--soft)}
summary{padding:7px 8px;margin:0 -8px;border-radius:4px;cursor:pointer}summary:hover{background:var(--wash)}
.unit{display:inline-block;min-width:84px;padding:0 8px;border-radius:3px;background:var(--c);color:#fff;font-size:14px;font-weight:650;line-height:24px;text-align:center;justify-self:start}
.tabs{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:20px}
.tabs a{display:grid;align-content:center;padding:6px 14px;border-radius:6px;background:var(--wash);font-weight:650;text-decoration:none}.tabs a:hover{box-shadow:inset 0 0 0 1px var(--soft)}
.tabs a[aria-current]{background:var(--c,var(--ink));color:var(--p,#fff)}.tabs small{display:block;font-weight:400}.tabs a[aria-current] small{color:inherit}
pre{font-family:ui-monospace,"Cascadia Mono",Consolas,Menlo,monospace;margin:0;padding:12px 14px;border-radius:6px;background:var(--wash);overflow-x:auto;font-size:14px;line-height:1.5;white-space:pre-wrap;overflow-wrap:anywhere}
.marks{display:grid;grid-template-columns:84px minmax(0,1fr);gap:8px 24px;padding:20px 0;border-top:1px solid var(--rule)}.marks>.unit{align-self:start}.marks>div{max-width:720px}
.marks header{display:flex;flex-wrap:wrap;justify-content:space-between;gap:4px 24px;margin-bottom:6px}.marks h2{line-height:24px}.marks header a{font-weight:650}
.marks li{display:flex;justify-content:space-between;gap:24px;padding:4px 0}.marks b{white-space:nowrap}
.set{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:4px 32px;align-items:center;padding:14px 0;border-top:1px solid var(--rule)}
.set b,.set small{display:block}.set small{max-width:60ch;white-space:pre-line}.set form,.set .acts{display:flex;gap:8px;align-items:center}
.sets{margin-bottom:36px}.sets h2{margin-bottom:10px}.sets h2+p{margin:-4px 0 12px}.sets>:last-child{border-bottom:1px solid var(--rule)}
.set select{font:inherit;color:inherit;background:var(--paper);border:1px solid var(--soft);border-radius:6px;padding:8px 10px;max-width:280px}
.switch{width:52px;height:30px;padding:3px;border:0;border-radius:15px;background:var(--soft);cursor:pointer}
.switch::before{content:"";display:block;width:24px;height:24px;border-radius:50%;background:#fff;transition:transform .16s ease-out}
.switch[aria-checked=true]{background:#2447d6}.switch[aria-checked=true]::before{transform:translateX(22px)}.switch:disabled{opacity:.45;cursor:default}
.start{display:grid;grid-template-columns:auto minmax(0,1fr);gap:28px;align-items:end;margin-bottom:28px}.start svg{width:150px;height:135px;display:block}
.start p{margin-top:8px;max-width:52ch}.start .ask{display:block;margin:18px 0 6px;font-weight:650}.start form{display:flex;gap:8px;flex-wrap:wrap}
.start input,.set input[type=text]{font:inherit;color:inherit;background:var(--paper);border:1px solid var(--soft);border-radius:6px;padding:8px 12px;width:220px;min-width:0}
.step{display:grid;grid-template-columns:44px minmax(0,1fr) auto;gap:4px 16px;align-items:center;padding:18px 0;border-top:1px solid var(--rule)}
.step:last-of-type{border-bottom:1px solid var(--rule)}
.step>i{display:grid;place-items:center;width:36px;height:36px;border-radius:50%;box-shadow:inset 0 0 0 2px var(--rule);font-style:normal;font-weight:650;color:var(--soft)}
.step.now>i{box-shadow:none;background:var(--ink);color:var(--paper)}.step.ok>i{box-shadow:none;background:#08756f;color:#fff}
.step h2{font-size:16px}.step.now h2{font-size:20px}.step>.acts{display:flex;flex-wrap:wrap;gap:8px}.step>.more{grid-column:2/-1;margin-top:10px}
.token{display:grid;gap:14px;max-width:560px}.token ol{margin:0;padding-left:1.3em}.token li+li{margin-top:4px}
.token input{width:100%;font:inherit;color:inherit;background:var(--paper);border:2px solid var(--ink);border-radius:6px;padding:9px 12px}
.pick label{display:grid;grid-template-columns:22px 92px minmax(0,1fr);gap:12px;align-items:center;padding:10px 8px;margin:0 -8px;border-radius:4px;cursor:pointer}
.pick label:hover{background:var(--wash)}.pick input{width:20px;height:20px;margin:0;accent-color:#2447d6}
.foot{position:sticky;bottom:0;display:flex;align-items:center;gap:16px;margin-top:20px;padding:14px 0;background:var(--paper);border-top:2px solid var(--ink)}
.run{display:grid;gap:3px;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));margin:4px 0 12px}
.run span{display:grid;align-content:center;min-height:52px;padding:6px 8px;border-radius:3px;background:var(--wash);color:var(--soft);font-size:14px;text-align:center}
.run b,.run small{display:block;font-size:14px;line-height:1.35;color:inherit}.run small{overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.run .on{background:none;color:var(--ink);font-weight:650;box-shadow:inset 0 0 0 2px var(--c)}.run .past{background:var(--c);color:#fff;font-weight:650}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(144px,1fr));gap:8px}
.tile{padding:0 0 9px;border:0;border-radius:6px;background:none;font-weight:650;text-align:center;cursor:pointer}.tile:hover{background:var(--wash)}
.tile[aria-pressed=true]{background:var(--wash);box-shadow:inset 0 0 0 2px var(--ink)}
.film{--w:144px;display:block;width:var(--w);aspect-ratio:36/34;margin:0 auto 4px;background-size:auto 100%;background-position-x:calc(var(--w)*-1*var(--k));image-rendering:pixelated}
.tile:hover .film,.tile:focus-visible .film{animation:film var(--ms) steps(var(--n)) infinite}.film.on{animation:film var(--ms) steps(var(--n))}
@keyframes film{from{background-position-x:0}to{background-position-x:calc(var(--w)*-1*var(--n))}}
.packs{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:0 32px}.pack{grid-column:span var(--c);padding:12px 0 16px;border-top:1px solid var(--rule)}
.pack>div{display:flex;align-items:center;justify-content:space-between}.pack h3{font-size:16px}.pack>form{display:flex;gap:4px}.pack .tile{padding-inline:0}.pack.off .tile{opacity:.4}
.gap{margin-top:32px}[hidden]{display:none!important}.empty:not(:target),.empty:target~.nothing{display:none}.wait,.wait *{cursor:progress!important}.busy{opacity:.55}
@media(max-width:1080px){.packs{grid-template-columns:repeat(2,minmax(0,1fr))}.pack{grid-column:auto}.film{--w:108px}.tiles{grid-template-columns:repeat(auto-fill,minmax(110px,1fr))}}@media(max-width:760px){.packs{display:block}}@media(prefers-reduced-motion:reduce){.film{animation:none!important}}
@media(max-width:860px){.two{grid-template-columns:minmax(0,1fr)}.bar>div{flex-wrap:wrap;padding:8px 12px 0}.bar svg{display:none}.bar a{padding:8px 11px}
.bar .find{flex:1 0 100%;margin:0 0 6px;order:-1}main{padding:20px 16px 56px}h1{font-size:28px}.start{grid-template-columns:minmax(0,1fr)}
.group{grid-template-columns:minmax(0,1fr)}.days>*{min-height:76px;padding-left:5px}.days span{white-space:nowrap;overflow:hidden}
.line{grid-template-columns:minmax(0,1fr) auto}.line>*{grid-column:1/-1}.line small{grid-column:1/-1}.line .t{grid-column:1/-1;grid-row:auto}.line .unit,.line .end{grid-column:auto;grid-row:1}
.marks{grid-template-columns:minmax(0,1fr)}.step{grid-template-columns:44px minmax(0,1fr)}.step>.acts{grid-column:2}.set{grid-template-columns:minmax(0,1fr)}.set>.do{justify-self:start}}
"""

# 记住开着的文件夹、从桌宠点“新回复”进来时到那一栏并展开它（没有新的就展开看过的；自己刷新的时候不再跳过去）、去 Ed 读完帖子、看完公告和课件或去 Moodle 交完草稿回来时刷新、改设置后留在原来的位置、下拉框选了就生效、点了以后有反应。
# 新来的几样真的在屏幕上了才告诉桌宠看过了：点那个数字进来的，看到标题就算；自己翻到的，要看到列出来的最后一条。安全策略里写的是它的哈希，别的脚本都跑不了
SCRIPT = """const folds=JSON.parse(sessionStorage.getItem('folds')||'{}');document.querySelectorAll('details[id]').forEach(d=>{if(d.id in folds)d.open=folds[d.id]});
addEventListener('click',e=>{const s=e.target.closest('summary'),d=s&&s.parentNode;if(d&&d.id)setTimeout(()=>{folds[d.id]=d.open;sessionStorage.setItem('folds',JSON.stringify(folds))})});
const at=location.hash&&document.getElementById(location.hash.slice(1)),came=at&&sessionStorage.getItem('at')!==location.href,fold=at&&at.querySelector('details[id$="-new"]'),old=came&&!at.dataset.seen&&at.querySelector('details[id$="-old"]');if(fold)fold.open=true;
if(old){old.open=folds[old.id]=true;sessionStorage.setItem('folds',JSON.stringify(folds))}if(came){at.style.scrollMarginTop=document.querySelector('.bar').offsetHeight+16+'px';at.scrollIntoView()}
sessionStorage.setItem('at',location.href);
let read=false;addEventListener('click',e=>{if(e.target.closest('#replies a,#drafts a,#news a,#files a'))read=true});document.addEventListener('visibilitychange',()=>{if(read&&!document.hidden)location.reload()});
document.querySelectorAll('section[data-seen]').forEach(s=>{const last=[...s.querySelectorAll('.list>li')].filter(li=>!li.querySelector('summary.soft')).pop();
new IntersectionObserver((es,o)=>{if(es.some(e=>e.isIntersecting)){o.disconnect();new Image().src=s.dataset.seen}},{threshold:.9}).observe(s===at?s.querySelector('h2'):last.querySelector('summary')||last)});
const key='y:'+location.pathname,y=sessionStorage.getItem(key),root=document.documentElement;sessionStorage.removeItem(key);
if(y!==null&&!location.hash&&!/[?&]said=/.test(location.search))scrollTo(0,+y);
const busy=(el,ms)=>{if(el){el.classList.add('busy');root.classList.add('wait');setTimeout(()=>{el.classList.remove('busy');root.classList.remove('wait')},ms)}};
addEventListener('submit',e=>{sessionStorage.setItem(key,scrollY);busy(e.submitter,/(open|folder)$/.test(e.target.action)?900:20000)});
addEventListener('click',e=>{const a=e.target.closest('a');if(a&&!a.target&&!a.hash)busy(a,20000)});
addEventListener('click',e=>{const a=e.target.closest('a[target]'),f=document.getElementById('out');if(f&&a&&/^https?:/.test(a.getAttribute('href'))){e.preventDefault();f.elements.url.value=a.getAttribute('href');f.elements.back.value=location.pathname+location.search;busy(a,900);f.submit()}});
addEventListener('pageshow',()=>{root.classList.remove('wait');document.querySelectorAll('.busy').forEach(x=>x.classList.remove('busy'))});
document.querySelectorAll('.set select').forEach(s=>{s.nextElementSibling.hidden=true;s.addEventListener('change',()=>s.form.requestSubmit())});
addEventListener('click',e=>{const b=e.target.closest('[data-copy]');if(!b)return;const what=document.getElementById(b.dataset.copy);getSelection().selectAllChildren(what);navigator.clipboard?.writeText(what.textContent).then(()=>{b.textContent=b.dataset.done},()=>{})});"""
CSP = ("default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'; "
       f"script-src 'sha256-{base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode()}'")

WORDS = {
    "zh": {
        "todo": "待办", "files": "课件", "ed": "Ed", "grades": "成绩", "settings": "设置", "search": "搜索", "search_hint": "搜课件内容和 Ed 帖子",
        "week": "接下来 7 天", "today": "今天", "tomorrow": "明天", "days": "周一 周二 周三 周四 周五 周六 周日",
        "none_due": "这几天没有要交的", "past": "截止已过", "missing": "可能没交", "drafts": "还在草稿里，没提交", "draft": "草稿，还没提交", "submitted": "已提交", "no_due": "没有截止时间",
        "drafts_say": "只放在草稿里不算交。点开检查文件，再点页面下方的 Submit assignment。小组作业可能要每个人都点一次。", "missing_say": "截止已经过了，Moodle 上看不到提交。点开确认一下。", "was_due": "{t} 截止",
        "opens": "开放", "checked": "{t} 查的", "check": "现在查一次", "checking": "正在查你的截止日期，几秒钟就好",
        "failed": "这次没连上，几分钟后会自动再试", "new_files": "最近的课件", "all_files": "全部课件", "news": "公告", "replies": "帖子回复",
        "replies_n": "{n} 个帖子有新回复", "replies_more": "另外 {n} 个帖子有新回复", "replies_old": "{n} 个旧帖子，你看过以后又有人回复", "more_new": "还有 {n} 个新的", "looked": "看过的 {n} 个", "no_replies": "没有新回复",
        "no_files": "这 {d} 天没有新课件", "no_news": "这 {d} 天没有新公告", "no_news_out": "登录 Moodle 以后才查得到新公告", "lessons": "还没做完的 Ed 课", "changed": "截止日期改过", "nothing_new": "这几天没有新的",
        "out": "Moodle 登录过期了", "out_do": "登录以后，截止日期和作业才是最新的。", "sign_in": "登录 Moodle",
        "signing": "登录窗口已经打开", "signing_do": "在那个窗口里登录 Monash。“保持登录”已经替你勾好，公用的电脑上请取消。登录好以后窗口会自己关掉，这一页也会自己更新。",
        "never": "还没同步过课件", "never_do": "第一次用的话，跟着引导走一遍，几分钟就好。", "guide": "打开引导",
        "searching": "“{q}”的搜索结果", "s_none": "没找到。换个词试试，英文课件用英文搜更容易找到。", "s_empty": "输入一个词，课件正文、文件名和 Ed 帖子一起找。",
        "s_files": "文件名", "s_text": "课件正文", "s_ed": "Ed 帖子", "all": "所有课",
        "ed_link": "连接 Ed",
        "unread": "{n} 条新回复", "n_replies": "{n} 条回复",
        "g_note": "刚从 Moodle 读到的，不会存在电脑上。评语和权重点“查看详情”。", "g_none": "还没有公布分数",
        "g_final": "学期最终成绩", "g_final_do": "每门课的总评（HD、D 这些）不在 Moodle 上。学生门户里能看，GPA 和 WAM 也在那里；也可以去 WES 看。", "g_final_go": "查看最终成绩", "g_no_units": "还没有选课", "details": "查看详情",
        "offline": "连不上 Moodle", "offline_do": "检查一下网络，过一会儿再打开这一页。", "again": "再试一次",
        "sync": "同步课件", "sync_now": "现在同步", "sync_do": "把 Moodle 和 Ed 上的新课件、新帖子拿到这台电脑上。", "syncing": "正在同步",
        "syncing_do": "已经 {t}。可以关掉这个窗口，它会在后台继续。", "sync_ed": "Ed", "sync_index": "整理", "sync_wait": "正在开始",
        "sync_last": "上次同步：{t}", "sync_never": "还没同步过", "sync_done": "同步完成", "sync_got": "新文件 {files} 个，新帖子 {posts} 个，新回复 {replies} 条",
        "sync_part": "大部分同步好了，有几项没成功", "sync_part_do": "下次同步会自动重试这几项。", "sync_big": "{n} 个文件超过大小上限，没有下载。可以在设置里调高上限再同步。", "sync_scan": "{n} 个文件里读不出文字，多半是扫描件：能打开，但搜不到里面的内容。",
        "sync_busy": "已经有一个同步在进行", "sync_busy_do": "等它做完就好，不用再点一次。",
        "err_moodle": "Moodle：登录过期了，或者连不上", "err_ed": "Ed：连不上，或者令牌失效了", "err_index": "搜索索引没有更新完", "err_web": "有几个课程网页没抓到",
        "minutes": "{m} 分 {s} 秒", "seconds": "{s} 秒",
        "hello": "把你的课接进来", "hello_do": "一共四步，几分钟就好。只会读取你的课程，不会替你交作业，也不会发帖。", "ready": "都准备好了",
        "hello_with": "和{name}一起把课接进来", "name_ask": "给它起个名字", "name_hint": "随你喜欢", "name_is": "它叫{name}。", "rename": "改名字", "relook": "换形象",
        "ready_do": "以后点一下桌面上的桌宠，就能看到要交的东西。新课件会自动拿到这台电脑上。", "go_todo": "看待办",
        "step1": "登录 Moodle", "step1_do": "会打开一个单独的窗口，像平时一样登录 Monash。你的密码只在那个窗口里输入，这里看不到。", "step1_ok": "已登录",
        "step2": "连接 Ed", "step2_do": "IT 和工程的课一般用 Ed 讨论区。你的课不用的话就跳过。", "step2_ok": "已连接", "step2_no": "不用 Ed", "skip_ed": "我的课不用 Ed",
        "step3": "确认你的课", "step3_do": "默认选好这学期的课，看一眼对不对。", "step3_ok": "{n} 门课：{list}", "choose": "选课", "change": "修改",
        "step4": "第一次同步", "step4_do": "把课件拿到这台电脑上，之后没网也能看、能搜。课多的话要几分钟。", "step4_ok": "已同步", "start_sync": "开始同步",
        "token": "连接 Ed", "token_1": "打开 Ed 的令牌页面（会在浏览器里打开）", "token_2": "点 Create Token，名字随便写，然后复制生成的那一串",
        "token_3": "粘贴到下面", "token_box": "Ed 令牌", "token_do": "连接", "token_note": "令牌只存在这台电脑上，随时可以在 Ed 的同一个页面删掉。",
        "units": "选课", "units_do": "勾上的课会同步课件、帖子和截止日期。", "units_ed": "只在 Ed 上", "save": "保存", "units_none": "Moodle 上没有找到你的课",
        "saved": "已保存", "start_failed": "没能设成开机时出现。要是安全软件弹出了提示，选“允许”，再试一次。", "start_allow": "还差一步，苹果要你自己打开：在刚出现的“登录项”那一页，找到 woban（就是安伴），把它打开。", "ed_ok": "Ed 连接好了", "ed_bad": "Ed 不认这个令牌。重新复制一次，注意要复制完整。", "ed_off": "好的，以后不再提醒 Ed。需要时可以在设置里连接。",
        "ed_net": "连不上 Ed，检查一下网络再试。", "pick_one": "至少选一门课", "no_browser": "没有找到 Chrome、Edge 或 Brave。装一个再登录。",
        "joined": "已接好。重新打开那个软件，就可以问它“这周我有什么要交的”。", "join_quit": "Claude 还开着。先完全退出它（右下角托盘图标，右键，Quit），再点一次“接上”。",
        "join_bad": "没能自动接上，它的配置文件和预期的不一样。", "gone": "这个文件不在了，可能被老师换过。同步一次再试。",
        "s_account": "账号和课程", "s_moodle_ok": "已登录，用着桌宠会自动保持", "s_moodle_no": "没有登录", "s_moodle_again": "重新登录",
        "s_pages": "学校网页在哪里打开", "s_pages_do": "安伴的窗口已经登录好，不用再过 Okta。", "s_pages_ours": "安伴的窗口", "s_pages_usual": "平时的浏览器",
        "s_ed_ok": "已连接", "s_ed_no": "没有连接", "s_ed_off": "已设为不用", "s_ed_change": "换令牌", "s_units": "我的课", "s_units_none": "还没选",
        "s_sync": "同步", "s_auto": "自动同步", "s_auto_do": "桌宠开着时，每小时拿一次新课件和新帖子。", "s_size": "单个文件最大", "s_size_do": "超过的不下载，只留一个链接。",
        "s_any": "不限", "s_video": "下载录像", "s_video_do": "一个录像常常有几百 MB，默认不下。",
        "s_pet": "桌宠", "s_name": "它的名字", "s_name_do": "打招呼和提醒你的时候用。", "s_start": "开机时出现", "s_start_do": "电脑一开，它就在桌面上，不会漏掉提醒。", "s_lang": "语言", "s_lang_auto": "跟随系统",
        "s_zone": "校区", "s_zone_do": "Moodle 按这个时区显示时间。", "z_my": "马来西亚", "z_au": "澳大利亚（墨尔本）", "z_id": "印尼", "z_other": "其他",
        "s_looks": "形象和动作", "s_looks_do": "换一个你喜欢的，挑它会做的动作。", "s_looks_go": "去选",
        "looks": "形象和动作", "looks_do": "点一个，桌面上的马上跟着换。", "looks_back": "回到引导",
        "look_wombat": "袋熊", "look_koala": "考拉", "look_penguin": "小企鹅", "look_cockatoo": "凤头鹦鹉", "look_kangaroo": "袋鼠", "look_echidna": "针鼹", "look_cat": "橘猫",
        "moves": "动作", "moves_do": "点一下就做一次。平时它隔一两分钟自己做一个，有东西快要交时只陪你学习。不喜欢的关掉就好。",
        "pack_study": "学习", "move_read": "看书", "move_type": "敲电脑", "move_think": "想问题", "pack_sport": "运动", "move_jump": "蹦蹦跳", "move_exercise": "做操", "move_lift": "举重",
        "pack_music": "音乐", "move_listen": "听歌", "move_dance": "跳舞", "pack_snack": "吃喝", "move_coffee": "喝咖啡", "move_snack": "吃零食",
        "pack_play": "玩耍", "move_butterfly": "看蝴蝶", "move_bubble": "吹泡泡", "pack_rest": "休息", "move_yawn": "打哈欠", "move_nap": "打个盹",
        "pack_hello": "打招呼", "move_wave": "挥挥手", "move_love": "送爱心", "pack_walk": "走动", "move_walk": "走一走",
        "s_ai": "接到 AI 软件", "s_ai_do": "接上以后，可以直接问它课件和截止日期。它只能读，不能替你交作业或发帖。", "s_ai_none": "这台电脑上没有找到能接的 AI 软件。装好 Claude 再来看。",
        "s_join": "接上", "s_joined": "已接上", "s_rejoin": "重新接",
        "s_data": "数据和帮助", "s_folder": "课件文件夹", "s_open": "打开", "s_help": "检查有没有问题", "s_help_do": "登录、网络、磁盘和同步，一次看完。", "s_check": "检查",
        "s_version": "版本", "s_update": "有新版本 {v}", "s_update_do": "下载新的文件夹，双击里面的 Install-Windows（苹果电脑是 Install-Mac）。数据和登录都会保留。", "s_update_now": "更新", "s_updating": "正在更新，一两分钟就好。好了桌宠会自己重新打开。",
        "s_update_failed": "没有更新成功，现在的版本照常能用。检查一下网络，再试一次。", "s_look": "检查更新", "s_get": "去下载",
        "no_update": "没有发现新版本。", "look_net": "连不上 GitHub，检查一下网络再试。", "update_busy": "正在同步课件，同步完再更新。",
        "help": "检查结果", "h_fine": "都正常", "h_bad": "有 {n} 项要处理", "h_browser": "登录用的浏览器", "h_browser_no": "没有找到 Chrome、Edge 或 Brave，装一个就好",
        "h_disk": "磁盘空间", "h_disk_ok": "还剩 {n} GB", "h_disk_no": "只剩 {n} GB，课件可能存不下", "h_moodle": "Moodle", "h_ed": "Ed", "h_sync": "同步",
        "h_net": "连不上，检查一下网络", "h_ok": "正常", "h_ed_bad": "令牌失效了，换一个新的", "h_sync_old": "{t}，有点久了", "h_report": "给帮你看问题的人",
        "h_report_do": "里面没有密码和令牌，可以整段复制发给别人。", "h_report_open": "生成详细报告", "report": "详细报告", "copy": "复制", "copied": "已复制", "h_report_go": "到 GitHub 上反馈问题",
        "expired": "这个窗口过期了", "expired_do": "点一下桌面上的桌宠，重新打开就好。", "broke": "这一页没打开", "broke_do": "再点一次试试。一直这样的话，退出桌宠再打开。", "wrong": "没有这一页", "wrong_do": "从上面的标签重新进入。",
    },
    "en": {
        "todo": "To do", "files": "Course files", "ed": "Ed", "grades": "Grades", "settings": "Settings", "search": "Search", "search_hint": "Search files and Ed posts",
        "week": "Next 7 days", "today": "Today", "tomorrow": "Tomorrow", "days": "Mon Tue Wed Thu Fri Sat Sun",
        "none_due": "Nothing due on these days", "past": "Past the due date", "missing": "May not be handed in", "drafts": "Still a draft, not submitted", "draft": "Draft, not submitted", "submitted": "Submitted", "no_due": "No due date",
        "drafts_say": "A draft does not count as handed in. Open it, check your files, then press Submit assignment at the bottom of the page. In group work everyone may have to press it.", "missing_say": "The due date has passed and Moodle shows no submission. Open it to make sure.", "was_due": "Due {t}",
        "opens": "Opens", "checked": "Checked at {t}", "check": "Check now", "checking": "Checking your due dates, this takes a few seconds",
        "failed": "Could not connect. It will try again in a few minutes", "new_files": "Recent files", "all_files": "All course files", "news": "News", "replies": "Replies to posts",
        "replies_n": "{n} posts with new replies", "replies_more": "{n} more posts with new replies", "replies_old": "{n} older posts with replies since you read them", "more_new": "{n} more new", "looked": "{n} already seen", "no_replies": "No new replies", "no_files": "No new files in the last {d} days",
        "no_news": "No news in the last {d} days", "no_news_out": "Sign in to Moodle to see news", "lessons": "Ed lessons to finish", "changed": "Due date changed", "nothing_new": "Nothing new these days",
        "out": "Moodle sign-in has expired", "out_do": "Sign in to get the latest due dates and assignments.", "sign_in": "Sign in to Moodle",
        "signing": "The sign-in window is open", "signing_do": "Sign in to Monash there. “Keep me signed in” is already ticked; untick it on a shared computer. The window closes by itself when you are done, and this page updates by itself.",
        "never": "Your files are not here yet", "never_do": "If this is your first time, the guide takes a few minutes.", "guide": "Open the guide",
        "searching": "Results for “{q}”", "s_none": "Nothing found. Try another word.", "s_empty": "Type a word to search inside your files, file names and Ed posts.",
        "s_files": "File names", "s_text": "Inside files", "s_ed": "Ed posts", "all": "All units",
        "ed_link": "Connect Ed",
        "unread": "{n} new replies", "n_replies": "{n} replies",
        "g_note": "Read from Moodle just now and not saved here. Choose “View details” for feedback and weights.", "g_none": "No marks released yet",
        "g_final": "Final results", "g_final_do": "Your final grade in each unit (HD, D and so on) is not on Moodle. See it in the Student Portal, with your GPA and WAM, or in WES.", "g_final_go": "View final results", "g_no_units": "No units chosen yet", "details": "View details",
        "offline": "Cannot reach Moodle", "offline_do": "Check your connection, then open this page again.", "again": "Try again",
        "sync": "Sync files", "sync_now": "Sync now", "sync_do": "Get new files and posts from Moodle and Ed onto this computer.", "syncing": "Syncing",
        "syncing_do": "{t} so far. You can close this window, it keeps going in the background.", "sync_ed": "Ed", "sync_index": "Tidy up", "sync_wait": "Starting",
        "sync_last": "Last synced {t}", "sync_never": "Not synced yet", "sync_done": "Sync finished", "sync_got": "New files: {files}, new posts: {posts}, new replies: {replies}",
        "sync_part": "Mostly done, but a few things did not work", "sync_part_do": "The next sync tries them again.", "sync_big": "Not downloaded because of the size limit: {n}. Raise the limit in Settings and sync again.", "sync_scan": "Files without readable text, most likely scans: {n}. They open as usual, but search cannot look inside them.",
        "sync_busy": "A sync is already running", "sync_busy_do": "Wait for it to finish. There is no need to press again.",
        "err_moodle": "Moodle: sign-in expired, or no connection", "err_ed": "Ed: no connection, or the token no longer works", "err_index": "The search index is not complete", "err_web": "Some unit websites could not be read",
        "minutes": "{m} min {s} s", "seconds": "{s} s",
        "hello": "Bring in your units", "hello_do": "Four steps, a few minutes. This only reads your units. It never hands in work or posts for you.", "ready": "You are all set",
        "hello_with": "Bring in your units with {name}", "name_ask": "Give it a name", "name_hint": "Anything you like", "name_is": "Its name is {name}.", "rename": "Rename", "relook": "Change its look",
        "ready_do": "From now on, click the pet on your desktop to see what is due. New files arrive by themselves.", "go_todo": "See what is due",
        "step1": "Sign in to Moodle", "step1_do": "A separate window opens. Sign in to Monash as usual. Your password is typed only there and is not visible here.", "step1_ok": "Signed in",
        "step2": "Connect Ed", "step2_do": "Most IT and engineering units use Ed for discussion. Skip this if yours do not.", "step2_ok": "Connected", "step2_no": "Not using Ed", "skip_ed": "My units do not use Ed",
        "step3": "Check your units", "step3_do": "This semester is chosen for you. Have a look to make sure.", "step3_ok": "{n} units: {list}", "choose": "Choose units", "change": "Change",
        "step4": "First sync", "step4_do": "Gets your files onto this computer, so you can read and search them offline. It can take a few minutes.", "step4_ok": "Synced", "start_sync": "Start",
        "token": "Connect Ed", "token_1": "Open the token page on Ed (in your browser)", "token_2": "Choose Create Token, give it any name, and copy the result",
        "token_3": "Paste it below", "token_box": "Ed token", "token_do": "Connect", "token_note": "The token stays on this computer. You can delete it on the same Ed page at any time.",
        "units": "Choose units", "units_do": "Ticked units bring in their files, posts and due dates.", "units_ed": "Only on Ed", "save": "Save", "units_none": "No units found on Moodle",
        "saved": "Saved", "start_failed": "Could not set it to start with the computer. If a security program asks, choose Allow, then try again.", "start_allow": "One more step, which your Mac leaves to you: find woban, which is Anban, on the Login Items page that just opened and switch it on.", "ed_ok": "Ed is connected", "ed_bad": "Ed did not accept this token. Copy it again and make sure you have all of it.", "ed_off": "Fine, Ed will not be mentioned again. You can connect it in Settings later.",
        "ed_net": "Cannot reach Ed. Check your connection and try again.", "pick_one": "Choose at least one unit", "no_browser": "No Chrome, Edge or Brave found. Install one, then sign in.",
        "joined": "Connected. Reopen that app and ask it “What do I have due this week?”", "join_quit": "Claude is still open. Quit it completely (tray icon, right-click, Quit), then press Connect again.",
        "join_bad": "Could not connect it: its settings file is not in the expected format.", "gone": "This file is no longer here. It may have been replaced. Sync, then try again.",
        "s_account": "Accounts and units", "s_moodle_ok": "Signed in. The pet keeps it that way", "s_moodle_no": "Not signed in", "s_moodle_again": "Sign in again",
        "s_pages": "Where university pages open", "s_pages_do": "Anban's window is already signed in, so there is no Okta step.", "s_pages_ours": "Anban's window", "s_pages_usual": "My usual browser",
        "s_ed_ok": "Connected", "s_ed_no": "Not connected", "s_ed_off": "Set to not use Ed", "s_ed_change": "Change token", "s_units": "My units", "s_units_none": "None chosen",
        "s_sync": "Sync", "s_auto": "Sync by itself", "s_auto_do": "While the pet is on the desktop, new files and posts arrive every hour.", "s_size": "Largest file", "s_size_do": "Bigger files are not downloaded, only linked.",
        "s_any": "No limit", "s_video": "Download recordings", "s_video_do": "One recording is often several hundred MB, so this is off.",
        "s_pet": "Desktop pet", "s_name": "Its name", "s_name_do": "Used when it says hello and reminds you.", "s_start": "Start with the computer", "s_start_do": "Your pet is there as soon as you sign in to your computer, so no reminder is missed.", "s_lang": "Language", "s_lang_auto": "Same as the system",
        "s_zone": "Campus", "s_zone_do": "Moodle shows times in this time zone.", "z_my": "Malaysia", "z_au": "Australia (Melbourne)", "z_id": "Indonesia", "z_other": "Other",
        "s_looks": "Looks and moves", "s_looks_do": "Change to one you like and choose what it does.", "s_looks_go": "Choose",
        "looks": "Looks and moves", "looks_do": "Click one and the pet on your desktop changes right away.", "looks_back": "Back to the guide",
        "look_wombat": "Wombat", "look_koala": "Koala", "look_penguin": "Little penguin", "look_cockatoo": "Cockatoo", "look_kangaroo": "Kangaroo", "look_echidna": "Echidna", "look_cat": "Ginger cat",
        "moves": "Moves", "moves_do": "Click one to see it once. Your pet also does one by itself every minute or two, and only studies when something is due within a day. Switch off what you do not like.",
        "pack_study": "Study", "move_read": "Read", "move_type": "Type", "move_think": "Think", "pack_sport": "Sport", "move_jump": "Jump", "move_exercise": "Exercise", "move_lift": "Lift weights",
        "pack_music": "Music", "move_listen": "Listen", "move_dance": "Dance", "pack_snack": "Food and drink", "move_coffee": "Coffee", "move_snack": "Snack",
        "pack_play": "Play", "move_butterfly": "Butterfly", "move_bubble": "Bubble gum", "pack_rest": "Rest", "move_yawn": "Yawn", "move_nap": "Take a nap",
        "pack_hello": "Saying hello", "move_wave": "Wave", "move_love": "Send love", "pack_walk": "Walking", "move_walk": "Walk around",
        "s_ai": "AI apps", "s_ai_do": "Once connected, you can ask about your files and due dates. The app can only read. It cannot hand in work or post.", "s_ai_none": "No supported AI app was found on this computer. Install Claude, then come back.",
        "s_join": "Connect", "s_joined": "Connected", "s_rejoin": "Connect again",
        "s_data": "Data and help", "s_folder": "Folder with your files", "s_open": "Open", "s_help": "Check for problems", "s_help_do": "Sign-in, connection, disk space and sync, all at once.", "s_check": "Check",
        "s_version": "Version", "s_update": "Version {v} is available", "s_update_do": "Download the new folder and double-click Install-Windows in it (Install-Mac on a Mac). Your data and sign-ins stay.", "s_update_now": "Update", "s_updating": "Updating. This takes a minute or two, then your pet opens again by itself.",
        "s_update_failed": "The update did not work. Your current version still works. Check your connection and try again.", "s_look": "Check for updates", "s_get": "Download",
        "no_update": "No new version found.", "look_net": "Cannot reach GitHub. Check your connection and try again.", "update_busy": "Your files are syncing. Update when that is done.",
        "help": "Results", "h_fine": "Everything works", "h_bad": "{n} things need attention", "h_browser": "Browser for signing in", "h_browser_no": "No Chrome, Edge or Brave found. Install one",
        "h_disk": "Disk space", "h_disk_ok": "{n} GB left", "h_disk_no": "Only {n} GB left, files may not fit", "h_moodle": "Moodle", "h_ed": "Ed", "h_sync": "Sync",
        "h_net": "No connection. Check your network", "h_ok": "Works", "h_ed_bad": "The token no longer works. Use a new one", "h_sync_old": "{t}, that is a while ago", "h_report": "For the person helping you",
        "h_report_do": "It holds no passwords or tokens, so you can copy all of it and send it (in Chinese).", "h_report_open": "Make a detailed report", "report": "Detailed report", "copy": "Copy", "copied": "Copied", "h_report_go": "Report the problem on GitHub",
        "expired": "This window has expired", "expired_do": "Click the pet on your desktop to open it again.", "broke": "This page did not open", "broke_do": "Try again. If it keeps happening, quit the pet and open it again.", "wrong": "There is no such page", "wrong_do": "Use the tabs above.",
    },
}
# 原网站上已经有的页面不再自己做一份，直接去那里。成绩先列分数，每门课的详情去 Moodle
ED_HOME = "https://edstem.org/au/dashboard"
LISTED = 6                                               # 待办右边那一列，新公告和新课件先列这么多
TABS = (("todo", "/todo"), ("files", "/"), ("ed", ED_HOME), ("grades", "/grades"), ("settings", "/settings"))
# 操作做完后页面上方说的话，只认这几个，网址里写别的不会显示
SAID = ("saved", "start_failed", "start_allow", "ed_ok", "ed_bad", "ed_off", "ed_net", "pick_one", "no_browser", "joined", "join_quit", "join_bad", "gone", "no_update", "look_net", "update_busy")
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
Colours = Mapping[str, int]


def esc(text) -> str:
    return html.escape(str(text if text is not None else ""), quote=True)


def link(path: str, /, **params) -> str:
    query = urllib.parse.urlencode({k: v for k, v in params.items() if v not in ("", None)})
    return esc(path + ("?" + query if query else ""))


def figure(look: str, mood: str = "calm", name: str = "") -> str:
    """桌宠画成 SVG：同一行里颜色相同的连成一段。"""
    paths: dict[str, list[str]] = {}
    for y, row in enumerate(pet_art.portrait(mood, look)):
        x = 0
        while x < len(row):
            n = 1
            while x + n < len(row) and row[x + n] == row[x]:
                n += 1
            if colour := row[x]:
                paths.setdefault(colour, []).append(f"M{x} {y}h{n}v1h-{n}z")
            x += n
    body = "".join(f'<path fill="{fill}" d="{"".join(d)}"/>' for fill, d in paths.items())
    label = f'role="img"><title>{esc(name)}</title>' if name else 'aria-hidden="true">'
    return f'<svg viewBox="0 0 {pet_art.BODY_W} {pet_art.BODY_H}" shape-rendering="crispEdges" {label}{body}</svg>'


class Pages:
    """一次请求用的页面。lang、csrf 和课程颜色对每一页都一样。学校邮箱、OnTrack 和考勤的页面在 desk_service_pages.py 里加上。"""

    words = WORDS
    said_words: tuple[str, ...] = SAID
    style = STYLE
    more: tuple[tuple[str, str], ...] = ()       # 另外接上的几个标签：(文字的 key, 网址)

    def __init__(self, lang: str, csrf: str, mood: str = "calm", said: str = "", slots: Colours | None = None, bare: bool = False, name: str = "",
                 known: Mapping[str, Unit] | None = None, look: str = DEFAULT):
        """name：用户给桌宠起的名字。look：它现在是哪个形象。known：课号 -> 那门课（units.known）。bare：不要顶栏。引导没走完时别的页面都还是空的，标签只会让人分心。"""
        self.lang, self.csrf, self.mood, self.said = lang, csrf, mood, said if said in self.said_words else ""
        self.slots, self.bare, self.name, self.known, self.look = slots or {}, bare, name, known or {}, look
        self.read: dict[str, float] = {}                 # 看过的（见 pet_alerts.unseen）
        self.number = ""                                 # 这一页待办的编号（见 desk.Desk.list_page）

    def t(self, key: str, **values) -> str:
        return self.words[self.lang][key].format(**values)

    # ---- 零件

    def shell(self, title: str, body: str, current: str = "", query: str = "", style: str = "") -> str:
        tabs = "".join(f'<a {self.out(path)}>{self.t(key)}<i aria-hidden="true">↗</i></a>' if self.out(path) else
                       f'<a href="{path}"{" aria-current=page" if key == current else ""}>{self.t(key)}</a>' for key, path in (*TABS[:-1], *self.more, TABS[-1]))
        top = (f'<header class="bar{" many" if self.more else ""}"><div>{figure(self.look, self.mood, self.name)}<nav>{tabs}</nav>'
               f'<form class="find" action="/search"><input type="search" name="q" value="{esc(query)}" placeholder="{self.t("search_hint")}" '
               f'aria-label="{self.t("search_hint")}"{" autofocus" if current == "search" else ""}><button>{self.t("search")}</button></form></div></header>')
        said = f'<div class="say" role="status"><p>{self.t(self.said)}</p></div>' if self.said else ""
        away = f'<form id="out" method="post" action="/do/out" hidden><input type="hidden" name="csrf" value="{esc(self.csrf)}"><input type="hidden" name="url"><input type="hidden" name="back"></form>'
        return theme.shell(f"{title} · {NAMES[self.lang]}", f"{'' if self.bare else top}<main>{said}{body}</main>{away}<script>{SCRIPT}</script>", self.style + style, self.lang, f"/favicon.ico?look={self.look}")

    def head(self, title: str, side: str = "", under: str = "") -> str:
        return f'<div class="head"><h1>{esc(title)}</h1>{side}{f"<p>{under}</p>" if under else ""}</div>'

    def form(self, action: str, inner: str, /, **hidden) -> str:
        fields = "".join(f'<input type="hidden" name="{esc(k)}" value="{esc(v)}">' for k, v in {"csrf": self.csrf, **hidden}.items())
        return f'<form method="post" action="/do/{action}">{fields}{inner}</form>'

    def button(self, action: str, label: str, quiet: bool = False, **hidden) -> str:
        return self.form(action, f'<button class="do{" quiet" if quiet else ""}">{esc(label)}</button>', **hidden)

    def go(self, path: str, label: str, quiet: bool = False) -> str:
        return f'<a class="do{" quiet" if quiet else ""}" href="{esc(path)}">{esc(label)}</a>'

    def banner(self, title: str, text: str, side: str = "") -> str:
        return f'<div class="say"><p><b>{esc(title)}</b>{esc(text)}</p>{side}</div>'

    def sign_in(self, signing: bool, back: str) -> str:
        """没登录时每一页上方的提示。"""
        if signing:
            return self.banner(self.t("signing"), self.t("signing_do"))
        return self.banner(self.t("out"), self.t("out_do"), self.button("sign-in", self.t("sign_in"), back=back))

    def colour(self, course: str | None) -> str:
        return f'style="--c:{theme.unit_colour(dict(self.slots), course)}"'

    def unit(self, course: str) -> Unit:
        return self.known.get(theme.unit_key(course)) or unit_names.of(course)

    def full(self, course: str) -> str:
        """课号加课名，用在一句话或一张单子里。"""
        u = self.unit(course)
        return f"{u.label} {u.name}".strip() if u.codes else u.key

    def chip(self, course: str | Unit | None) -> str:
        """课号的色块。两个课号合开的课两个都写。"""
        if not course:
            return "<span></span>"
        u = self.unit(course) if isinstance(course, str) else course
        return f'<span class="unit" {self.colour(u.key)}>{"".join(f"<i>{esc(c)}</i>" for c in u.codes or (u.key,))}</span>'

    def out(self, url: str | None) -> str | None:
        """外面的网页不在这个窗口里开（SCRIPT 交给 /do/out，见 desk.Desk.visit）。只认 http(s)。"""
        return f'href="{esc(url)}" target="_blank" rel="noreferrer"' if url and url.startswith(("https://", "http://")) else None

    def _cells(self, course: str | None, title: str, under: str, end: str, more: str) -> str:
        name = esc(self.unit(course).name) if course else ""
        under = " · ".join(x for x in (name if name != esc(title) else "", under) if x)
        return (f'{self.chip(course)}<span class="t">{esc(title)}</span>{f"<small>{under}</small>" if under else ""}{f"<small>{more}</small>" if more else ""}'
                f'{f"<span class=end>{end}</span>" if end else ""}')

    def line(self, course: str | None, title: str, under: str = "", end: str = "", attrs: str | None = None, more: str = "") -> str:
        """一行：课号、标题、右边的时间或数量，下面小字是课名和 under，more 再另起一行。attrs 有值时整行可以点。"""
        inner = self._cells(course, title, under, end, more)
        return f'<a class="line" {attrs}>{inner}</a>' if attrs else f'<div class="line">{inner}</div>'

    def file(self, path: str, title: str, course: str | None = None, under: str = "", end: str = "", page: str = "", more: str = "") -> str:
        """一个课件。PDF 在浏览器里直接看，还能翻到第几页；别的用电脑上的软件打开。"""
        if path.lower().endswith(".pdf"):
            anchor = f"#page={page}" if page else ""
            return self.line(course, title, under, end, f'href="{link("/view", path=path)}{anchor}" target="_blank"', more)
        return self.form("open", f'<button class="line">{self._cells(course, title, under, end, more)}</button>', path=path)

    def tabs(self, items: Iterable[tuple[str, str, bool, str | None]]) -> str:
        """(文字, 网址, 是不是现在这个, 课号或 None)。有课号的写课号和课名。"""
        out = []
        for label, url, here, course in items:
            colour = self.colour(course) if course else 'style="--p:var(--paper)"'
            text = f"{esc(self.unit(course).label)}<small>{esc(self.unit(course).name)}</small>" if course else esc(label)
            out.append(f'<a href="{url}" {colour}{" aria-current=true" if here else ""}>{text}</a>')
        return f'<nav class="tabs">{"".join(out)}</nav>'

    # ---- 时间

    def clock(self, ts: float) -> str:
        return f"{datetime.fromtimestamp(ts):%H:%M}"

    def date(self, ts: float) -> str:
        at = datetime.fromtimestamp(ts)
        return f"{at.month}月{at.day}日" if self.lang == "zh" else f"{at.day} {MONTHS[at.month - 1]}"

    def moment(self, iso: str | None) -> str:
        """帖子、文件、同步的时间：今天的只说几点，其他说日期。"""
        try:
            at = parse_iso(iso or "").astimezone()
        except ValueError:
            return ""
        day = datetime.now().date()
        if at.date() == day:
            return f"{self.t('today').lower()} {at:%H:%M}"
        return f"{self.date(at.timestamp())} {at:%H:%M}" if (day - at.date()).days < 7 else self.date(at.timestamp())

    def span(self, seconds: float) -> str:
        m, s = divmod(int(seconds), 60)
        return self.t("minutes", m=m, s=s) if m else self.t("seconds", s=s)

    # ---- 待办

    def todo(self, data: dict | None, checked: float | None, now: float, *, banner: str = "", failed: bool = False, never: bool = False) -> str:
        t = self.t
        side = self.button("check", t("check"), quiet=True, back="/todo")
        under = t("failed") if failed and not checked else (t("checked", t=self.clock(checked)) + ("。" if self.lang == "zh" else ". ") + t("failed")
                                                             if failed and checked else t("checked", t=self.clock(checked)) if checked else "")
        out = [banner, self.head(t("week"), side, under)]
        if never:
            out.insert(0, self.banner(t("never"), t("never_do"), self.go("/setup", t("guide"))))
        if data is None:
            if not failed:
                out.append(f'<p class="soft">{t("checking")}</p>')
            return self.shell(t("todo"), "".join(out), "todo")
        due = pet_alerts.upcoming(data, now)
        by_day: dict[int, list[dict]] = {}
        today = datetime.fromtimestamp(now).date()
        for d in due:
            by_day.setdefault((datetime.fromtimestamp(d["due_ts"]).date() - today).days, []).append(d)
        left = [self._strip(by_day, today)]
        if drafts := data.get("drafts") or []:
            rows = "".join(f'<li>{self.line(a.get("course"), a.get("name") or "", self._draft(a.get("due_ts"), now), self._when(a.get("due_ts")), self.out(a.get("url")))}</li>' for a in drafts)
            left.insert(0, f'<section class="group drafts" id="drafts"><h3 class="late">{t("drafts")}</h3><div><p class="soft">{t("drafts_say")}</p><ul>{rows}</ul></div></section>')
        missing = pet_alerts.missing(data)
        if missing:
            rows = "".join(f'<li>{self.line(m.get("course"), m.get("name") or "", "", t("was_due", t=self.date(m["due_ts"])) if m.get("due_ts") else "", self.out(m.get("url")))}</li>'
                           for m in missing)
            left.append(f'<section class="group"><h3 class="late">{t("missing")}</h3><div><p class="soft">{t("missing_say")}</p><ul>{rows}</ul></div></section>')
        for gap in sorted(by_day):
            rows = "".join(f"<li>{self._due(d, now)}</li>" for d in by_day[gap])
            ts = by_day[gap][0]["due_ts"]
            left.append(f'<section class="group" id="d{gap}"><h3>{self._day(gap, ts)}<small>{self.date(ts)}</small></h3><ul>{rows}</ul></section>')
        if not due and not pet_alerts.signed_out(data):      # 没登录时查不全，不能说“没有要交的”
            left.append(f'<p class="group">{t("none_due")}</p>')
        out.append(f'<div class="two"><div>{"".join(left)}</div><div class="narrow">{self._fresh(data, now)}</div></div>')
        return self.shell(t("todo"), "".join(out), "todo")

    def _day(self, gap: int, ts: float) -> str:
        return {0: self.t("today"), 1: self.t("tomorrow")}.get(gap) or self.t("days").split()[datetime.fromtimestamp(ts).weekday()]

    def _strip(self, by_day: dict[int, list[dict]], today) -> str:
        cells = []
        for gap in range(7):
            day = today + timedelta(days=gap)
            items = by_day.get(gap, [])
            bars = "".join(f"<i {self.colour(d.get('course'))}></i>" for d in items[:5])
            name = self.t("today") if gap == 0 else self.t("days").split()[day.weekday()]
            inner = f"<span>{name}</span><b>{day.day}</b>{bars}"
            cells.append(f'<a href="#d{gap}" aria-label="{esc(name)} {day.day}, {len(items)}">{inner}</a>' if items else f"<div>{inner}</div>")
        return f'<div class="days">{"".join(cells)}</div>'

    def _draft(self, due_ts: float | None, now: float) -> str:
        w = pet_alerts.WORDS[self.lang]
        return "" if not due_ts else f'<b class="late">{esc(w["due"].format(left=pet_alerts.left(due_ts - now, self.lang)) if due_ts > now else self.t("past"))}</b>'

    def _when(self, due_ts: float | None) -> str:
        return esc(self.t("was_due", t=f"{self.date(due_ts)} {self.clock(due_ts)}")) if due_ts else self.t("no_due")

    def _due(self, d: dict, now: float) -> str:
        real = pet_alerts.is_deadline(d)
        state = d.get("state") if real else None
        soon = real and state != "submitted" and d["due_ts"] - now < 24 * 3600
        when = f'<span class="{"late" if soon else ""}">{self.clock(d["due_ts"])}</span>'
        under = pet_alerts.WORDS[self.lang]["due"].format(left=pet_alerts.left(d["due_ts"] - now, self.lang)) if soon else "" if real else self.t("opens")
        said = f'<b class="late">{self.t("draft")}</b>' if state == "draft" else self.t("submitted") if state == "submitted" else ""
        return self.line(d.get("course"), d.get("activity") or d.get("name") or "", " · ".join(x for x in (said, esc(d.get("where") or ""), esc(under)) if x), when, self.out(d.get("url")))

    def block(self, title: str, rows: list[str], more: str = "", anchor: str = "", new: bool = False) -> str:
        """new：里面有还没看过的，显示到屏幕上时要告诉桌宠（见 SCRIPT）。"""
        about = (f' id="{anchor}"' if anchor else "") + (f' data-seen="{link("/seen", page=self.number, kind=anchor)}"' if new else "")
        return f'<section{about}><h2>{esc(title)}</h2><ul class="list">{"".join(f"<li>{r}</li>" for r in rows)}</ul>{more}</section>'

    def extras(self, data: dict, now: float) -> list[str]:
        """右边那一列最上面，另外接上的那几样。"""
        return []

    def _fresh(self, data: dict, now: float) -> str:
        """右边一列：这几天新出来的东西。卡片上的几个数字点进来就是这里，两边都照 pet_alerts.unseen 算。"""
        t, out = self.t, self.extras(data, now)
        none, days = [], data.get("days") or 7            # 一条都没有的平时不显示，从那个数字点进来才说一声没有
        count, fresh, every = pet_alerts.unseen(data, self.read, now), pet_alerts.unseen(data, self.read, now, pet_alerts.STAY), pet_alerts.arrivals(data, now)

        def shelf(kind: str, title: str, row: Callable[[dict], str], more: str = "", top: Callable[[dict], bool] = lambda x: True, words: tuple[str, str] = ("more_new", "more_new"),
                  after: str = "", empty: str = "") -> None:
            """没看过的列出来，多的和看过的各收成一栏。top：值得列在外面的；words：收起来那一栏在外面有列、没有列时分别怎么说。empty：一条都没有时说的话。"""
            new = fresh[kind]
            seen = [x for _, x in every[kind] if x not in new]
            shown = [x for x in new if top(x)][:LISTED]
            rest = [x for x in new if x not in shown]
            rows = [row(x) for x in shown]
            for name, word, items in (("new", words[0 if shown else 1], rest), ("old", "looked", seen)):
                if items:
                    rows.append(f'<details id="{kind}-{name}"><summary{"" if name == "new" else " class=soft"}>{t(word, n=len(items))}</summary>{"".join(row(x) for x in items)}</details>')
            rows += [after] if after else []
            if rows:
                out.append(self.block(title, rows, more if new else "", kind, bool(count[kind])))
            else:
                none.append(f'<section id="{kind}" class="empty"><h2>{esc(title)}</h2><p class="soft">{esc(empty)}</p>{more}</section>')

        def reply(r: dict) -> str:
            return self.line(r.get("course") or str(r["ref"]).split("#")[0], r.get("title") or "", esc(t("unread", n=r["new"])), "", self.out(r.get("url")))
        past = pet_alerts.replies(data, now)[1]
        shelf("replies", t("replies"), reply, top=lambda r: bool(r.get("mine_or_watched")), words=("replies_more", "replies_n"),
              after=f'<details id="replies-past"><summary class="soft">{t("replies_old", n=len(past))}</summary>{"".join(reply(r) for r in past)}</details>' if past else "", empty=t("no_replies"))
        shelf("news", t("news"), lambda n: self.line(n.get("course"), n.get("title") or "", esc(self.moment(n.get("time"))), "", self.out(n.get("url"))),
              empty=t("no_news_out") if pet_alerts.signed_out(data) else t("no_news", d=days))
        if changed := [c for c in data.get("changes") or [] if c.get("kind") == "deadline_changed"][:5]:
            out.append(self.block(t("changed"), [self.line(c.get("course"), c.get("title") or "", esc(self.moment(c.get("after"))), "", self.out(c.get("url"))) for c in changed]))
        shelf("files", t("new_files"), lambda f: self.file(f["path"], f["path"].rsplit("/", 1)[-1], f.get("course"), esc(f.get("activity") or "") if f.get("id") else ""),
              f'<p style="margin-top:10px"><a href="/">{t("all_files")}</a></p>', empty=t("no_files", d=days))
        if lessons := (data.get("ed_lessons") or [])[:6]:
            out.append(self.block(t("lessons"), [self.line(x.get("course"), x.get("title") or "", "", "", self.out(x.get("url"))) for x in lessons]))
        return "".join(none) + ("".join(out) or f'<p class="soft nothing">{t("nothing_new")}</p>')

    # ---- 搜索

    def search(self, query: str, course: str, units: list[str], files: list[dict], hits: list[dict], posts: list[dict], more: str = "") -> str:
        """more：另外接上的里面搜到的，已经拼好。"""
        t = self.t

        def replied(p: dict) -> str:
            return f'<span class="soft">{t("n_replies", n=p["reply_count"])}</span>' if p.get("reply_count") else ""
        if not query:
            return self.shell(t("search"), self.head(t("search"), "", t("s_empty")), "search")
        tabs = self.tabs([(t("all"), link("/search", q=query), not course, None),
                          *((u, link("/search", q=query, course=u), u == course, u) for u in units)]) if len(units) > 1 else ""
        out = [self.head(t("searching", q=query)), tabs]
        if files:
            rows = "".join(f'<li>{self.file(r["path"], r["title"], r["course"], esc(r["section"]))}</li>' for r in files)
            out.append(f'<section class="gap"><h2>{t("s_files")}</h2><ul class="list" style="margin-top:10px">{rows}</ul></section>')
        out.append(more)
        if hits:
            rows = ""
            for h in hits:
                page = m[1] if (m := re.match(r"p\.(\d+)", h.get("loc") or "")) else ""
                snippet = esc(h["snippet"]).replace("«", "<b>").replace("»", "</b>")
                *folders, name = h["path"].split("/")              # 课号旁边已经有了，只说哪一周
                where = esc(folders[-1]) if len(folders) > 1 else ""
                rows += f'<li>{self.file(h["path"], name, h["course"], where, esc(h.get("loc")) if page else "", page, snippet)}</li>'
            out.append(f'<section class="gap"><h2>{t("s_text")}</h2><ul class="list" style="margin-top:10px">{rows}</ul></section>')
        if posts:
            rows = "".join(f'<li>{self.line(p["course"], p["title"] or "", self.moment(p.get("created_at")), replied(p), self.out(p.get("url")), esc(p.get("snippet")))}</li>' for p in posts)
            out.append(f'<section class="gap"><h2>{t("s_ed")}</h2><ul class="list" style="margin-top:10px">{rows}</ul></section>')
        if not (files or hits or posts or more):
            out.append(f'<p class="soft">{t("s_none")}</p>')
        return self.shell(t("search"), "".join(out), "search", query)

    # ---- 成绩

    def grades(self, units: list[dict], banner: str = "") -> str:
        """units 见 desk.marks()。这里只列分数，评语、权重和别的都在 Moodle 上。"""
        t = self.t
        if banner:
            return self.shell(t("grades"), banner + self.head(t("grades")) + self._final(), "grades")
        if not units:
            return self.shell(t("grades"), self.head(t("grades"), "", t("g_no_units")) + self.go("/units", t("choose")) + f'<div class="gap">{self._final()}</div>', "grades")
        out = []
        for u in units:
            rows = "".join(f'<li><span>{esc(x["item"])}</span><b>{esc(x["mark"])}</b></li>' for x in u["items"]) or f'<li class="soft">{t("g_none")}</li>'
            out.append(f'<section class="marks">{self.chip(u["unit"])}<div><header><h2>{esc(u["unit"].name or u["unit"].label)}</h2>'
                       f'<a {self.out(u["url"])}>{t("details")} ↗</a></header><ul>{rows}</ul></div></section>')
        return self.shell(t("grades"), self.head(t("grades"), "", t("g_note")) + self._final() + "".join(out), "grades")

    def _final(self) -> str:
        """去学校网站看总评。没登录 Moodle 也能去。"""
        t = self.t
        acts = f'<div class="acts"><a class="do" {self.out(RESULTS)}>{t("g_final_go")} ↗</a><a class="do quiet" {self.out(WES_RESULTS)}>WES ↗</a></div>'
        return self.banner(t("g_final"), t("g_final_do"), acts)

    # ---- 同步

    def progress(self, run: dict) -> str:
        """run：units 是要同步的课号，current 是正在做的那格，past 是做完的，latest 是刚拿到的文件，seconds 是用了多久。"""
        t, cells = self.t, []
        for key, label in [*((["ed", t("sync_ed")],) if run["ed"] else ()), *([u, u] for u in run["units"]), ["index", t("sync_index")]]:
            state = "past" if key in run["past"] else "on" if key == run["current"] else ""
            colour = self.colour(key) if key in run["units"] else 'style="--c:#575e74"'
            words = f"<b>{esc(self.unit(key).label)}</b><small>{esc(self.unit(key).name)}</small>" if key in run["units"] else f"<b>{esc(label)}</b>"
            cells.append(f'<span class="{state}" {colour}>{words}</span>')
        return (f'<div class="run">{"".join(cells)}</div><p>{esc(run["latest"] or t("sync_wait"))}</p>'
                f'<p class="soft">{t("syncing_do", t=self.span(run["seconds"]))}</p>')

    def result(self, status: dict) -> tuple[str, str]:
        """上次同步的结果：标题和说明。"""
        t = self.t
        moodle, ed, errors = status.get("moodle") or {}, status.get("ed") or {}, status.get("errors") or {}
        say = [t("sync_got", files=moodle.get("downloaded") or 0, posts=ed.get("new_threads") or 0, replies=ed.get("new_replies") or 0)]
        for name, word in (("moodle", "err_moodle"), ("ed", "err_ed"), ("index", "err_index"), ("web_notes", "err_web")):
            if name in errors:
                say.append(t(word))
        if moodle.get("too_large"):
            say.append(t("sync_big", n=moodle["too_large"]))
        if (status.get("index") or {}).get("failed"):
            say.append(t("sync_scan", n=status["index"]["failed"]))
        if status.get("sync_state") != "partial":
            return t("sync_done"), "\n".join(say)
        return t("sync_part"), "\n".join([*say, t("sync_part_do")])

    def sync(self, run: dict | None, status: dict, last: str | None, busy: bool, banner: str = "") -> str:
        t = self.t
        if run:
            return self.shell(t("syncing"), self.head(t("syncing")) + self.progress(run), "settings")
        side = self.button("sync", t("sync_now"), back="/sync")
        out = [banner, self.head(t("sync"), side, t("sync_do"))]
        if busy:
            out.append(self.banner(t("sync_busy"), t("sync_busy_do")))
        elif last:
            title, text = self.result(status)
            out.append(f'<h2>{esc(title)}</h2><p class="soft">{esc(t("sync_last", t=self.moment(last)))}</p>'
                       + "".join(f'<p style="margin-top:8px">{esc(x)}</p>' for x in text.splitlines()))
        else:
            out.append(f'<p class="soft">{t("sync_never")}</p>')
        return self.shell(t("sync"), "".join(out), "settings")

    # ---- 引导

    def setup(self, s: dict) -> str:
        """s：signed_in、signing、ed（"on"/"off"/None）、units（课号）、synced、run、start（开机启动：True/False/None 不能设）"""
        t = self.t
        done = [s["signed_in"], s["ed"] is not None, bool(s["units"]) and s["confirmed"], s["synced"] and not s["run"]]
        now = done.index(False) if False in done else 4
        steps = []

        def step(i: int, title: str, do: str, ok: str, acts: str, after: str = "", more: str = "") -> None:
            state = "ok" if done[i] else "now" if i == now else ""
            text = ok if done[i] else do
            buttons = after if done[i] else acts if i == now else ""
            steps.append(f'<section class="step {state}"><i aria-hidden="true">{"✓" if done[i] else i + 1}</i><div><h2>{title}</h2><p class="soft">{esc(text)}</p></div>'
                         f'<div class="acts">{buttons}</div>{f"<div class=more>{more}</div>" if more else ""}</section>')

        step(0, t("step1"), t("signing_do") if s["signing"] else t("step1_do"), t("step1_ok"),
             "" if s["signing"] else self.button("sign-in", t("sign_in"), back="/setup"))
        step(1, t("step2"), t("step2_do"), t("step2_ok") if s["ed"] == "on" else t("step2_no"),
             self.go("/ed-token?back=/setup", t("ed_link")) + self.button("no-ed", t("skip_ed"), quiet=True, back="/setup"),
             self.go("/ed-token?back=/setup", t("change") if s["ed"] == "on" else t("ed_link"), quiet=True))
        step(2, t("step3"), t("step3_do"), t("step3_ok", n=len(s["units"]), list=("、" if self.lang == "zh" else ", ").join(map(self.full, s["units"]))),
             self.go("/units?back=/setup", t("choose")), self.go("/units?back=/setup", t("change"), quiet=True))
        step(3, t("step4"), t("step4_do"), t("step4_ok"), "" if s["run"] else self.button("sync", t("start_sync"), back="/setup"), "",
             self.progress(s["run"]) if s["run"] else "")
        ready = now == 4
        title = t("ready") if ready else t("hello_with", name=self.name) if self.name else t("hello")
        name = (f'<p class="named">{t("name_is", name=f"<b>{esc(self.name)}</b>")} <a href="/setup?rename=1">{t("rename")}</a> <a href="/pet">{t("relook")}</a></p>' if self.name and not s["rename"]
                else f'<label class="ask" for="pet-name">{t("name_ask")}</label>{self.name_form("/setup", True)}')
        top = (f'<div class="start">{figure(self.look, "happy" if ready or self.name else "calm", self.name)}<div><h1>{esc(title)}</h1>'
               f'<p class="soft">{t("ready_do" if ready else "hello_do")}</p>{name}</div></div>')
        end = ""
        if ready:
            start = self._switch("autostart", s["start"], t("s_start"), back="/setup")
            end = (f'<div class="gap">{self._set(t("s_start"), t("s_start_do"), start)}</div>'
                   f'<p style="margin-top:24px">{self.go("/todo", t("go_todo"))}</p>')
        return self.shell(t("ready" if ready else "hello"), top + "".join(steps) + end)

    def token(self, back: str) -> str:
        t = self.t
        body = (f'<ol><li><a {self.out(TOKEN_PAGE)}>{t("token_1")}</a></li><li>{t("token_2")}</li><li>{t("token_3")}</li></ol>'
                f'<input type="password" name="token" autocomplete="off" required aria-label="{t("token_box")}" placeholder="{t("token_box")}">'
                f'<div><button class="do">{t("token_do")}</button></div><small>{t("token_note")}</small>')
        return self.shell(t("token"), self.head(t("token")) + self.form("ed", f'<div class="token">{body}</div>', back=back), "settings")

    def units(self, rows: list[dict], back: str, banner: str = "") -> str:
        """rows：key、unit（units.Unit）、name（带学期的全名）、on、ed_only"""
        t = self.t
        if banner:
            return self.shell(t("units"), banner + self.head(t("units"), "", t("units_do")), "settings")
        if not rows:
            return self.shell(t("units"), self.head(t("units"), "", t("units_none")), "settings")
        only = f' <small>{t("units_ed")}</small>'
        items = "".join(f'<li><label><input type="checkbox" name="unit" value="{esc(r["key"])}"{" checked" if r["on"] else ""}>{self.chip(r["unit"]) if r["unit"].codes else "<span></span>"}'
                        f'<span>{esc(unit_names.LEADING.sub("", r["name"]) or r["name"])}{only if r["ed_only"] else ""}</span></label></li>' for r in rows)
        form = self.form("units", f'<ul class="list pick">{items}</ul><div class="foot"><button class="do">{t("save")}</button></div>', back=back)
        return self.shell(t("units"), self.head(t("units"), "", t("units_do")) + form, "settings")

    # ---- 设置

    def _set(self, title: str, text: str, control: str) -> str:
        return f'<div class="set"><div><b>{esc(title)}</b>{f"<small>{esc(text)}</small>" if text else ""}</div>{control}</div>'

    def name_form(self, back: str, focus: bool = False) -> str:
        """给桌宠起名字。名字由用户定，我们不替它取。"""
        t = self.t
        return self.form("set", f'<input id="pet-name" type="text" name="value" value="{esc(self.name)}" maxlength="{NAME_MAX}" autocomplete="off" placeholder="{t("name_hint")}"{" autofocus" if focus else ""}>'
                         f'<button class="do quiet">{t("save")}</button>', key="name", back=back)

    def _group(self, title: str, *rows: str, under: str = "") -> str:
        return f'<section class="sets"><h2>{title}</h2>{f"<p class=soft>{under}</p>" if under else ""}<div>{"".join(rows)}</div></section>'

    def _switch(self, key: str, on: bool, label: str, back: str = "/settings") -> str:
        return self.form("set", f'<button class="switch" role="switch" aria-checked="{"true" if on else "false"}" aria-label="{esc(label)}"></button>',
                         key=key, value="0" if on else "1", back=back)

    def _choose(self, key: str, value: str, options: list[tuple[str, str]], label: str) -> str:
        if value not in {v for v, _ in options}:
            options = [*options, (value, self.t("z_other") if key == "timezone" else value)]
        rows = "".join(f'<option value="{esc(v)}"{" selected" if v == value else ""}>{esc(name)}</option>' for v, name in options)
        return self.form("set", f'<select name="value" aria-label="{esc(label)}">{rows}</select><button class="do quiet">{self.t("save")}</button>', key=key, back="/settings")

    def settings(self, s: dict, more: str = "") -> str:
        """more：另外能接的那一组，已经拼好。"""
        t, group = self.t, self._group
        ed = {"on": t("s_ed_ok"), "off": t("s_ed_off")}.get(s["ed"] or "", t("s_ed_no"))
        apps = [self._set(a["name"], t("s_joined") if a["on"] else "", self.button("connect", t("s_rejoin") if a["on"] else t("s_join"), quiet=True, app=a["key"]))
                for a in s["apps"]]
        sizes = [("50", "50 MB"), ("100", "100 MB"), ("300", "300 MB"), ("1000", "1 GB"), ("0", t("s_any"))]
        zones = [("Asia/Kuala_Lumpur", t("z_my")), ("Australia/Melbourne", t("z_au")), ("Asia/Jakarta", t("z_id"))]
        return self.shell(t("settings"), s["banner"] + self.head(t("settings")) + group(
            t("s_account"),
            self._set("Moodle", t("s_moodle_ok") if s["signed_in"] else t("s_moodle_no"), self.button("sign-in", t("s_moodle_again") if s["signed_in"] else t("sign_in"), quiet=s["signed_in"], back="/settings")),
            self._set("Ed", ed, self.go("/ed-token", t("s_ed_change") if s["ed"] == "on" else t("ed_link"), quiet=True)),
            self._set(t("s_pages"), t("s_pages_do"), self._choose("school_window", "1" if s["school_window"] else "0", [("1", t("s_pages_ours")), ("0", t("s_pages_usual"))], t("s_pages"))),
            self._set(t("s_units"), "\n".join(map(self.full, s["units"])) or t("s_units_none"), self.go("/units", t("change"), quiet=True)),
        ) + more + group(
            t("s_sync"),
            self._set(t("sync"), t("sync_last", t=self.moment(s["last"])) if s["last"] else t("sync_never"), self.go("/sync", t("syncing"), quiet=True) if s["run"] else self.button("sync", t("sync_now"), quiet=True, back="/sync")),
            self._set(t("s_auto"), t("s_auto_do"), self._switch("auto_sync", s["auto_sync"], t("s_auto"))),
            self._set(t("s_size"), t("s_size_do"), self._choose("max_file_mb", s["max_file_mb"], sizes, t("s_size"))),
            self._set(t("s_video"), t("s_video_do"), self._switch("download_videos", s["download_videos"], t("s_video"))),
        ) + group(
            t("s_pet"),
            self._set(t("s_name"), t("s_name_do"), self.name_form("/settings")),
            self._set(t("s_looks"), t("s_looks_do"), self.go("/pet", t("s_looks_go"), quiet=True)),
            self._set(t("s_start"), t("s_start_do"), self._switch("autostart", s["start"], t("s_start"))),
            self._set(t("s_lang"), "", self._choose("lang", s["lang"], [("", t("s_lang_auto")), ("zh", "中文"), ("en", "English")], t("s_lang"))),
            self._set(t("s_zone"), t("s_zone_do"), self._choose("timezone", s["timezone"], zones, t("s_zone"))),
        ) + group(t("s_ai"), *(apps or [f'<p class="set soft">{t("s_ai_none")}</p>']), under=t("s_ai_do"))
          + group(
            t("s_data"),
            self._set(t("s_folder"), s["folder"], self.button("folder", t("s_open"), quiet=True)),
            self._set(t("s_help"), t("s_help_do"), self.go("/help", t("s_check"), quiet=True)),
            self._version(s)), "settings")

    # ---- 形象和动作

    def _film(self, look: str, move: str, on: bool = False) -> str:
        """一个动作的画面。平时停在一格，鼠标指着它才动；on：刚点过，动一遍。"""
        m = MOVES[move]
        return (f'<i class="film{" on" if on else ""}" aria-hidden="true" style="--n:{m.length};--k:{m.still};--ms:{m.length * m.ms}ms;'
                f'background-image:url({link("/pet.png", look=look, move=move, v=__version__)})"></i>')

    def looks(self, still: list[str], did: str = "") -> str:
        """still：关掉的几组动作。did：刚点的那个动作。"""
        t = self.t
        faces = "".join(f'<button class="tile" name="value" value="{key}" aria-pressed="{"true" if key == self.look else "false"}">{self._film(key, "wave")}{t(f"look_{key}")}</button>' for key in LOOKS)
        packs = []
        for pack in PACKS:
            title, moves = t(f"pack_{pack}"), of(pack)
            tiles = "".join(f'<button class="tile" name="move" value="{key}">{self._film(self.look, key, key == did)}{t(f"move_{key}")}</button>' for key in moves)
            packs.append(f'<section class="pack{" off" if pack in still else ""}" style="--c:{max(2, len(moves))}"><div><h3>{title}</h3>{self._switch(f"pack-{pack}", pack not in still, title, "/pet")}</div>'
                         f'{self.form("act", tiles)}</section>')
        return self.shell(t("looks"), self.head(t("looks"), self.go("/setup", t("looks_back")) if self.bare else "", t("looks_do"))
                          + self.form("set", f'<div class="tiles">{faces}</div>', key="look", back="/pet")
                          + f'<section class="gap sets"><h2>{t("moves")}</h2><p class="soft">{t("moves_do")}</p><div class="packs">{"".join(packs)}</div></section>', "settings")

    def _version(self, s: dict) -> str:
        """版本那一行：没有新的可以自己查，有就点一下更新。"""
        t, new = self.t, s["update"]
        title = f'{t("s_version")} {s["version"]}'
        if s["updating"]:
            return self._set(title, t("s_updating"), "")
        if not new:
            return self._set(title, "", self.button("look", t("s_look"), quiet=True, back="/settings") if s["look"] else "")
        words = [t("s_update", v=new["version"]), new["notes"].get(self.lang) or next(iter(new["notes"].values()), "")]
        if new["one_click"]:
            words.append(t("s_update_failed") if s["update_failed"] else "")
            return self._set(title, "\n".join(filter(None, words)), self.button("update", t("s_update_now"), back="/settings"))
        return self._set(title, "\n".join(filter(None, [*words, t("s_update_do")])), f'<a class="do quiet" {self.out(LATEST_PAGE)}>{t("s_get")}</a>')

    # ---- 检查

    def help(self, rows: list[dict]) -> str:
        """rows：name、ok、text、fix（按钮，可以没有）"""
        t = self.t
        bad = sum(not r["ok"] for r in rows)
        body = "".join(f'<section class="step {"ok" if r["ok"] else "now"}"><i aria-hidden="true">{"✓" if r["ok"] else "!"}</i><div><h2>{esc(r["name"])}</h2>'
                       f'<p class="soft">{esc(r["text"])}</p></div><div class="acts">{r.get("fix") or ""}</div></section>' for r in rows)
        more = f'<div class="gap">{self._set(t("h_report"), t("h_report_do"), self.go("/report", t("h_report_open"), quiet=True))}</div>'
        return self.shell(t("help"), self.head(t("help"), self.go("/help", t("again"), quiet=True), t("h_bad", n=bad) if bad else t("h_fine")) + body + more, "settings")

    def report(self, text: str) -> str:
        """整段复制，去 GitHub 上说。复制在 SCRIPT 里。"""
        t = self.t
        copy = f'<button type="button" class="do" data-copy="report" data-done="{esc(t("copied"))}">{esc(t("copy"))}</button>'
        body = f'<pre id="report">{esc(text)}</pre><p class="gap"><a {self.out(ISSUES)}>{t("h_report_go")} ↗</a></p>'
        return self.shell(t("report"), self.head(t("report"), copy, t("h_report_do")) + body, "settings")

    def problem(self, title: str, text: str, current: str = "") -> str:
        return self.shell(self.t(title), self.head(self.t(title), "", self.t(text)), current)
