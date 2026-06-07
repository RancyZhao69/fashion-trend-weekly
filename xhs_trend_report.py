"""
XHS Trend Report Pipeline — One-click scraper + report generator.
Usage: python xhs_trend_report.py [keyword] [--no-scrape]
  keyword      Search keyword (default: 韩式穿搭)
  --no-scrape  Skip scraping, use existing data
"""
import json, os, sys, time, argparse
from datetime import datetime
from playwright.sync_api import sync_playwright

# ── Config ──
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, "xhs_data.json")
OUTPUT_HTML = os.path.join(BASE_DIR, "{keyword}_趋势报告_{date}.html")
TARGET_POSTS = 30

# ═══════════════════════════════════════════════════════════
# PHASE 1: SCRAPE
# ═══════════════════════════════════════════════════════════

def scrape(keyword):
    print(f"\n{'='*60}\n [Phase 1] Scraping XHS for: {keyword}\n{'='*60}\n")
    all_notes = {}

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=False,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox", "--window-size=1400,900"]
        )
        ctx = browser.new_context(
            viewport={"width": 1400, "height": 900},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
            locale="zh-CN",
        )
        page = ctx.new_page()

        # Login
        page.goto("https://www.xiaohongshu.com/explore", timeout=30000)
        print(">>> Please scan QR code to login (120s timeout)\n")
        try:
            page.wait_for_selector('[class*="avatar"], [class*="user"], [class*="side"]', timeout=120000)
            print("[OK] Logged in\n")
        except:
            input("Press Enter after login...")

        time.sleep(2)

        # Search
        encoded_kw = keyword.replace(" ", "%20")
        page.goto(f"https://www.xiaohongshu.com/search_result?keyword={encoded_kw}&sort=general&type=general", timeout=30000)
        page.wait_for_load_state("networkidle", timeout=15000)
        time.sleep(3)

        # Click "最热"
        try:
            page.locator('text="最热"').first.click(timeout=3000)
            page.wait_for_load_state("networkidle", timeout=10000)
            time.sleep(2)
        except:
            pass

        # Scroll & extract
        print(f"Scrolling to collect {TARGET_POSTS} posts...")
        scroll_n = 0
        while len(all_notes) < TARGET_POSTS and scroll_n < 40:
            try:
                extracted = page.evaluate("""
                    () => {
                        const notes = [], seen = new Set();
                        document.querySelectorAll('a[href*="/explore/"]').forEach(link => {
                            const href = link.getAttribute('href');
                            const m = href.match(/\\/explore\\/([a-f0-9]{24})/);
                            if (!m || seen.has(m[1])) return;
                            seen.add(m[1]);
                            let card = link.closest('section') || link.closest('[class*="note"]') || link.closest('div[class*="card"]');
                            if (!card) {
                                let el = link;
                                for (let i = 0; i < 6; i++) {
                                    el = el.parentElement;
                                    if (!el) break;
                                    let cls = el.className || '';
                                    if (typeof cls === 'string' && (cls.includes('note') || cls.includes('card') || cls.includes('item') || cls.includes('feed') || el.tagName === 'SECTION' || el.tagName === 'LI')) { card = el; break; }
                                }
                            }
                            if (!card) card = link.parentElement.parentElement;
                            let imgSrc = '';
                            card.querySelectorAll('img').forEach(img => {
                                const src = img.getAttribute('src') || img.getAttribute('data-src') || '';
                                if (src && src.length > 50 && !src.includes('avatar') && !src.includes('icon')) imgSrc = src;
                            });
                            let title = '', bestLen = 0;
                            card.querySelectorAll('span, p, h3').forEach(t => {
                                const txt = (t.textContent || '').trim();
                                if (txt.length > bestLen && txt.length < 200 && txt.length > 3 && !txt.startsWith('http')) { bestLen = txt.length; title = txt; }
                            });
                            let likes = '';
                            card.querySelectorAll('[class*="count"], [class*="like"], [class*="engage"]').forEach(el => {
                                const t = el.textContent.trim();
                                if (/[0-9]/.test(t) && !likes) likes = t;
                            });
                            notes.push({note_id: m[1], url: 'https://www.xiaohongshu.com/explore/' + m[1], title, img: imgSrc, likes});
                        });
                        return notes;
                    }
                """)
                for n in extracted:
                    nid = n["note_id"]
                    if nid not in all_notes and (n.get("img") or n.get("title")):
                        img = n.get("img", "")
                        if img.startswith("//"): n["img"] = "https:" + img
                        all_notes[nid] = n
            except Exception as e:
                print(f"  Extract error: {e}")

            page.evaluate("window.scrollBy(0, 800)")
            time.sleep(1.2)
            scroll_n += 1
            if scroll_n % 5 == 0:
                print(f"  Scrolled {scroll_n}x, got {len(all_notes)} posts")

        browser.close()

    notes_list = list(all_notes.values())[:TARGET_POSTS]
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(notes_list, f, ensure_ascii=False, indent=2)
    print(f"\n[Phase 1 Done] {len(notes_list)} posts saved.\n")
    return notes_list


# ═══════════════════════════════════════════════════════════
# PHASE 2: ANALYZE & GENERATE HTML
# ═══════════════════════════════════════════════════════════

def parse_likes(s):
    s = s.replace("+", "").strip()
    if not s: return 0
    if "万" in s: return int(float(s.replace("万", "")) * 10000)
    try: return int(float(s))
    except: return 0

def analyze(title, likes_str):
    t = title.lower()
    ln = parse_likes(likes_str)
    h, a = [], ""

    rules = [
        (["全黑造型", "高级感配色", "极简廓形"], "全黑穿搭在韩系中极具辨识度，通过材质叠搭制造层次感，视觉上显瘦且高级。",
            ["all black", "黑色"]),
        (["粉色系", "少女感", "柔和色调"], "低饱和度粉色在韩式穿搭中持续走热，搭配中性色单品平衡甜腻感。",
            ["pink", "粉"]),
        (["奶系配色", "温柔氛围", "治愈感"], "奶系配色（燕麦、奶油、浅米色）是韩式穿搭核心配色逻辑，低饱和+同色系递进带来舒适治愈感。",
            ["奶", "温柔", "治愈", "软"]),
        (["清冷纯欲风", "氧气感", "透明感"], "清冷+纯欲是2026韩系主流——简约中性单品打底，通过妆容和配饰注入柔和。",
            ["清冷", "纯欲", "氧气感"]),
        (["夏日松弛感", "自然随性", "日常实用"], "松弛感是韩系核心关键词——宽松廓形+柔软面料营造'毫不费力的时髦'。",
            ["松弛", "夏日", "随性", "自然"]),
        (["极简高级", "质感面料", "精简衣橱"], "韩式高级感的秘诀：基础款+优质面料组合替代复杂设计，用自然光突出质感。",
            ["高级", "简约", "质感"]),
        (["INS博主搬运", "韩国博主", "穿搭参考"], "韩国INS博主穿搭在小红书持续高热度，用户偏好通过搬运号快速获取一手韩国潮流资讯。",
            ["ins博主", "ins", "博主"]),
        (["拍照技巧", "场景化穿搭", "pose参考"], "穿搭+拍照教程组合内容非常受欢迎，教用户在日常场景中拍出韩系氛围感。",
            ["拍照", "摄影", "技巧"]),
        (["通勤实用", "日常百搭", "职场韩风"], "韩式通勤穿搭平衡职业感和时髦感，柔和配色+适度宽松廓形让通勤装充满活力。",
            ["通勤", "早八", "日常"]),
        (["审美积累", "韩女养成", "系统化穿搭"], "'韩女养成'系列持续输出同一主题穿搭图鉴建立粉丝粘性，视觉统一、信息密度高。",
            ["韩女", "养成", "审美积累"]),
    ]

    for tags, desc, triggers in rules:
        if any(tr in t for tr in triggers):
            h = tags[:]
            a = desc
            break

    if not a:
        if ln > 1000:
            h, a = ["高互动爆款", "视觉吸引力强", "情绪价值"], "高赞笔记传递理想生活方式，主图在色调和构图上精心设计，形成'一眼种草'效果。"
        else:
            h, a = ["韩系风格", "穿搭灵感", "日常参考"], "简洁主图展示韩系穿搭核心单品和搭配逻辑，画面清爽不杂乱，符合韩系审美的克制感。"

    # Add context-specific tags
    extras = []
    if "🇰🇷" in title: extras.append("韩国博主")
    if "sodaaam" in t: extras.append("人气博主sodaaam")
    if any(w in title for w in ["夏季", "夏日", "夏天"]): extras.append("夏季穿搭")
    if "氛围" in title: extras.append("氛围感")
    for e in extras:
        if e not in h: h.insert(0, e)

    return h[:5], a


def generate_html(posts, keyword):
    print(f"{'='*60}\n [Phase 2] Generating HTML report\n{'='*60}\n")

    analyses = [{"highlights": h, "attractiveness": a} for h, a in (analyze(p["title"], p.get("likes","0")) for p in posts)]

    # Build cards
    cards = ""
    for i, (post, ana) in enumerate(zip(posts, analyses)):
        img = post.get("img", "")
        img_tag = f'<img src="{img}" loading="lazy" referrerpolicy="no-referrer" onerror="this.parentElement.innerHTML=\'<div class=no-img>Image unavailable</div>\'">' if img else '<div class=no-img>No Image</div>'
        tags_html = "".join(f'<span class="tag">{t}</span>' for t in ana["highlights"])
        ln = parse_likes(post.get("likes","0"))
        badge = '<span class="hot-badge">HOT</span>' if ln >= 3000 else ('<span class="hot-badge warm">TRENDING</span>' if ln >= 1000 else '')

        cards += f'''
        <div class="card">
            <div class="card-header">
                <span class="card-num">#{i+1}</span>
                <div class="card-meta">{badge}<span class="card-likes">{"❤ "+post.get("likes","") if post.get("likes") else ""}</span></div>
            </div>
            <div class="card-image">{img_tag}</div>
            <div class="card-body">
                <h3 class="card-title">{post.get("title","Untitled")}</h3>
                <div class="card-highlights">{tags_html}</div>
                <p class="card-analysis">{ana["attractiveness"]}</p>
                <a href="{post.get('url','#')}" target="_blank" class="card-link" rel="noopener">Open Original Post &rarr;</a>
            </div>
        </div>'''

    # Tag cloud
    freq = {}
    for a in analyses:
        for h in a["highlights"]: freq[h] = freq.get(h, 0) + 1
    top = sorted(freq.items(), key=lambda x: x[1], reverse=True)[:15]
    mc = max(cnt for _, cnt in top) if top else 1
    cloud = "".join(f'<span class="cloud-tag" style="font-size:{0.75+cnt/mc*1.3}rem">{t} <em>({cnt})</em></span>' for t, cnt in top)

    # Leaderboard
    ranked = sorted(zip(posts, analyses), key=lambda x: parse_likes(x[0].get("likes","0")), reverse=True)[:10]
    lb = ""
    for i, (p, a) in enumerate(ranked):
        lb += f'<tr><td class="lb-rank">{i+1}</td><td class="lb-title"><a href="{p["url"]}" target="_blank">{p["title"][:60]}</a></td><td class="lb-likes">{p.get("likes","")}</td><td style="color:#8b7a5e;font-size:0.82rem;">{", ".join(a["highlights"][:3])}</td></tr>'

    total_likes = sum(parse_likes(p.get("likes","0")) for p in posts)
    today = datetime.now().strftime("%Y-%m-%d")

    html = f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{keyword}趋势报告 | ECOM 7001</title>
<style>
*,*::before,*::after{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;background:#faf9f7;color:#2d2d2d;line-height:1.7}}
.hero{{background:linear-gradient(160deg,#f7f3ed 0%,#fdfbf8 40%,#faf7f2 100%);padding:72px 40px 52px;text-align:center;border-bottom:1px solid #e8e0d5}}
.hero h1{{font-size:2.6rem;font-weight:300;color:#3a3a3a;letter-spacing:.04em;margin-bottom:8px}}
.hero h1 span{{font-weight:700;color:#b8860b}}
.hero .subtitle{{font-size:.95rem;color:#9a9a9a;margin-bottom:32px}}
.hero .stats{{display:flex;justify-content:center;gap:56px}}
.hero .stat-item{{text-align:center}}
.hero .stat-num{{font-size:2.2rem;font-weight:600;color:#b8860b}}
.hero .stat-label{{font-size:.78rem;color:#aaa;text-transform:uppercase;letter-spacing:.1em}}
.container{{max-width:1280px;margin:0 auto;padding:40px 24px}}
.insight-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:20px;margin-bottom:40px}}
.insight-card{{background:#fff;border-radius:10px;padding:24px;box-shadow:0 1px 3px rgba(0,0,0,.03);border-left:3px solid #c9a96e}}
.insight-card h3{{font-size:.95rem;font-weight:600;color:#3a3a3a;margin-bottom:8px}}
.insight-card p{{font-size:.85rem;color:#6b6b6b;line-height:1.7}}
.tag-cloud{{display:flex;flex-wrap:wrap;gap:10px;margin-bottom:40px}}
.cloud-tag{{display:inline-block;padding:7px 18px;background:#fff;border:1px solid #e6ddd0;border-radius:20px;color:#8b7a5e;transition:all .2s}}
.cloud-tag:hover{{background:#f7f0e6;border-color:#c9a96e}}
.cloud-tag em{{font-style:normal;color:#bbb;font-size:.75rem}}
.section-title{{font-size:1.3rem;font-weight:500;color:#3a3a3a;margin:40px 0 24px;padding-bottom:12px;border-bottom:2px solid #e8e0d5}}
.card-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(370px,1fr));gap:24px}}
.card{{background:#fff;border-radius:12px;overflow:hidden;box-shadow:0 1px 4px rgba(0,0,0,.03);transition:transform .2s,box-shadow .2s;display:flex;flex-direction:column}}
.card:hover{{transform:translateY(-3px);box-shadow:0 4px 12px rgba(0,0,0,.05)}}
.card-header{{display:flex;justify-content:space-between;align-items:center;padding:16px 20px 0}}
.card-num{{font-size:.72rem;font-weight:700;color:#c9a96e}}
.card-meta{{display:flex;gap:10px;align-items:center;font-size:.78rem}}
.hot-badge{{padding:2px 8px;border-radius:4px;font-size:.65rem;font-weight:700;background:#fde8e8;color:#c53030}}
.hot-badge.warm{{background:#fef3c7;color:#b45309}}
.card-likes{{color:#c9a96e;font-weight:500}}
.card-image{{width:100%;height:420px;overflow:hidden;background:#faf9f7;display:flex;align-items:center;justify-content:center}}
.card-image img{{width:100%;height:100%;object-fit:cover;transition:transform .35s}}
.card:hover .card-image img{{transform:scale(1.04)}}
.no-img{{color:#d5d5d5;font-size:.85rem;font-style:italic}}
.card-body{{padding:20px 20px 24px;flex:1;display:flex;flex-direction:column}}
.card-title{{font-size:.95rem;font-weight:500;color:#3a3a3a;margin-bottom:10px;line-height:1.5;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}}
.card-highlights{{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:12px}}
.tag{{display:inline-block;padding:4px 10px;background:#fdf3e7;color:#b8763d;border-radius:4px;font-size:.75rem}}
.card-analysis{{font-size:.84rem;color:#6b6b6b;line-height:1.7;flex:1;margin-bottom:14px}}
.card-link{{display:inline-block;color:#b8860b;text-decoration:none;font-size:.82rem;font-weight:500;border-bottom:1px solid transparent;transition:border-color .2s;align-self:flex-start}}
.card-link:hover{{border-color:#b8860b}}
.lb-table{{width:100%;border-collapse:collapse;background:#fff;border-radius:10px;overflow:hidden;box-shadow:0 1px 3px rgba(0,0,0,.03)}}
.lb-table th{{text-align:left;padding:14px 20px;font-size:.75rem;font-weight:600;color:#9a9a9a;background:#faf9f7;border-bottom:1px solid #eee}}
.lb-table td{{padding:14px 20px;font-size:.88rem;border-bottom:1px solid #f5f5f5}}
.lb-table tr:hover td{{background:#fefcf9}}
.lb-rank{{font-weight:700;color:#c9a96e;font-size:1.1rem}}
.lb-title a{{color:inherit;text-decoration:none}}
.lb-title a:hover{{color:#b8860b}}
.lb-likes{{color:#6b6b6b;font-weight:500}}
.footer{{text-align:center;padding:60px 24px;color:#ccc;font-size:.8rem;border-top:1px solid #eee;margin-top:40px}}
.footer span{{color:#c9a96e}}
@media(max-width:768px){{.hero{{padding:40px 20px 28px}}.hero h1{{font-size:1.5rem}}.hero .stats{{gap:24px}}.card-grid{{grid-template-columns:1fr}}.card-image{{height:320px}}.insight-grid{{grid-template-columns:1fr}}}}
</style>
</head>
<body>
<header class="hero">
<h1>{keyword}<span>趋势报告</span></h1>
<p class="subtitle">小红书 · 近30天热门分析 &nbsp;|&nbsp; {today} &nbsp;|&nbsp; ECOM 7001</p>
<div class="stats">
<div class="stat-item"><div class="stat-num">{len(posts)}</div><div class="stat-label">热门文章</div></div>
<div class="stat-item"><div class="stat-num">{total_likes:,}</div><div class="stat-label">总互动量</div></div>
<div class="stat-item"><div class="stat-num">{len(top)}</div><div class="stat-label">趋势标签</div></div>
</div>
</header>
<div class="container">
<h2 class="section-title">关键趋势洞察</h2>
<div class="insight-grid">
<div class="insight-card"><h3>🎨 配色趋势：低饱和为王</h3><p>燕麦色、奶油白、浅灰、牛仔蓝是基底色。粉色、baby blue作为点缀色持续热门。全黑造型以材质叠搭制造层次感。</p></div>
<div class="insight-card"><h3>👗 风格关键词：松弛感 + 清冷纯欲</h3><p>两大主流并行：慵懒松弛的日常穿搭（oversized+柔软面料）与清冷纯欲风（简约单品+适度露肤+通透妆容）。</p></div>
<div class="insight-card"><h3>📸 内容形式：INS博主搬运热度最高</h3><p>搬运韩国INS博主的穿搭内容是获取流量的有效方式。sodaaam、eun31_ch、_solvely_等博主持续被搬运。</p></div>
<div class="insight-card"><h3>🛍 核心单品</h3><p>阔腿裤、短款针织、廓形西装外套、厚底乐福鞋、薄款开衫、纯色T恤。基础款+优质面料取代繁复设计。</p></div>
</div>
<h2 class="section-title">热度排行 TOP 10</h2>
<div class="leaderboard"><table class="lb-table"><thead><tr><th>#</th><th>标题</th><th>互动</th><th>趋势标签</th></tr></thead><tbody>{lb}</tbody></table></div>
<h2 class="section-title">高频亮点标签</h2>
<div class="tag-cloud">{cloud}</div>
<h2 class="section-title">全部文章详情（共 {len(posts)} 篇）</h2>
<div class="card-grid">{cards}</div>
</div>
<footer class="footer"><p>ECOM 7001 Project &nbsp;·&nbsp; <span>{keyword}趋势研究</span> &nbsp;·&nbsp; Data from Xiaohongshu &nbsp;·&nbsp; {today}</p></footer>
</body></html>'''

    out_path = OUTPUT_HTML.format(keyword=keyword.replace(" ", ""), date=today.replace("-", ""))
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"[Phase 2 Done] Report saved to: {out_path}")
    return out_path


# ═══════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="XHS Trend Report Pipeline")
    parser.add_argument("keyword", nargs="?", default="韩式穿搭", help="Search keyword")
    parser.add_argument("--no-scrape", action="store_true", help="Skip scraping, use existing xhs_data.json")
    args = parser.parse_args()

    if args.no_scrape and os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            posts = json.load(f)
        print(f"Loaded {len(posts)} posts from existing data.")
    else:
        posts = scrape(args.keyword)

    if not posts:
        print("ERROR: No posts found. Exiting.")
        sys.exit(1)

    html_path = generate_html(posts, args.keyword)
    os.startfile(html_path)
    print(f"\n{'='*60}\n ALL DONE. Report opened in browser.\n{'='*60}")
