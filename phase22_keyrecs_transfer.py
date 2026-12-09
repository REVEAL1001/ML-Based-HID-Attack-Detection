"""Phase 22: KeyRecs-centered, out-of-domain HID evaluation.

TRAIN: KeyRecs human feature windows + synthetic HID feature windows.
TEST A: participant/run-held-out KeyRecs + synthetic windows.
TEST B: ALL local Windows human + Flipper Zero windows (never used for fitting).

No key identities, characters, or raw typing streams are read.
This is a retrospective research comparison, NOT a live alerting system.
"""
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support, accuracy_score
from sklearn.model_selection import GroupShuffleSplit

BASE = Path('data/processed')
FILES = {
    'keyrecs': BASE / 'human_features.csv',
    'synthetic': BASE / 'machine_features.csv',
    'windows_human': BASE / 'phase17_benign_auto.csv',
    'flipper': BASE / 'phase19_attack_lab.csv',
}
FEATURES = [
    'mean_dwell_ms', 'median_dwell_ms', 'std_dwell_ms',
    'mean_interval_ms', 'median_interval_ms', 'std_interval_ms',
    'iqr_interval_ms', 'mean_flight_ms', 'median_flight_ms',
    'negative_flight_fraction', 'long_interval_fraction',
]


def load(name):
    path = FILES[name]
    if not path.is_file():
        sys.exit(f'Missing {path}. Run from your CSP project directory.')
    frame = pd.read_csv(path)
    missing = [c for c in FEATURES if c not in frame.columns]
    if missing:
        sys.exit(f'{path}: missing feature columns: {missing}')
    if frame.empty:
        sys.exit(f'{path}: no records found')
    frame = frame.copy()
    for c in FEATURES:
        frame[c] = pd.to_numeric(frame[c], errors='coerce')
    bad = ~np.isfinite(frame[FEATURES].to_numpy(dtype=float)).all(axis=1)
    if bad.any():
        sys.exit(f'{path}: {bad.sum()} invalid feature rows; inspect source, do not silently drop.')
    return frame


def split_groups(frame, col):
    if col not in frame.columns:
        sys.exit(f'Missing group field: {col}')
    if frame[col].isna().any() or frame[col].nunique() < 2:
        sys.exit(f'Insufficient distinct non-null {col} groups for a holdout')
    splitter = GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=42)
    train, test = next(splitter.split(frame, groups=frame[col]))
    return frame.iloc[train], frame.iloc[test]


def report(label, true, predicted, data=None, breakdown=None):
    true = np.asarray(true, dtype=int)
    predicted = np.asarray(predicted, dtype=int)
    tn, fp, fn, tp = confusion_matrix(true, predicted, labels=[0, 1]).ravel()
    p, r, f1, _ = precision_recall_fscore_support(
        true, predicted, labels=[1], average=None, zero_division=0
    )
    print(f'\n=== {label} ===')
    print(f'Windows: {len(true)} | human: {(true == 0).sum()} | HID: {(true == 1).sum()}')
    print('Confusion matrix [[TN, FP], [FN, TP]]:', [[int(tn), int(fp)], [int(fn), int(tp)]])
    print(f'Accuracy: {accuracy_score(true, predicted):.3f}')
    print(f'HID precision: {p[0]:.3f} | recall: {r[0]:.3f} | F1: {f1[0]:.3f}')
    print(f'Human false-positive rate: {fp / (tn + fp):.3%}' if tn + fp else 'Human FPR: unavailable')
    if data is not None and breakdown and breakdown in data.columns:
        print(f'Breakdown by {breakdown}:')
        for category, sub in data.reset_index(drop=True).groupby(breakdown, dropna=False):
            idx = sub.index.to_numpy()
            count = len(idx)
            flagged = int(predicted[idx].sum())
            print(f'  {category}: {flagged}/{count} flagged ({flagged / count:.1%})')


def main():
    keyrecs = load('keyrecs')
    synthetic = load('synthetic')
    win_human = load('windows_human')
    flipper = load('flipper')
    for label, frame, target in [('Windows human', win_human, 0), ('Flipper', flipper, 1)]:
        if 'label' in frame and not frame['label'].eq(target).all():
            sys.exit(f'{label}: unexpected labels; verify experiment registry.')

    h_train, h_test = split_groups(keyrecs, 'participant')
    a_train, a_test = split_groups(synthetic, 'run_id')

    train = pd.concat([h_train.assign(_label=0), a_train.assign(_label=1)], ignore_index=True)
    internal = pd.concat([h_test.assign(_label=0), a_test.assign(_label=1)], ignore_index=True)
    external = pd.concat([win_human.assign(_label=0), flipper.assign(_label=1)], ignore_index=True)
    print('=== PHASE 22: KEYRECS-CENTERED CROSS-DOMAIN TEST ===')
    print(f'Training: {len(h_train)} KeyRecs human + {len(a_train)} synthetic HID windows')
    print(f'Internal held-out: {len(h_test)} KeyRecs human + {len(a_test)} synthetic HID windows')
    print(f'EXTERNAL, NEVER TRAINED ON: {len(win_human)} local human + {len(flipper)} Flipper windows')
    print('Split: humans by participant; synthetic attacks by run_id.')

    model = RandomForestClassifier(
        n_estimators=200, class_weight='balanced', random_state=42, n_jobs=-1
    )
    model.fit(train[FEATURES], train['_label'])
    internal_pred = model.predict(internal[FEATURES])
    external_pred = model.predict(external[FEATURES])
    report('A: KEYRECS + SYNTHETIC GROUP-HELD-OUT', internal['_label'], internal_pred)
    report('B: LOCAL WINDOWS + PHYSICAL FLIPPER (CROSS-DOMAIN)', external['_label'], external_pred)

    p_human = model.predict(win_human[FEATURES])
    p_flipper = model.predict(flipper[FEATURES])
    print('\nLOCAL CONDITION BREAKDOWN:')
    if 'condition' in win_human:
        for c, group in win_human.groupby('condition'):
            idx = group.index
            predictions = model.predict(group[FEATURES])
            print(f'  human/{c}: {int(predictions.sum())}/{len(group)} flagged')
    if 'condition' in flipper:
        for c, group in flipper.groupby('condition'):
            predictions = model.predict(group[FEATURES])
            print(f'  flipper/{c}: {int(predictions.sum())}/{len(group)} flagged')

    print('\nFEATURE IMPORTANCE (model-level, not causal explanation):')
    for feature, value in sorted(zip(FEATURES, model.feature_importances_), key=lambda x: -x[1])[:6]:
        print(f'  {feature}: {value:.4f}')
    print('\nREFERENCE (post-hoc chosen, not independent): 20ms dwell rule on the same local pilot')
    exploratory = (external['median_dwell_ms'] < 20).astype(int)
    report('C: LOCAL RULE, DEVELOPMENT DATA ONLY', external['_label'], exploratory)
    print('\nINTERPRETATION LIMITS:')
    print('- The Flipper tests come from one known device/few runs; local human participants are few.')
    print('- KeyRecs and local Windows records differ in collection domain; confounding is possible.')
    print('- KeyRecs lacks USB arrival metadata: this tests TIMING ONLY, not a combined USB classifier.')
    print('- Windows/Flipper data is held out from fitting, but this is still a small exploratory pilot.')
    print('- Report run- and participant-level uncertainty before any real-world effectiveness claim.')


if __name__ == '__main__':
    main()
