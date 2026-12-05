# -*- coding: utf-8 -*-
"""视觉主题：Lovable 设计系统（暖奶油底 + 炭黑文字 + 边框界定）。

设计 token（见 DESIGN-lovable.md）：
    背景 Cream      #f7f4ed
    文字 Charcoal   #1c1c1c
    次要文字 Muted  #5f5f5d
    被动边框        #eceae4
    交互边框        rgba(28,28,28,0.4)
    深底按钮文字    #fcfbf8
    圆角：按钮 6 / 卡片 12 / 容器 16 / 胶囊 9999
    字重：只用 400（正文）与 600（标题），不用 700
    卡片靠 1px 边框界定，不用投影
    深色按钮用多层内阴影（标志性细节）
"""

CREAM = '#f7f4ed'
CHARCOAL = '#1c1c1c'
MUTED = '#5f5f5d'
LINE = '#eceae4'
LINE_STRONG = 'rgba(28,28,28,0.4)'
OFFWHITE = '#fcfbf8'

# 图表配色：与暖底协调，避免高饱和冷色
CH_MAIN = '#1c1c1c'
CH_ACCENT = '#a8743f'
CH_WARN = '#b4553f'
CH_GOOD = '#5c7a52'
CH_FILL = 'rgba(28,28,28,0.07)'

# VPP 四色（图件规范要求，保留色相）
VPP_C = ['#F2B705', '#17A2A2', '#9B4F96', '#2E6DB4']

CSS = """
<style>
:root{
  --cream:#f7f4ed; --charcoal:#1c1c1c; --muted:#5f5f5d;
  --line:#eceae4; --line-strong:rgba(28,28,28,0.4); --offwhite:#fcfbf8;
  --inset: rgba(255,255,255,0.2) 0 0.5px 0 0 inset,
           rgba(0,0,0,0.2) 0 0 0 0.5px inset,
           rgba(0,0,0,0.05) 0 1px 2px 0;
  --focus: rgba(0,0,0,0.1) 0 4px 12px;
}

/* ── 页面基底 ── */
.stApp, [data-testid="stAppViewContainer"]{
  background: var(--cream) !important;
  color: var(--charcoal);
}
[data-testid="stHeader"]{ background: transparent !important; }
[data-testid="stMainBlockContainer"]{
  padding-top: 3.2rem; padding-bottom: 4rem; max-width: 1200px;
}
.block-container{ max-width: 1200px; }

/* ── 侧栏：同底色 + 右侧细边框（不用阴影） ── */
[data-testid="stSidebar"]{
  background: var(--cream) !important;
  border-right: 1px solid var(--line);
}
[data-testid="stSidebar"] *{ color: var(--charcoal); }
[data-testid="stSidebar"] hr{
  border-color: var(--line) !important; margin: 1rem 0 !important;
}

/* ── 标题：负字距，字重 600，不用 700 ── */
h1, h2, h3, h4, [data-testid="stHeadingWithActionElements"]{
  color: var(--charcoal) !important;
  font-weight: 600 !important;
  letter-spacing: -0.03em;
}
h1{ font-size: 2.6rem !important; line-height: 1.05 !important; letter-spacing: -0.045em; }
h2{ font-size: 1.6rem !important; line-height: 1.15 !important; letter-spacing: -0.025em; }
h3{ font-size: 1.15rem !important; line-height: 1.3 !important; letter-spacing: -0.015em; }

/* ── 正文与说明文字 ── */
p, li, label, .stMarkdown{ color: var(--charcoal); }
[data-testid="stCaptionContainer"], .stCaption, small{
  color: var(--muted) !important;
}

/* ── 按钮：6px 圆角 + 内阴影 ── */
.stButton > button, .stDownloadButton > button{
  border-radius: 6px !important;
  border: 1px solid var(--line-strong) !important;
  background: transparent !important;
  color: var(--charcoal) !important;
  font-weight: 400 !important;
  font-size: 0.9rem !important;
  padding: 0.45rem 1rem !important;
  transition: all .15s ease;
}
.stButton > button:hover, .stDownloadButton > button:hover{
  background: rgba(28,28,28,0.04) !important;
  border-color: var(--charcoal) !important;
}
.stButton > button:focus-visible{
  box-shadow: var(--focus) !important; outline: none !important;
}
/* primary 按钮：采用 Lovable 的 Ghost/Outline 规范（透明底 + 炭黑字 + 细边框）。
   不用深色底，是因为 Streamlit 会用自己的 --text-color 覆盖按钮文字颜色，
   深底容易变成黑底黑字；描边方案在任何主题下都稳定可读。 */
.stButton > button[kind="primary"],
.stButton > button[data-testid="stBaseButton-primary"],
button[data-testid="stBaseButton-primary"],
button[kind="primary"]{
  background: transparent !important;
  border: 1.5px solid var(--charcoal) !important;
  color: var(--charcoal) !important;
  font-weight: 600 !important;
  border-radius: 6px !important;
  box-shadow: none !important;
}
.stButton > button[kind="primary"] *,
button[data-testid="stBaseButton-primary"] *,
button[kind="primary"] *{
  color: var(--charcoal) !important;
  -webkit-text-fill-color: var(--charcoal) !important;
  opacity: 1 !important;
}
.stButton > button[kind="primary"]:hover,
button[data-testid="stBaseButton-primary"]:hover{
  background: var(--charcoal) !important;
  color: var(--offwhite) !important;
}
.stButton > button[kind="primary"]:hover *,
button[data-testid="stBaseButton-primary"]:hover *{
  color: var(--offwhite) !important;
  -webkit-text-fill-color: var(--offwhite) !important;
}

/* 只隐藏部署按钮；侧边栏的收起/展开控件必须保留，
   否则侧栏收起后没有入口再打开 */
[data-testid="stAppDeployButton"]{ display: none !important; }
[data-testid="stSidebarCollapsedControl"],
[data-testid="stSidebarCollapseButton"],
[data-testid="stExpandSidebarButton"],
section[data-testid="stSidebar"] button[kind="header"],
button[data-testid="stBaseButton-headerNoPadding"]{
  display: flex !important;
  visibility: visible !important;
  opacity: 1 !important;
  color: var(--charcoal) !important;
  background: transparent !important;
}
[data-testid="stSidebarCollapsedControl"] svg,
[data-testid="stSidebarCollapseButton"] svg,
[data-testid="stExpandSidebarButton"] svg,
button[data-testid="stBaseButton-headerNoPadding"] svg{
  fill: var(--charcoal) !important;
  color: var(--charcoal) !important;
}

/* ── 指标卡：边框界定，暖象牙轻底，等宽数字，无投影，12px 圆角 ── */
[data-testid="stMetric"]{
  background: rgba(252,251,248,0.72);
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 1rem 1.15rem;
  transition: border-color .15s ease, background .15s ease;
}
[data-testid="stMetric"]:hover{
  border-color: var(--line-strong);
  background: var(--offwhite);
}
[data-testid="stMetricLabel"] p{
  color: var(--muted) !important; font-size: 0.78rem !important;
  letter-spacing: 0.01em; font-weight: 400 !important;
}
[data-testid="stMetricValue"]{
  color: var(--charcoal) !important;
  font-weight: 600 !important;
  letter-spacing: -0.025em;
  font-variant-numeric: tabular-nums;
}
[data-testid="stMetricDelta"]{
  font-size: 0.76rem !important;
  font-variant-numeric: tabular-nums;
}

/* ── 表格 ── */
[data-testid="stDataFrame"], [data-testid="stTable"]{
  border: 1px solid var(--line) !important;
  border-radius: 12px !important;
  overflow: hidden;
}
/* 表头：原来用 muted 灰在奶油底上偏淡，提到 charcoal 并加字重 */
[data-testid="stDataFrame"] [role="columnheader"],
[data-testid="stDataFrame"] [role="columnheader"] *,
[data-testid="stTable"] th{
  color: var(--charcoal) !important;
  font-weight: 600 !important;
  background: rgba(28,28,28,0.035) !important;
}
/* 表格内正文统一 0.86rem + 等宽数字，便于列对齐 */
[data-testid="stDataFrame"] [role="gridcell"]{
  font-size: 0.86rem;
  font-variant-numeric: tabular-nums;
}

/* ── 输入控件：6px 圆角，暖边框 ── */
[data-baseweb="select"] > div, [data-baseweb="input"], .stNumberInput input,
.stTextInput input, .stTextArea textarea{
  background: var(--cream) !important;
  border: 1px solid var(--line) !important;
  border-radius: 6px !important;
  color: var(--charcoal) !important;
}
[data-baseweb="select"] > div:hover{ border-color: var(--line-strong) !important; }

/* ── 滑块：炭黑轨道 ── */
[data-testid="stSlider"] [role="slider"]{
  background: var(--charcoal) !important;
  border: 2px solid var(--cream) !important;
  box-shadow: 0 0 0 1px var(--line-strong);
}

/* ── 单选（导航）：去掉原生圆点，做成真正的导航项 ──
   选中态用 Streamlit 自己打的 data-selected 属性，不依赖 :has()，
   避免不同 Chromium 版本下选中态失效。

   两个实测踩过的坑：
   1) 指示条不能用 border-left：配合 border-radius 时浏览器会沿圆角画出
      一段弧形黑线，看起来像整个选项被描了边。改用 ::before 画竖条。
   2) 选中态加粗不能作用到圈码序号：Noto Sans SC 的 Bold 没有 ①②…⑤
      这类带圈数字的字形，加粗后会回退到别的字体，把「⑤」画成「(5)」。
      所以用 ::first-letter 把首字符（正好是序号）钉回 400。 */
[data-testid="stSidebar"] [data-testid="stRadioOption"]{
  position: relative;
  display: flex; align-items: center;
  padding: 0.46rem 0.6rem 0.46rem calc(0.6rem + 2px); margin: 1px 0;
  border-radius: 8px;
  cursor: pointer;
  transition: background .12s ease;
}
/* 隐藏原生圆点：内容区第一个子 div 就是圆点容器 */
[data-testid="stSidebar"] [data-testid="stRadioOption"] > div > div:first-child{
  display: none !important;
}
[data-testid="stSidebar"] [data-testid="stRadioOption"] p{
  font-size: 0.92rem; line-height: 1.35; margin: 0;
}
/* 左侧指示条：默认高度 0，选中时展开 */
[data-testid="stSidebar"] [data-testid="stRadioOption"]::before{
  content: ""; position: absolute; left: 0.3rem; top: 50%;
  width: 2px; height: 0; border-radius: 2px;
  background: var(--charcoal);
  transform: translateY(-50%);
  opacity: 0; transition: height .14s ease, opacity .14s ease;
}
[data-testid="stSidebar"] [data-testid="stRadioOption"]:hover{
  background: rgba(28,28,28,0.045);
}
[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"]{
  background: rgba(28,28,28,0.075);
}
[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"]::before{
  height: 54%; opacity: 1;
}
[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] p{
  font-weight: 600 !important; letter-spacing: -0.01em;
}
/* 序号（首字符）不跟随加粗，避免带圈数字字形回退 */
[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] p::first-letter{
  font-weight: 400 !important;
}
/* 焦点指示：单选组里方向键是「移动焦点 + 同时改选中」，焦点项恒等于选中项，
   所以选中态（背景 + 指示条 + 加粗）本身就是焦点指示，不再另画焦点环。

   实测踩过的坑：这个 radio 的 input 在鼠标点击后 :focus-visible 也为 true，
   CSS 层面区分不了鼠标与键盘，所以 :focus-within / :has(input:focus-visible)
   都会让选中项常驻一圈描边或阴影（已验证）。而 Streamlit 注入的 <script>
   不会执行，也就没法用 JS 记录输入模态。 */
[data-testid="stSidebar"] [data-testid="stRadioOption"]:focus-within{
  box-shadow: none; outline: none;
}

/* ── 提示框：低饱和，靠边框 ──
   Streamlit 的蓝色底挂在内层 stAlertContainer 上，只改外层盖不住。 */
[data-testid="stAlert"]{
  border-radius: 12px !important;
  border: 1px solid var(--line) !important;
  background: rgba(28,28,28,0.03) !important;
  color: var(--charcoal) !important;
}
[data-testid="stAlertContainer"]{
  background: rgba(28,28,28,0.03) !important;
  border-radius: 11px !important;
}
[data-testid="stAlert"] *{ color: var(--charcoal) !important; }
[data-testid="stAlert"] svg{ fill: var(--muted) !important; }

/* ── 展开器 ── */
[data-testid="stExpander"]{
  border: 1px solid var(--line) !important;
  border-radius: 12px !important;
  background: var(--cream) !important;
}
[data-testid="stExpander"] summary{ color: var(--charcoal) !important; }

/* ── 分割线 ── */
hr{ border-color: var(--line) !important; }

/* ── 进度条 ── */
[data-testid="stProgress"] > div > div{ background: var(--charcoal) !important; }

/* ── 图表容器：去投影 ── */
[data-testid="stVegaLiteChart"],
.stLineChart, .stBarChart, .stPyplotChart{
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 0.5rem;
  background: var(--cream);
}
[data-testid="stPlotlyChart"]{
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 0 !important;
  background: var(--cream);
  overflow: hidden !important;
  height: auto !important;
}
[data-testid="stPlotlyChart"] > div{
  overflow: hidden !important;
}
.js-plotly-plot .plotly .modebar{
  background: transparent !important;
  top: 4px !important;
  right: 6px !important;
}
[data-testid="stElementContainer"]:has(iframe[height="0"]){
  display: none !important;
}

/* ── 内页页头：与首页 hero 同构，只是尺度小一号，保证六页层级一致 ── */
.lv-pagehead{
  padding: 0.4rem 0 1.1rem 0;
  border-bottom: 1px solid var(--line);
  margin-bottom: 1.5rem;
}
.lv-pagehead .lv-eyebrow{ margin-bottom: 0.55rem; }
.lv-pagehead h2{
  font-size: 1.85rem !important; line-height: 1.12 !important;
  letter-spacing: -0.035em !important; margin: 0 0 0.5rem 0 !important;
  font-weight: 600 !important;
}
/* 防止手机/Linux 字体对 ①–⑤ 带圈数字加粗时回退成 (5) */
.lv-pagehead h2::first-letter{
  font-weight: 400 !important;
}
.lv-pagehead p{
  font-size: 0.94rem; line-height: 1.5; color: var(--muted);
  max-width: 68ch; margin: 0;
}

/* ── 空状态：未运行时给出下一步，而不是留一片空白 ── */
.lv-empty{
  border: 1px dashed var(--line-strong);
  border-radius: 16px;
  padding: 2.6rem 2rem;
  text-align: center;
  background: rgba(28,28,28,0.018);
  margin: 1.2rem 0 2rem 0;
}
.lv-empty .ic{
  font-size: 1.5rem; line-height: 1; color: var(--muted);
  margin-bottom: 0.8rem; letter-spacing: 0.1em;
}
.lv-empty .t{
  font-size: 1.02rem; font-weight: 600; letter-spacing: -0.015em;
  margin-bottom: 0.45rem;
}
.lv-empty .d{
  font-size: 0.88rem; color: var(--muted); line-height: 1.6;
  max-width: 46ch; margin: 0 auto 1.1rem auto;
}
.lv-empty .steps{
  display: inline-flex; gap: 0.5rem; flex-wrap: wrap; justify-content: center;
}
.lv-empty .steps span{
  font-size: 0.8rem; color: var(--charcoal);
  border: 1px solid var(--line); border-radius: 9999px;
  padding: 0.25rem 0.75rem; background: var(--cream);
}
.lv-empty .steps b{ font-weight: 600; margin-right: 0.3rem; color: var(--muted); }

/* ── 页脚：吸底，避免内容少时飘在页面中间像布局坏了 ── */
.lv-foot{
  margin-top: 3rem; padding-top: 1.1rem;
  border-top: 1px solid var(--line);
  font-size: 0.78rem; color: var(--muted); line-height: 1.6;
}

/* ── ⑤ 3D 沙盘页：让沙盘占满视口 ──
   实测（1440×900）：iframe 固定 860px 且从 y=340 开始，底部 300px 掉在折线以下，
   底部时间轴（播放按钮）根本看不到，必须滚外层页面才能操作；一滚顶栏又出去了。
   页头 alone 就占 193px。这里把该页 chrome 压到一行，并让 iframe 高度跟随视口。
   用 :has() 限定作用域，只有含沙盘 iframe 的页面生效，不影响其余五页。 */
[data-testid="stMain"]:has(iframe[src*="sandbox"]) [data-testid="stMainBlockContainer"],
[data-testid="stMain"]:has(iframe[src*="sandbox"]) .block-container{
  /* Streamlit 默认 .block-container 左右各 5rem(80px)，实测白吃掉 160px 宽度：
     1440 视口下主区 1140px，沙盘只拿到 980px；1280 下只拿到 820px（两侧面板一占，
     3D 场景只剩中间一小条，左面板还因 <900px 被隐藏）。这里收到 1.1rem。 */
  padding: 1.4rem 1.1rem 0.5rem 1.1rem !important;
  max-width: none !important; width: 100% !important;
}
[data-testid="stMain"]:has(iframe[src*="sandbox"]) .lv-pagehead{
  padding: 0 0 0.45rem 0; margin-bottom: 0.55rem;
  display: flex; align-items: baseline; gap: 0.7rem; flex-wrap: wrap;
}
[data-testid="stMain"]:has(iframe[src*="sandbox"]) .lv-pagehead .lv-eyebrow{
  margin: 0; order: 2;
}
[data-testid="stMain"]:has(iframe[src*="sandbox"]) .lv-pagehead h2{
  font-size: 1.2rem !important; margin: 0 !important; order: 1;
}
[data-testid="stMain"]:has(iframe[src*="sandbox"]) .lv-pagehead p{ display: none; }
/* 同步按钮那一行：按钮与说明同排，别占两行 */
[data-testid="stMain"]:has(iframe[src*="sandbox"]) [data-testid="stHorizontalBlock"]{
  align-items: center; gap: 0.8rem;
}
[data-testid="stMain"]:has(iframe[src*="sandbox"]) [data-testid="stCaptionContainer"]{
  margin: 0; padding-top: 0.2rem;
}
iframe[src*="sandbox"]{
  /* 顶部 chrome 实测约 166px（容器上边距 + 紧凑页头 + 按钮行），留 14px 呼吸。
     这只是 JS 不可用时的兜底；沙盘内 main.ts 会量真实间隙并用内联 !important 覆盖。 */
  height: calc(100vh - 180px) !important;
  min-height: 520px;
  width: 100% !important;
  display: block;
  border: 1px solid var(--line) !important;
  border-radius: 12px;
  background: var(--cream);
}

/* ── 首页 hero 区 ── */
.lv-hero{
  padding: 2.4rem 0 1.6rem 0;
  border-bottom: 1px solid var(--line);
  margin-bottom: 2rem;
}
.lv-eyebrow{
  font-size: 0.72rem; letter-spacing: 0.14em; text-transform: uppercase;
  color: var(--muted); margin-bottom: 0.9rem; font-weight: 400;
}
.lv-hero h1{
  font-size: 3.1rem !important; line-height: 1.02 !important;
  letter-spacing: -0.045em !important; margin: 0 0 0.9rem 0 !important;
  font-weight: 600 !important;
}
.lv-hero p{
  font-size: 1.02rem; line-height: 1.45; color: var(--muted);
  max-width: 62ch; margin: 0;
}
.lv-rule{ height:1px; background:var(--line); border:none; margin:2rem 0; }

/* 统计条 */
.lv-stats{ display:flex; gap:2.2rem; flex-wrap:wrap; margin:1.6rem 0 0 0; }
.lv-stat .v{
  font-size: 2rem; font-weight: 600; letter-spacing: -0.03em;
  color: var(--charcoal); line-height: 1.1;
  font-variant-numeric: tabular-nums;
}
.lv-stat .k{ font-size: 0.8rem; color: var(--muted); margin-top: 0.2rem; }

/* 状态胶囊条（编辑式小徽标，不抢主体层级） */
.lv-pills{ display:flex; gap:0.45rem; flex-wrap:wrap; margin:0.35rem 0 0.9rem 0; }
.lv-pill{
  display:inline-flex; align-items:center; gap:0.35rem;
  font-size:0.74rem; line-height:1.2; color:var(--charcoal);
  background:rgba(252,251,248,0.8); border:1px solid var(--line);
  border-radius:9999px; padding:0.24rem 0.7rem;
  font-variant-numeric: tabular-nums;
}
.lv-pill .dot{
  width:6px; height:6px; border-radius:9999px; display:inline-block;
  background:var(--charcoal);
}
.lv-pill.ok .dot{ background:#5c7a52; }
.lv-pill.warn .dot{ background:#b4553f; }
.lv-pill.accent .dot{ background:#a8743f; }

/* 模块卡：等高 + 轻量暖象牙悬停反馈 */
.lv-card{
  border: 1px solid var(--line); border-radius: 12px;
  padding: 1.15rem 1.25rem; background: rgba(252,251,248,0.65);
  min-height: 122px; box-sizing: border-box;
  transition: border-color .16s ease, background .16s ease;
}
.lv-card:hover{
  border-color: var(--line-strong);
  background: var(--offwhite);
}
.lv-card .t{ font-size: 0.98rem; font-weight: 600; margin-bottom: .38rem; letter-spacing: -0.015em; }
.lv-card .d{ font-size: .82rem; color: var(--muted); line-height: 1.55; }

/* ── 移动端适配：小屏下紧凑留白、字号与沙盘高度协调 ── */
@media (max-width: 768px){
  [data-testid="stMainBlockContainer"]{
    padding-top: 2.2rem !important;
    padding-left: 1rem !important;
    padding-right: 1rem !important;
  }
  .lv-hero{ padding: 1.2rem 0 1.1rem 0; margin-bottom: 1.2rem; }
  .lv-hero h1{ font-size: 2.0rem !important; line-height: 1.12 !important; }
  .lv-stats{ gap: 1.1rem 1.6rem; }
  .lv-stat .v{ font-size: 1.5rem; }
  .lv-pagehead h2{ font-size: 1.45rem !important; }
  iframe[src*="sandbox"]{
    height: calc(100vh - 150px) !important;
    min-height: 440px !important;
  }
}

/* 隐藏 Streamlit 默认页脚菜单 */
#MainMenu, footer{ visibility: hidden; }
</style>
"""


def inject(st):
    """在页面顶部注入主题 CSS，并关闭浏览器误触发的英文整页机翻。"""
    st.markdown(CSS, unsafe_allow_html=True)
    try:
        import streamlit.components.v1 as components
        components.html(
            '<script>'
            '(function(){try{'
            'var d=window.parent.document,r=d.documentElement;'
            'r.lang="zh-CN";'
            'r.setAttribute("translate","no");'
            'r.classList.add("notranslate");'
            'if(!d.querySelector("meta[name=google]")){'
            'var m=d.createElement("meta");'
            'm.name="google";m.content="notranslate";'
            'd.head.appendChild(m);}'
            '}catch(e){}})();'
            '</script>',
            height=0,
        )
    except Exception:
        pass


def hero(st, eyebrow, title, subtitle):
    """首页 hero 区（暖奶油底 + 编辑式大字）。"""
    st.markdown(
        '<div class="lv-hero" translate="no">'
        '<div class="lv-eyebrow">%s</div>'
        '<h1>%s</h1>'
        '<p>%s</p>'
        '</div>' % (eyebrow, title, subtitle),
        unsafe_allow_html=True)


def stats(st, items):
    """统计条：[(值, 说明), ...]"""
    html = '<div class="lv-stats" translate="no">'
    for v, k in items:
        html += '<div class="lv-stat"><div class="v">%s</div><div class="k">%s</div></div>' % (v, k)
    html += '</div>'
    st.markdown(html, unsafe_allow_html=True)


def card(st, title, desc):
    """模块说明卡。"""
    st.markdown('<div class="lv-card" translate="no"><div class="t">%s</div>'
                '<div class="d">%s</div></div>' % (title, desc),
                unsafe_allow_html=True)


def rule(st):
    st.markdown('<hr class="lv-rule">', unsafe_allow_html=True)


def page_header(st, eyebrow, title, desc):
    """内页页头：与首页 hero 同构（eyebrow + 标题 + 说明），尺度小一号。"""
    st.markdown(
        '<div class="lv-pagehead" translate="no">'
        '<div class="lv-eyebrow">%s</div>'
        '<h2>%s</h2>'
        '<p>%s</p>'
        '</div>' % (eyebrow, title, desc),
        unsafe_allow_html=True)


def empty_state(st, icon, title, desc, steps=()):
    """空状态：未运行时说明「现在缺什么、下一步点哪里」，不留白板。

    steps 传 [(序号, 文案), ...]，渲染成一排胶囊。
    """
    chips = ''.join('<span><b>%s</b>%s</span>' % (n, t) for n, t in steps)
    st.markdown(
        '<div class="lv-empty">'
        '<div class="ic">%s</div>'
        '<div class="t">%s</div>'
        '<div class="d">%s</div>'
        '<div class="steps">%s</div>'
        '</div>' % (icon, title, desc, chips),
        unsafe_allow_html=True)


def pills(st, items):
    """状态胶囊条：[(文案, 样式名 ok/warn/accent/''), ...]"""
    html = '<div class="lv-pills">'
    for label, tone in items:
        cls = ('lv-pill %s' % tone).strip()
        html += '<span class="%s"><span class="dot"></span>%s</span>' % (cls, label)
    html += '</div>'
    st.markdown(html, unsafe_allow_html=True)


def footer(st, text):
    """页脚：与正文用细线隔开，吸在内容末尾。"""
    st.markdown('<div class="lv-foot">%s</div>' % text, unsafe_allow_html=True)
