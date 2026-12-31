"""Model loading, prediction, counterfactual explanations, and EDA access."""
from pathlib import Path
from functools import lru_cache
import joblib
import pandas as pd
import numpy as np
from .preprocessing import FEATURES, NUM, CAT
from .eda import load_eda

ROOT = Path(__file__).parent / 'artifacts'


@lru_cache(maxsize=3)
def cached(subject, stamp):
    return joblib.load(ROOT / subject / 'bundle.joblib')


def load(subject):
    if subject not in ('mat', 'por', 'custom'):
        raise ValueError('Unknown dataset')
    path = ROOT / subject / 'bundle.joblib'
    if not path.exists():
        raise ValueError('Train this dataset first')
    return cached(subject, path.stat().st_mtime_ns)


def get_eda(subject):
    """Return full EDA summary from bundle report, live CSV, or fallback report metrics."""
    b = load(subject)
    rep = b['report']
    if rep.get('eda'):
        return rep['eda']
    csv_path = Path(__file__).parent / 'data' / f'student-{subject}.csv'
    if subject in ('mat', 'por') and csv_path.exists():
        return load_eda(subject)
    # Fallback summary when raw CSVs are excluded (e.g. serverless Vercel deployment)
    imp = rep.get('importance', {})
    ranking = []
    for k, v in sorted(imp.items(), key=lambda x: -x[1]):
        clean = k.replace('numeric__', '').replace('category__', '')
        ranking.append({'feature': clean, 'type': 'encoded', 'score': round(float(v), 3), 'signal': f'RF importance {v * 100:.1f}%'})
    return {
        'rows': rep.get('rows', 0),
        'features': rep.get('features', FEATURES),
        'source_schema': rep.get('source_schema', 'UCI Student Performance schema'),
        'column_mapping': rep.get('column_mapping', {k: k for k in FEATURES + ['G3']}),
        'missing_total': 0,
        'risk_balance': None,
        'numeric_stats': [],
        'grade_distribution': [],
        'categorical_breakdown': {},
        'feature_selection': ranking,
    }


def predict(subject, values, model='Random Forest'):
    b = load(subject)
    if model not in b['models']:
        raise ValueError('Unknown model')
    row = {}
    for k in NUM:
        v = values.get(k, b['default'][k])
        if isinstance(v, bool):
            raise ValueError(k + ' invalid')
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise ValueError(k + ' must be numeric')
        lo, hi = {'studytime': (1, 4), 'failures': (0, 3), 'absences': (0, 93)}.get(k, (0, 20))
        if not lo <= v <= hi:
            raise ValueError(k + ' out of range')
        row[k] = v
    for k in CAT:
        v = values.get(k, b['default'][k])
        if v not in ('yes', 'no'):
            raise ValueError(k + ' must be yes or no')
        row[k] = v
    r, c = b['models'][model]
    frame = pd.DataFrame([row], columns=FEATURES)
    score = float(np.clip(r.predict(frame)[0], 0, 20))
    risk = float(c.predict_proba(frame)[0, 1])
    counter = pd.DataFrame([{**row, k: b['default'][k]} for k in FEATURES], columns=FEATURES)
    impacts = score - np.clip(r.predict(counter), 0, 20)
    factors = sorted(
        [dict(feature=k, impact=round(float(v), 3), reference=b['default'][k]) for k, v in zip(FEATURES, impacts)],
        key=lambda x: abs(x['impact']),
        reverse=True,
    )
    Z = b['prep'].transform(frame)
    cluster = int(b['km'].predict(Z)[0])
    return dict(
        expected_score=score,
        risk_probability=risk,
        at_risk=risk >= .5,
        cluster=cluster,
        profile=b['report']['clusters'][cluster]['label'],
        factors=factors,
        model=model,
        scope=subject,
        inputs=row,
    )
