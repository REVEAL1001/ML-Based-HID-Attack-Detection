"""Join Phase 13 foreground timing windows to exact-matched Phase 7 PnP events.
Only the observed entry fingerprint is joined; no raw IDs or key data are saved.
"""
from pathlib import Path
import pandas as pd

base = Path('data/processed')
w = pd.read_csv(base / 'windows_raw_input_features_v3.csv')
m = pd.read_csv(base / 'phase13_device_mapping.csv', dtype=str).fillna('')
e = pd.read_csv('data/device_events.csv', dtype=str).fillna('')

session = w['session_id'].iloc[-1]
w = w[w.session_id == session].copy()
m = m[m.session_id == session].copy().drop_duplicates(['session_id', 'device_id'], keep='last')
w = w.merge(m, on=['session_id', 'device_id'], how='left', validate='many_to_one')
e['timestamp_utc'] = pd.to_datetime(e['timestamp_utc'], utc=True)
w['window_start_utc'] = pd.to_datetime(w['window_start_utc'], utc=True)
w['window_end_utc'] = pd.to_datetime(w['window_end_utc'], utc=True)

rows = []
for _, win in w.iterrows():
    h = win.get('pnp_event_hash', '')
    own = e[(e.device_hash == h) & (e.event_type == 'ADDED')] if isinstance(h, str) and h else e.iloc[:0]
    own = own[own.timestamp_utc <= win.window_end_utc].sort_values('timestamp_utc')
    if own.empty:
        relation = 'NO_MATCHED_ADDITION'
        delta = None
    else:
        event_time = own.timestamp_utc.iloc[-1]
        if event_time > win.window_start_utc:
            relation = 'MATCHED_ADDITION_DURING_WINDOW'
            delta = (event_time - win.window_start_utc).total_seconds()
        else:
            relation = 'MATCHED_ADDITION_BEFORE_WINDOW'
            delta = (win.window_start_utc - event_time).total_seconds()
    rows.append(dict(
        session_id=session, device_id=win.device_id, window_id=win.window_id,
        mapping_status=win.get('mapping_status', 'UNMATCHED'),
        parent_fingerprint=win.get('parent_fingerprint', ''),
        relation=relation, seconds=delta,
        window_start_utc=win.window_start_utc,
    ))

out = pd.DataFrame(rows)
print('=== PHASE 13: DEVICE-SPECIFIC EVENT JOIN ===')
print('Session:', session)
print('Timing windows:', len(out))
print('Mapped window rows:', int((out.mapping_status == 'MATCHED').sum()))
print(out[['device_id','window_id','mapping_status','relation','seconds']].to_string(index=False))
path = base / 'phase13_device_join.csv'
out.to_csv(path, index=False)
print('Saved:', path)
print('Caution: PnP association is not physical-hardware authentication.')
