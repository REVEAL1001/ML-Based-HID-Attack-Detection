"""Apply a reversible, presentation-only dark SOC theme to Phase 39 dashboard.

Makes a timestamped source backup, does not touch queries, datasets, review logic,
monitoring code or existing SQLite files. Rebuild Phase 44 after applying.
"""
from __future__ import annotations
import argparse, ast, datetime, pathlib, shutil, sys

MARKER_BEGIN='/* PHASE46 SOC THEME: START */'
MARKER_END='/* PHASE46 SOC THEME: END */'
THEME = r'''
/* PHASE46 SOC THEME: START */
:root { color-scheme: dark !important; }
html, body, [data-testid="stApp"], [data-testid="stAppViewContainer"],
[data-testid="stMain"], .stApp { background: #0B1320 !important; color: #EAF1FA !important; }
[data-testid="stHeader"] { background: rgba(11, 19, 32, .9) !important; }
[data-testid="stToolbar"] { background: transparent !important; }
.block-container { max-width: 1490px !important; padding: 2rem 2.5rem 4rem !important; }
[data-testid="stSidebar"] { background: #101F30 !important; border-right: 1px solid #25384C !important; }
[data-testid="stSidebar"] * { color: #DCEAF7 !important; }
[data-testid="stSidebar"] [data-testid="stSidebarContent"] { padding-top: 1.25rem; }
[data-testid="stMetric"] { background: #142539 !important; border: 1px solid #28425A !important; border-radius: 15px !important; padding: 19px 22px !important; box-shadow: 0 5px 22px rgba(0,0,0,.11) !important; }
[data-testid="stMetric"] [data-testid="stMetricLabel"],
[data-testid="stMetric"] [data-testid="stMetricLabel"] * { color: #AAC3D8 !important; font-size: .85rem !important; }
[data-testid="stMetric"] [data-testid="stMetricValue"],
[data-testid="stMetric"] [data-testid="stMetricValue"] * { color: #F6FAFF !important; font-weight: 750 !important; font-variant-numeric: tabular-nums; }
[data-testid="stMetric"] [data-testid="stMetricDelta"] { color: #64D5AD !important; }
.soc-head { background: linear-gradient(110deg,#112B3A,#16223A) !important; border: 1px solid #2D4F65 !important; border-radius: 18px !important; padding: 24px 30px !important; box-shadow:0 12px 30px rgba(0,0,0,.16); }
.soc-head .eyebrow { color: #71DFC0 !important; font-size: 11px !important; letter-spacing: 2px !important; }
.soc-head h2 { color: #F4F9FF !important; font-size: clamp(24px,2vw,33px) !important; line-height:1.24 !important; }
.soc-head p { color: #BDD4E4 !important; font-size: 13px !important; }
.stTabs [data-baseweb="tab-list"] { border-bottom: 1px solid #304359 !important; gap: 8px !important; }
.stTabs [data-baseweb="tab"] { color: #BBD0DE !important; border-radius: 8px 8px 0 0; padding: 12px 15px !important; }
.stTabs [aria-selected="true"] { color: #70DFC0 !important; border-bottom-color: #60D7B3 !important; background: #15283A !important; }
[data-testid="stDataFrame"], [data-testid="stTable"] { border: 1px solid #34485B !important; border-radius: 12px !important; overflow: hidden; }
[data-testid="stDataFrame"] * { scrollbar-color: #496378 #132333; }
[data-testid="stVerticalBlock"] h1, [data-testid="stVerticalBlock"] h2,
[data-testid="stVerticalBlock"] h3, [data-testid="stVerticalBlock"] h4 { color: #EEF6FF !important; }
[data-testid="stMarkdownContainer"] > p, [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] * { color: #B7C9D8 !important; }
[data-testid="stAlert"] { border-radius: 12px !important; }
.stButton > button { border-radius: 10px !important; min-height: 40px; }
.stButton > button[kind="primary"] { background: #158B76 !important; color: #FFFFFF !important; border-color: #158B76 !important; }
.stButton > button[kind="primary"]:hover { background: #0D7967 !important; }
/* PHASE46 SOC THEME: END */
'''

def apply(path: pathlib.Path):
    original=path.read_text(encoding='utf-8')
    if MARKER_BEGIN in original:
        print('UNCHANGED: Phase 46 theme already installed'); return
    if 'st.set_page_config(' not in original or '<style>' not in original:
        raise SystemExit('Refusing to modify: not the expected Streamlit dashboard')
    end='</style>""", unsafe_allow_html=True)'
    if original.count(end)!=1:
        raise SystemExit(f'Refusing to modify: expected one style block, found {original.count(end)}')
    modified=original.replace(end, THEME+'\n'+end, 1)
    ast.parse(modified, filename=str(path))
    stamp=datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    backup=path.with_name(path.name+'.pre_phase46_'+stamp+'.bak')
    shutil.copy2(path,backup)
    try:
        path.write_text(modified,encoding='utf-8')
    except Exception:
        shutil.copy2(backup,path)
        raise
    print('SUCCESS: Contrast, KPI cards, header, tabs and background theme updated.')
    print('BACKUP:',backup)
    print('UPDATED:',path)
    print('NEXT: rebuild Phase 44 to include this dashboard theme in the packaged SOC.')

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=pathlib.Path,default=pathlib.Path(__file__).resolve().parent)
    parser.add_argument('--file',type=pathlib.Path)
    args=parser.parse_args()
    path=args.file or args.root/'phase39_soc_dashboard.py'
    if not path.is_file():
        raise SystemExit('Missing dashboard source: '+str(path))
    apply(path)

if __name__=='__main__': main()
