"""Phase 24: explain Phase 23's *retrospective* Random Forest alerts with SHAP.

Uses the exact model feature order and reconciles each saved scored record to its
original feature row by Phase 23's record_id algorithm. No typed text is loaded.
SHAP here explains the *timing-only* RF model; PnP details are contextual only.

Example:
  python phase24_shap_explain.py
  python phase24_shap_explain.py --all --max-plots 5

Use only a trusted locally-created joblib model (joblib deserialization executes code).
"""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
PROCESSED = ROOT / 'data' / 'processed'
PHASE23 = ROOT / 'outputs' / 'phase23'
OUTPUT = ROOT / 'outputs' / 'phase24'
SOURCE_FILES = {
    'human_windows': PROCESSED / 'phase17_benign_auto.csv',
    'flipper_hid_lab': PROCESSED / 'phase19_attack_lab.csv',
}


def row_string(row, column):
    value = row.get(column, '')
    return '' if pd.isna(value) else str(value)


def index_source_rows(source, data):
    """Reproduce the unique IDs assigned by Phase 23's score_data."""
    ids = []
    for n, (_, row) in enumerate(data.iterrows()):
        parts = [source, row_string(row, 'session_id'), row_string(row, 'device_id'),
                 row_string(row, 'window_id'), str(n)]
        ids.append(hashlib.sha256('|'.join(parts).encode('utf-8')).hexdigest()[:16])
    if len(ids) != len(set(ids)):
        raise ValueError(f'Duplicate computed record IDs for {source}')
    return data.assign(record_id=ids).set_index('record_id', drop=False)


def get_class1_shap(explainer, X, positive_class_position):
    """Handle both newer ndarray and older list-of-arrays SHAP APIs."""
    raw = explainer.shap_values(X)
    if isinstance(raw, list):
        vals = np.asarray(raw[positive_class_position], dtype=float)
    else:
        raw = np.asarray(raw, dtype=float)
        if raw.ndim == 3:
            vals = raw[:, :, positive_class_position]
        elif raw.ndim == 2:
            vals = raw
        else:
            raise ValueError(f'Unexpected SHAP value shape {raw.shape}')
    base = np.asarray(explainer.expected_value, dtype=float).reshape(-1)
    expected = float(base[positive_class_position] if len(base) > 1 else base[0])
    if vals.shape != X.shape:
        raise ValueError(f'SHAP output {vals.shape} != feature matrix {X.shape}')
    return vals, expected


def save_bar_plot(explanation, path):
    # Optional per-alert chart. No source data/keystrokes included.
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    ordered = sorted(explanation['contributions'], key=lambda c: abs(c['shap_value']), reverse=True)[:7]
    ordered.reverse()
    fig, ax = plt.subplots(figsize=(9, 4.7))
    bars = ax.barh([r['feature'] for r in ordered], [r['shap_value'] for r in ordered])
    for bar, item in zip(bars, ordered):
        bar.set_color('#b45309' if item['shap_value'] > 0 else '#2563eb')
    ax.axvline(0, color='black', linewidth=0.8)
    ax.set_xlabel('SHAP contribution to RF class-1 score (probability points)')
    ax.set_title('Record ' + explanation['record_id'] + ' — timing only')
    fig.tight_layout()
    fig.savefig(path, dpi=140)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description='Explain saved Phase 23 timing-based predictions')
    ap.add_argument('--all', action='store_true', help='Explain ALL scored windows (default: RF-flagged only)')
    ap.add_argument('--max-plots', type=int, default=4, help='Max explanation PNGs (0 disables plots)')
    args = ap.parse_args()
    if args.max_plots < 0:
        ap.error('--max-plots must be >= 0')

    model_path = PHASE23 / 'keyrecs_rf.joblib'
    score_path = PHASE23 / 'scored_windows.csv'
    for path in [model_path, score_path, *SOURCE_FILES.values()]:
        if not path.is_file():
            raise FileNotFoundError(f'Missing {path}. Run Phase 23 train and score first.')

    # WARNING: joblib.load must never be used on untrusted model files.
    bundle = joblib.load(model_path)
    features = bundle.get('features')
    model = bundle.get('model')
    if bundle.get('version') != 1 or not isinstance(features, list) or len(features) != 11:
        raise ValueError('Unexpected Phase 23 model bundle schema')
    if list(model.feature_names_in_) != features:
        raise ValueError('Saved model features do not match the bundle feature order')
    classes = list(model.classes_)
    if 1 not in classes:
        raise ValueError('No class 1 (HID-like timing) in saved model')
    positive_class_position = classes.index(1)

    scored = pd.read_csv(score_path, dtype={'record_id': str})
    necessary = {'record_id', 'source_dataset', 'rf_flag', 'rf_hid_class_score_uncalibrated'}
    if not necessary.issubset(scored.columns):
        raise ValueError('Missing Phase 23 scored CSV columns: ' + str(sorted(necessary - set(scored.columns))))
    if scored.record_id.duplicated().any():
        raise ValueError('Duplicate record IDs in scored CSV; cannot safely map explanations')
    selected = scored if args.all else scored[scored.rf_flag.eq(1)]
    if selected.empty:
        print('No rows selected. Use --all to explain non-alert windows too.')
        return

    source_frames = {}
    for source, path in SOURCE_FILES.items():
        df = pd.read_csv(path)
        missing = [c for c in features if c not in df.columns]
        if missing:
            raise ValueError(f'{path.name}: missing timing features: {missing}')
        source_frames[source] = index_source_rows(source, df)

    rows = []
    for _, record in selected.iterrows():
        source = record['source_dataset']
        if source not in source_frames:
            raise ValueError(f'Unrecognized source {source!r}; refusing to guess feature source')
        rid = record['record_id']
        if rid not in source_frames[source].index:
            raise ValueError(f'Cannot locate {rid} in {source}; re-run Phase 23 score to synchronize files')
        original = source_frames[source].loc[rid]
        vals = pd.to_numeric(original[features], errors='coerce').to_numpy(dtype=float)
        if not np.isfinite(vals).all():
            raise ValueError(f'Missing/invalid timing features in record {rid}')
        rows.append(vals)

    X = pd.DataFrame(rows, columns=features)
    predicted = model.predict_proba(X)[:, positive_class_position]
    expected_scores = selected.rf_hid_class_score_uncalibrated.to_numpy(dtype=float)
    # Phase 23 rounds scores to six decimal places.
    if not np.allclose(predicted, expected_scores, rtol=0, atol=1.1e-6):
        raise ValueError('Saved scores do not match saved model + source rows. Re-score using Phase 23.')

    try:
        import shap
    except ImportError as exc:
        raise SystemExit('Install SHAP: & \'c:\\Users\\samba\\AppData\\Local\\Microsoft\\WindowsApps\\python3.13.exe\' -m pip install shap matplotlib') from exc
    explainer = shap.TreeExplainer(model, model_output='raw', feature_perturbation='tree_path_dependent')
    shap_values, baseline = get_class1_shap(explainer, X, positive_class_position)
    reconstructed = baseline + shap_values.sum(axis=1)
    max_gap = float(np.max(np.abs(reconstructed - predicted)))
    if max_gap > 1e-4:
        raise ValueError(f'SHAP additivity failed (max score gap {max_gap:.6f}); aborting misleading explanations')

    OUTPUT.mkdir(parents=True, exist_ok=True)
    explanations = []
    long_form = []
    for i, (_, rec) in enumerate(selected.iterrows()):
        contributions = [
            {'feature': f, 'feature_value': round(float(X.iloc[i][f]), 6),
             'shap_value': round(float(shap_values[i, j]), 8),
             'direction': 'toward HID-like' if shap_values[i, j] > 0 else 'toward human-like' if shap_values[i, j] < 0 else 'neutral'}
            for j, f in enumerate(features)
        ]
        ranked = sorted(contributions, key=lambda x: abs(x['shap_value']), reverse=True)
        record = {
            'record_id': str(rec.record_id),
            'source_dataset': str(rec.source_dataset),
            'session_id': row_string(rec, 'session_id'),
            'device_id': row_string(rec, 'device_id'),
            'window_id': row_string(rec, 'window_id'),
            'rf_flag': int(rec.rf_flag),
            'model_class_1_baseline': round(baseline, 8),
            'rf_hid_score_uncalibrated': round(float(predicted[i]), 8),
            'top_feature': ranked[0]['feature'],
            'top_feature_shap': ranked[0]['shap_value'],
            'device_mapping_status': row_string(rec, 'mapping_status'),
            'device_event_relation': row_string(rec, 'event_relation'),
            'device_context_not_part_of_model': True,
            'contributions': ranked,
        }
        explanations.append(record)
        for c in ranked:
            long_form.append({k: record[k] for k in ('record_id', 'source_dataset', 'rf_hid_score_uncalibrated')}
                             | c)
        if i < args.max_plots:
            save_bar_plot(record, OUTPUT / f"explanation_{record['record_id']}.png")

    csv_cols = ['record_id', 'source_dataset', 'session_id', 'device_id', 'window_id',
                'rf_flag', 'rf_hid_score_uncalibrated', 'model_class_1_baseline',
                'top_feature', 'top_feature_shap', 'device_mapping_status', 'device_event_relation']
    pd.DataFrame([{k: e[k] for k in csv_cols} for e in explanations]).to_csv(OUTPUT / 'explanation_summary.csv', index=False)
    pd.DataFrame(long_form).to_csv(OUTPUT / 'feature_contributions.csv', index=False)
    payload = {
        'generated_utc': datetime.now(timezone.utc).isoformat(),
        'explanation_target': 'Random Forest class 1 (HID-like timing) score; uncalibrated',
        'model_timing_features_only': True,
        'shap_baseline': baseline,
        'important_warning': 'SHAP explains model behavior, not malicious intent or causal relationships. USB context is not part of this model.',
        'records': explanations,
    }
    (OUTPUT / 'explanations.json').write_text(json.dumps(payload, indent=2), encoding='utf-8')
    print('=== PHASE 24: SHAP EXPLAINABILITY ===')
    print('Explained windows:', len(selected), '(all windows)' if args.all else '(RF alerts only)')
    print('Model class-1 baseline:', round(baseline, 5))
    print('Max SHAP reconstruction error:', round(max_gap, 9))
    print('Top explanations:')
    for record in explanations[:5]:
        print(' ', record['record_id'], '| score:', f"{record['rf_hid_score_uncalibrated']:.4f}",
              '| main contributor:', record['top_feature'], f"({record['top_feature_shap']:+.4f})")
    print('Summary:', OUTPUT / 'explanation_summary.csv')
    print('Detailed contributions:', OUTPUT / 'feature_contributions.csv')
    print('Dashboard JSON:', OUTPUT / 'explanations.json')
    print('Charts saved:', min(args.max_plots, len(selected)))
    print('NOTES: Explanations are for timing-only RF, not USB effects. Review alerts manually.')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, FileNotFoundError) as error:
        raise SystemExit(f'ERROR: {error}')
