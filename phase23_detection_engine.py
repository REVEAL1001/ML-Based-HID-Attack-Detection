"""Phase 23: KeyRecs-centered research detection engine (retrospective).

Commands (run from CSP, or anywhere):
  python phase23_detection_engine.py train
  python phase23_detection_engine.py score --dataset local
  python phase23_detection_engine.py score --file data/processed/your_windows.csv

TRAIN on KeyRecs human features and synthetic HID features only; local data is never fitted.
SCORE feature windows and write review-only alerts. No keyboard hooks or device blocking.
Predicted probabilities are NOT calibrated real-world attack probabilities.
Do not load model files from untrusted sources: joblib uses Python pickle internally.
"""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support
from sklearn.model_selection import GroupShuffleSplit

ROOT = Path(__file__).resolve().parent
BASE = ROOT / 'data' / 'processed'
OUT = ROOT / 'outputs' / 'phase23'
MODEL_FILE = OUT / 'keyrecs_rf.joblib'
META_FILE = OUT / 'model_metadata.json'
FEATURES = [
    'mean_dwell_ms', 'median_dwell_ms', 'std_dwell_ms',
    'mean_interval_ms', 'median_interval_ms', 'std_interval_ms',
    'iqr_interval_ms', 'mean_flight_ms', 'median_flight_ms',
    'negative_flight_fraction', 'long_interval_fraction',
]


def read_features(path):
    if not path.is_file():
        raise FileNotFoundError(f'Missing: {path}')
    data = pd.read_csv(path)
    if data.empty:
        raise ValueError(f'Empty dataset: {path}')
    missing = [c for c in FEATURES if c not in data.columns]
    if missing:
        raise ValueError(f'{path.name}: missing features: {missing}')
    data = data.copy()
    for col in FEATURES:
        data[col] = pd.to_numeric(data[col], errors='coerce')
    invalid = ~np.isfinite(data[FEATURES].to_numpy(dtype=float)).all(axis=1)
    if invalid.any():
        raise ValueError(f'{path.name}: {invalid.sum()} missing/nonfinite feature row(s); refusing to guess')
    for col in ('negative_flight_fraction', 'long_interval_fraction'):
        if not data[col].between(0, 1).all():
            raise ValueError(f'{path.name}: invalid {col}')
    if 'key_pairs' in data and not (data['key_pairs'] == 30).all():
        raise ValueError(f'{path.name}: contains windows of sizes other than 30 pairs')
    return data


def group_split(df, group_name):
    if group_name not in df or df[group_name].isna().any() or df[group_name].nunique() < 2:
        raise ValueError(f'Cannot group-split by {group_name}; need >=2 non-null groups')
    train_i, test_i = next(GroupShuffleSplit(n_splits=1, test_size=.2, random_state=42).split(
        df, groups=df[group_name]))
    a, b = df.iloc[train_i], df.iloc[test_i]
    assert set(a[group_name]).isdisjoint(set(b[group_name]))
    return a, b


def metrics(y, pred):
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel().tolist()
    precision, recall, f1, _ = precision_recall_fscore_support(
        y, pred, labels=[1], average=None, zero_division=0)
    return {'tn': tn, 'fp': fp, 'fn': fn, 'tp': tp,
            'hid_precision': round(float(precision[0]), 4),
            'hid_recall': round(float(recall[0]), 4),
            'hid_f1': round(float(f1[0]), 4),
            'human_fpr': round(float(fp/(tn+fp)), 4) if tn+fp else None}


def train():
    human = read_features(BASE / 'human_features.csv')
    synthetic = read_features(BASE / 'machine_features.csv')
    htr, hte = group_split(human, 'participant')
    atr, ate = group_split(synthetic, 'run_id')
    x_train = pd.concat([htr[FEATURES], atr[FEATURES]], ignore_index=True)
    y_train = np.r_[np.zeros(len(htr), dtype=int), np.ones(len(atr), dtype=int)]
    x_test = pd.concat([hte[FEATURES], ate[FEATURES]], ignore_index=True)
    y_test = np.r_[np.zeros(len(hte), dtype=int), np.ones(len(ate), dtype=int)]
    clf = RandomForestClassifier(n_estimators=200, class_weight='balanced',
                                 random_state=42, n_jobs=-1)
    clf.fit(x_train, y_train)
    heldout = metrics(y_test, clf.predict(x_test))
    OUT.mkdir(parents=True, exist_ok=True)
    joblib.dump({'model': clf, 'features': FEATURES, 'version': 1}, MODEL_FILE)
    metadata = {
        'trained_utc': datetime.now(timezone.utc).isoformat(),
        'training_sources': ['human_features.csv (KeyRecs)', 'machine_features.csv (synthetic)'],
        'local_windows_used_for_training': False,
        'n_keyrecs_train': len(htr), 'n_synthetic_train': len(atr),
        'n_keyrecs_internal_test': len(hte), 'n_synthetic_internal_test': len(ate),
        'internal_group_holdout': heldout,
        'threshold_ml': .5, 'threshold_rule_dwell_ms': 20.0,
        'model_probabilities_calibrated': False,
        'feature_importances': dict(sorted(zip(FEATURES, map(float, clf.feature_importances_)),
                                            key=lambda x: -x[1])),
        'limitations': ['Synthetic attack strategies occur in both training and internal holdout.',
                        'Local Windows/Flipper data was not used to train.',
                        'USB context is observational and is not an ML input.',
                        'Models have not been validated for production security use.'],
    }
    META_FILE.write_text(json.dumps(metadata, indent=2), encoding='utf-8')
    print('=== PHASE 23: MODEL TRAINED ===')
    print(f'KeyRecs human: {len(htr)} training / {len(hte)} held-out')
    print(f'Synthetic HID: {len(atr)} training / {len(ate)} held-out')
    print('Internal group-held-out confusion [[TN, FP], [FN, TP]]:',
          [[heldout['tn'], heldout['fp']], [heldout['fn'], heldout['tp']]])
    print('HID recall:', heldout['hid_recall'], 'Human FPR:', heldout['human_fpr'])
    print('Saved model:', MODEL_FILE)
    print('NOTE: local human/Flipper pilot not used for training.')


def safe_string(row, col):
    value = row.get(col, '')
    if pd.isna(value):
        return ''
    return str(value)


def score_data(name, frame, model):
    # Model only sees timing data. USB information is recorded separately.
    probabilities = model.predict_proba(frame[FEATURES])[:, 1]
    rf_flag = probabilities >= .5
    rule_flag = frame['median_dwell_ms'].to_numpy() < 20
    records = []
    for n, (_, row) in enumerate(frame.iterrows()):
        context_relation = safe_string(row, 'event_relation')
        mapped = safe_string(row, 'mapping_status')
        seconds = row.get('seconds_from_observed_arrival', np.nan)
        try:
            seconds = float(seconds)
            if not np.isfinite(seconds):
                seconds = None
        except (TypeError, ValueError):
            seconds = None
        reasons = []
        if rf_flag[n]:
            reasons.append('Random Forest flagged a timing pattern (not a calibrated risk probability)')
        if rule_flag[n]:
            reasons.append('Median dwell <20 ms (exploratory rule selected after inspecting pilot data)')
        if context_relation in ('ADDITION_BEFORE_WINDOW', 'ADDITION_DURING_WINDOW'):
            reasons.append('Matched device arrival observed near this window; not malicious on its own')
        if mapped == 'UNMATCHED':
            reasons.append('PnP association unavailable; identity uncertainty')
        alert_status = 'REVIEW' if rf_flag[n] else 'NO_RF_ALERT'
        # Stable ID for repeatable scoring; not a hardware identifier.
        record_key = '|'.join([name, safe_string(row, 'session_id'), safe_string(row, 'device_id'),
                               safe_string(row, 'window_id'), str(n)])
        event_id = hashlib.sha256(record_key.encode('utf-8')).hexdigest()[:16]
        rec = {
            'record_id': event_id, 'source_dataset': name,
            'session_id': safe_string(row, 'session_id'),
            'run_id': safe_string(row, 'run_id'),
            'device_id': safe_string(row, 'device_id'),
            'window_id': safe_string(row, 'window_id'),
            'condition': safe_string(row, 'condition'),
            'timestamp_utc': safe_string(row, 'timestamp_utc'),
            'rf_hid_class_score_uncalibrated': round(float(probabilities[n]), 6),
            'rf_flag': int(rf_flag[n]), 'rule_flag_development_only': int(rule_flag[n]),
            'alert_status': alert_status,
            'median_dwell_ms': round(float(row['median_dwell_ms']), 3),
            'median_interval_ms': round(float(row['median_interval_ms']), 3),
            'mapping_status': mapped, 'event_relation': context_relation,
            'seconds_from_observed_arrival': seconds,
            'reasons': ' | '.join(reasons) if reasons else 'No timing-based alert under current model threshold',
        }
        # Ground-truth label is retained ONLY for retrospective evaluation, never as an input.
        if 'label' in frame.columns:
            rec['operator_label_for_evaluation_only'] = int(row['label'])
        records.append(rec)
    return pd.DataFrame(records)


def score(which, filename=None):
    if not MODEL_FILE.is_file():
        raise FileNotFoundError('Model missing: first run `python phase23_detection_engine.py train`')
    bundle = joblib.load(MODEL_FILE)  # Load only our locally produced model.
    if bundle.get('features') != FEATURES or bundle.get('version') != 1:
        raise ValueError('Model feature schema/version does not match this script')
    model = bundle['model']
    inputs = []
    if filename:
        path = Path(filename).resolve()
        inputs.append((path.stem, read_features(path)))
    elif which == 'local':
        for name, file, expected in [
            ('human_windows', BASE / 'phase17_benign_auto.csv', 0),
            ('flipper_hid_lab', BASE / 'phase19_attack_lab.csv', 1),
        ]:
            df = read_features(file)
            if 'label' in df and not df['label'].eq(expected).all():
                raise ValueError(f'{file}: unexpected operator labels')
            inputs.append((name, df))
    else:
        raise ValueError('Choose `--dataset local` or `--file FILE.csv`')
    results = pd.concat([score_data(name, frame, model) for name, frame in inputs], ignore_index=True)
    OUT.mkdir(parents=True, exist_ok=True)
    csv_path = OUT / 'scored_windows.csv'
    results.to_csv(csv_path, index=False)
    alerts = results[results.rf_flag == 1].copy()
    alert_path = OUT / 'review_alerts.csv'
    alerts.to_csv(alert_path, index=False)
    print('=== PHASE 23: RETROSPECTIVE DETECTION ===')
    print('Scored windows:', len(results), 'RF timing alerts:', len(alerts),
          'Development-rule flags:', int(results.rule_flag_development_only.sum()))
    print('PnP matched:', int(results.mapping_status.eq('MATCHED').sum()),
          '| arrival-linked:', int(results.event_relation.isin(
              ['ADDITION_BEFORE_WINDOW', 'ADDITION_DURING_WINDOW']).sum()))
    if 'operator_label_for_evaluation_only' in results:
        y = results['operator_label_for_evaluation_only'].to_numpy(dtype=int)
        if set(np.unique(y)) == {0, 1}:
            m = metrics(y, results['rf_flag'].to_numpy(dtype=int))
            print('RETROSPECTIVE pilot [[TN,FP],[FN,TP]]:', [[m['tn'], m['fp']], [m['fn'], m['tp']]])
            print('HID recall:', m['hid_recall'], 'Human FPR:', m['human_fpr'])
    print('Scored CSV:', csv_path)
    print('Review-only alerts:', alert_path)
    print('USB metadata is NOT used to decide the RF class; connection alone never triggers an alert.')
    print('No live monitoring, hardware blocking, or production-valid accuracy claim.')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='command', required=True)
    sub.add_parser('train', help='Train KeyRecs+synthetic RF and save locally')
    scorer = sub.add_parser('score', help='Score already-collected feature windows')
    scorer.add_argument('--dataset', choices=['local'])
    scorer.add_argument('--file', help='Alternative single CSV to score')
    args = p.parse_args()
    if args.command == 'train':
        train()
    else:
        if bool(args.dataset) == bool(args.file):
            scorer.error('provide exactly one of --dataset local or --file FILE.csv')
        score(args.dataset, args.file)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, FileNotFoundError) as error:
        raise SystemExit(f'ERROR: {error}')
