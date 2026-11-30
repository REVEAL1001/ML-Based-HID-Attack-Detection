"""Phase 18: one-command integrity and evaluation-readiness audit.

Usage (from CSP folder):
    python phase18_research_readiness.py
    python phase18_research_readiness.py --attack path/to/verified_attack_windows.csv

Read-only. Never invents attack observations, labels, or accuracy metrics.
"""
import argparse
from pathlib import Path
import sys
import pandas as pd
import numpy as np

BENIGN_PATH = Path('data/processed/phase17_benign_auto.csv')
FEATURES = [
    'mean_dwell_ms','median_dwell_ms','std_dwell_ms',
    'mean_interval_ms','median_interval_ms','std_interval_ms',
    'iqr_interval_ms','mean_flight_ms','median_flight_ms',
    'negative_flight_fraction','long_interval_fraction'
]
KEY = ['session_id','device_id','window_id']


def read_check(path, kind):
    if not path.is_file():
        raise ValueError(f'{kind} file not found: {path}')
    df = pd.read_csv(path, dtype={'participant_id':'string','run_id':'string',
                                   'session_id':'string','device_id':'string',
                                   'condition':'string','label_source':'string'})
    required = FEATURES + KEY + ['run_id','label']
    if kind == 'benign':
        required += ['participant_id','condition','mapping_status','event_relation']
    missing = sorted(set(required)-set(df.columns))
    if missing:
        raise ValueError(f'{kind} missing columns: {missing}')
    if df.empty:
        raise ValueError(f'{kind} CSV is empty')
    for col in FEATURES:
        df[col] = pd.to_numeric(df[col], errors='coerce')
    for col in KEY+['run_id']:
        if df[col].isna().any() or (df[col].astype(str).str.strip() == '').any():
            raise ValueError(f'{kind} has missing {col}')
    return df


def inspect(df, kind, expected_label):
    print(f'\n=== {kind.upper()} DATA CHECK ===')
    print('Windows:', len(df))
    print('Sessions:', df.session_id.nunique())
    print('Runs:', df.run_id.nunique())
    print('Device tokens:', df.device_id.nunique())
    if 'participant_id' in df:
        print('Participants:', df.participant_id.nunique())
    print('Labels:', df.label.value_counts(dropna=False).to_dict())
    duplicates = int(df.duplicated(KEY).sum())
    bad_features = int((~np.isfinite(df[FEATURES].to_numpy(dtype=float))).any(axis=1).sum())
    bad_fractions = int((~df['negative_flight_fraction'].between(0,1) |
                         ~df['long_interval_fraction'].between(0,1)).sum())
    bad_windows = int((df['key_pairs'] != 30).sum()) if 'key_pairs' in df else None
    bad_identity = int((df.groupby('session_id')['run_id'].nunique() > 1).sum())
    print('Duplicate session/device/window rows:', duplicates)
    print('Rows with invalid numeric features:', bad_features)
    print('Rows with invalid fractions:', bad_fractions)
    if bad_windows is not None:
        print('Windows not containing 30 pairs:', bad_windows)
    print('Sessions assigned to multiple run IDs:', bad_identity)
    labels = pd.to_numeric(df.label, errors='coerce')
    wrong_labels = int((labels != expected_label).sum())
    print('Incorrect or missing labels:', wrong_labels)
    ok = not any([duplicates,bad_features,bad_fractions,bad_identity,wrong_labels,
                  bad_windows or 0])
    if 'condition' in df:
        print('\nCondition counts:')
        print(df.groupby('condition', dropna=False).agg(
            windows=('window_id','size'), sessions=('session_id','nunique'),
            runs=('run_id','nunique')).to_string())
        print('\nDevice mapping:')
        print(df.mapping_status.value_counts(dropna=False).to_string())
        print('\nEvent relation:')
        print(df.event_relation.value_counts(dropna=False).to_string())
    print('\nIntegrity:', 'PASS' if ok else 'FAIL')
    return ok


def main():
    parser = argparse.ArgumentParser(description='Audit HID research data and evaluation readiness')
    parser.add_argument('--attack', type=Path,
                        help='Optional CSV from independently verified authorized attack runs (never relabel human data)')
    args = parser.parse_args()
    try:
        benign = read_check(BENIGN_PATH,'benign')
        benign_ok = inspect(benign,'benign',0)
        print('\n=== EXPERIMENT READINESS ===')
        if benign.participant_id.nunique() < 3:
            print('BLOCKER: Fewer than 3 consenting human participants. Cannot assess unseen-person generalization.')
        if benign.run_id.nunique() < 6:
            print('PILOT GAP: Fewer than 6 independent benign runs.')
        if benign.condition.nunique() < 2:
            print('PILOT GAP: Need benign built-in AND benign external keyboard conditions.')
        if not args.attack:
            print('BLOCKER: No independently labeled physical HID-injection data supplied.')
            print('No attack detection accuracy or F1 can be calculated from this benign-only dataset.')
        else:
            attacks = read_check(args.attack, 'attack')
            attack_ok = inspect(attacks,'attack',1)
            if attacks.run_id.nunique() < 3:
                print('BLOCKER: Need independent attack runs, including held-out runs.')
            if 'scenario' not in attacks.columns or attacks['scenario'].dropna().nunique() < 2:
                print('BLOCKER: Need attack scenario metadata and more than one controlled scenario.')
            collisions = set(benign.session_id).intersection(set(attacks.session_id))
            if collisions:
                print('BLOCKER: Session IDs appear in both benign and attack data:', len(collisions))
            if not attack_ok:
                print('BLOCKER: Attack data integrity checks failed.')
        if not benign_ok:
            return 2
        print('\nNEXT: Preserve raw measurements; collect separate consented sessions, then verified lab HID trials.')
        print('Do not split adjacent windows randomly: keep participants/runs isolated in evaluation.')
        return 0
    except (ValueError, OSError, pd.errors.ParserError) as e:
        print('ERROR:', e, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
