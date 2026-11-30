"""Phase 16: opt-in benign pilot dataset registry, no typed content stored.

Commands:
  python phase16_pilot.py list
  python phase16_pilot.py add --session SESSION --device DEVICE --participant P001 --condition built_in
  python phase16_pilot.py summary

Only controlled benign sessions can be labeled here (label=0).
"""
import argparse
from pathlib import Path
import pandas as pd

BASE = Path('data/processed')
WINDOWS = BASE / 'windows_raw_input_features_v4.csv'
MAPPING = BASE / 'phase14_device_mapping.csv'
EVENTS = Path('data/device_events.csv')
OUTPUT = BASE / 'phase16_benign_pilot.csv'
FEATURES = [
    'mean_dwell_ms', 'median_dwell_ms', 'std_dwell_ms',
    'mean_interval_ms', 'median_interval_ms', 'std_interval_ms',
    'iqr_interval_ms', 'mean_flight_ms', 'median_flight_ms',
    'negative_flight_fraction', 'long_interval_fraction'
]
KEY = ['session_id', 'device_id', 'window_id']


def load_csv(path, required):
    if not path.is_file():
        raise SystemExit(f'Missing {path}. Run your Phase 14 collector first.')
    df = pd.read_csv(path, dtype={'device_id': str, 'session_id': str})
    missing = set(required) - set(df.columns)
    if missing:
        raise SystemExit(f'{path} missing columns: {sorted(missing)}')
    return df


def load_windows():
    w = load_csv(WINDOWS, KEY + FEATURES + ['window_start_utc', 'window_end_utc'])
    if w.duplicated(KEY).any():
        raise SystemExit('Duplicate timing windows found in Phase 14 input. Investigate before labeling.')
    return w


def list_sources(w):
    print('=== AVAILABLE PHASE 14 SOURCES ===')
    result = (w.groupby(['session_id', 'device_id'], as_index=False)
              .agg(windows=('window_id', 'count'),
                   first_window=('window_start_utc', 'min')))
    print(result.to_string(index=False))
    print('\nIdentify the intended physical keyboard from your experiment notes.')
    print('The device token alone does NOT tell you whether it is built-in or external.')


def add(w, args):
    selected = w[(w.session_id == args.session) & (w.device_id == args.device)].copy()
    if selected.empty:
        raise SystemExit('No matching session/device. Use: python phase16_pilot.py list')
    if not args.participant.strip() or not args.run.strip():
        raise SystemExit('participant and run IDs must be nonempty.')
    mapping = load_csv(MAPPING, ['session_id','device_id','mapping_status','pnp_event_hash'])
    mapping = mapping[(mapping.session_id == args.session) & (mapping.device_id == args.device)]
    if len(mapping) != 1:
        raise SystemExit(f'Expected exactly one mapping for this source, got {len(mapping)}. Investigate before labeling.')
    record = mapping.iloc[0]
    if record['mapping_status'] != 'MATCHED':
        raise SystemExit('Device mapping is not MATCHED; do not silently treat it as verified.')

    selected['window_start_utc'] = pd.to_datetime(selected['window_start_utc'], utc=True)
    selected['window_end_utc'] = pd.to_datetime(selected['window_end_utc'], utc=True)
    h = record.get('pnp_event_hash', '')
    if not isinstance(h, str) or not h:
        raise SystemExit('Missing PnP event hash.')
    event_df = load_csv(EVENTS, ['timestamp_utc','event_type','device_hash'])
    event_df['timestamp_utc'] = pd.to_datetime(event_df['timestamp_utc'], utc=True)
    own = event_df[event_df.device_hash.eq(h)].sort_values('timestamp_utc')

    correlations = []
    for _, r in selected.iterrows():
        # Include only events inside the last 10 minutes. Do not make old events
        # from prior experiments appear 'recent'.
        begin = r['window_start_utc'] - pd.Timedelta(minutes=10)
        history = own[(own.timestamp_utc >= begin) &
                      (own.timestamp_utc <= r['window_end_utc'])]
        additions = history[history.event_type == 'ADDED']
        if additions.empty:
            correlations.append(('NO_RECENT_MATCHED_ADDITION', float('nan')))
            continue
        latest = additions.iloc[-1]['timestamp_utc']
        removal_after = history[(history.event_type == 'REMOVED') & (history.timestamp_utc > latest)]
        if not removal_after.empty:
            correlations.append(('REMOVED_AFTER_ADDITION', float('nan')))
        elif latest > r['window_start_utc']:
            correlations.append(('ADDITION_DURING_WINDOW', (latest-r['window_start_utc']).total_seconds()))
        else:
            correlations.append(('ADDITION_BEFORE_WINDOW', (r['window_start_utc']-latest).total_seconds()))

    selected['event_relation'] = [x[0] for x in correlations]
    selected['seconds_from_observed_arrival'] = [x[1] for x in correlations]
    selected['mapping_status'] = record['mapping_status']
    selected['participant_id'] = args.participant
    selected['run_id'] = args.run
    selected['condition'] = args.condition
    selected['label'] = 0  # Human / benign ONLY, explicitly controlled experiment
    selected['label_source'] = 'operator_confirmed_benign'
    selected['experiment_id'] = args.experiment

    if OUTPUT.exists():
        old = load_csv(OUTPUT, KEY)
        existing = set(map(tuple, old[KEY].itertuples(index=False, name=None)))
        incoming = set(map(tuple, selected[KEY].itertuples(index=False, name=None)))
        overlap = existing & incoming
        if overlap:
            raise SystemExit(f'{len(overlap)} windows already registered. No duplicates appended.')
        if (old.session_id.eq(args.session) & old.device_id.eq(args.device)).any():
            raise SystemExit('This device/session is already registered.')
        # Existing and new labels are assembled with a consistent schema.
        combined = pd.concat([old, selected], ignore_index=True)
    else:
        combined = selected
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    combined.to_csv(OUTPUT, index=False)
    print(f'Added {len(selected)} benign windows for {args.participant} / {args.condition}.')
    print('Saved:', OUTPUT)
    print('Event relation is observational, not proof of a verified physical-device identity.')


def summary():
    d = load_csv(OUTPUT, KEY + ['participant_id','run_id','condition','label'])
    print('=== BENIGN PILOT SUMMARY ===')
    print('Windows:', len(d), '| Participants:', d.participant_id.nunique(),
          '| Runs:', d.run_id.nunique(), '| Sessions:', d.session_id.nunique())
    print(d.groupby('condition').agg(windows=('window_id','size'),
                                     runs=('run_id','nunique'),
                                     sessions=('session_id','nunique')).to_string())
    print('\nNo malicious samples are labeled or invented by this script.')


def main():
    parser = argparse.ArgumentParser(description='Phase 16 benign pilot registry')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('list')
    addp = sub.add_parser('add')
    addp.add_argument('--session', required=True)
    addp.add_argument('--device', required=True)
    addp.add_argument('--participant', required=True)
    addp.add_argument('--run', required=True, help='Unique experiment-run ID, e.g. RUN001')
    addp.add_argument('--experiment', default='PILOT16')
    addp.add_argument('--condition', required=True, choices=['built_in','external'])
    sub.add_parser('summary')
    args = parser.parse_args()
    if args.command == 'summary':
        summary()
    else:
        w = load_windows()
        if args.command == 'list':
            list_sources(w)
        else:
            add(w, args)


if __name__ == '__main__':
    main()
