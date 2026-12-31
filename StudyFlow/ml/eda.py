"""Exploratory Data Analysis (EDA) and feature-selection summary pipeline."""
from pathlib import Path
import numpy as np
import pandas as pd

try:
    from .preprocessing import FEATURES, NUM, CAT, read_data_with_meta
except ImportError:
    from preprocessing import FEATURES, NUM, CAT, read_data_with_meta

ROOT = Path(__file__).resolve().parent


def compute_eda(df: pd.DataFrame, meta: dict = None) -> dict:
    """Produce structured EDA statistics, distributions, correlations, and feature rankings."""
    meta = meta or {}
    y = df['G3']
    risk = (y < 10)
    numeric_stats = []
    for col in NUM + ['G3']:
        s = df[col].dropna()
        corr = float(df[col].corr(y)) if col != 'G3' and s.nunique() > 1 else 1.0
        if not np.isfinite(corr):
            corr = 0.0
        numeric_stats.append({
            'feature': col,
            'missing': int(df[col].isna().sum()),
            'mean': round(float(s.mean()), 2) if len(s) else None,
            'std': round(float(s.std()), 2) if len(s) > 1 else 0.0,
            'min': round(float(s.min()), 2) if len(s) else None,
            'median': round(float(s.median()), 2) if len(s) else None,
            'max': round(float(s.max()), 2) if len(s) else None,
            'corr_with_G3': round(corr, 3),
        })

    # Grade distribution buckets (0-20 scale)
    bins = [(-0.1, 4.99, '0–4'), (4.99, 9.99, '5–9 (At Risk)'), (9.99, 13.99, '10–13'), (13.99, 16.99, '14–16'), (16.99, 20.1, '17–20')]
    grade_distribution = []
    for lo, hi, label in bins:
        grade_distribution.append({
            'bucket': label,
            'G1': int(((df['G1'] > lo) & (df['G1'] <= hi)).sum()),
            'G2': int(((df['G2'] > lo) & (df['G2'] <= hi)).sum()),
            'G3': int(((df['G3'] > lo) & (df['G3'] <= hi)).sum()),
        })

    categorical_breakdown = {}
    for col in CAT:
        groups = []
        for val, grp in df.groupby(col, dropna=True):
            groups.append({
                'value': str(val),
                'count': int(len(grp)),
                'mean_G3': round(float(grp['G3'].mean()), 2),
                'risk_rate': round(float((grp['G3'] < 10).mean() * 100), 1),
            })
        categorical_breakdown[col] = groups

    # Feature selection ranking by absolute correlation with target G3 (plus categorical mean gap)
    selected_ranking = []
    for st in numeric_stats:
        if st['feature'] == 'G3':
            continue
        selected_ranking.append({
            'feature': st['feature'],
            'type': 'numeric',
            'score': round(abs(st['corr_with_G3']), 3),
            'signal': f"r = {st['corr_with_G3']:+.3f} with final grade G3",
        })
    for col, groups in categorical_breakdown.items():
        if len(groups) >= 2:
            gap = abs(groups[0]['mean_G3'] - groups[1]['mean_G3']) / 20.0
        else:
            gap = 0.0
        selected_ranking.append({
            'feature': col,
            'type': 'categorical',
            'score': round(float(gap), 3),
            'signal': ' / '.join(f"{g['value']}: {g['mean_G3']}" for g in groups),
        })
    selected_ranking.sort(key=lambda x: x['score'], reverse=True)

    return {
        'rows': int(len(df)),
        'features': FEATURES,
        'source_schema': meta.get('source_schema', 'UCI Student Performance schema'),
        'column_mapping': meta.get('column_mapping', {k: k for k in FEATURES + ['G3']}),
        'missing_total': int(df[FEATURES + ['G3']].isna().sum().sum()),
        'risk_balance': {
            'at_risk_count': int(risk.sum()),
            'on_track_count': int((~risk).sum()),
            'at_risk_pct': round(float(risk.mean() * 100), 1),
        },
        'numeric_stats': numeric_stats,
        'grade_distribution': grade_distribution,
        'categorical_breakdown': categorical_breakdown,
        'feature_selection': selected_ranking,
    }


def load_eda(subject: str) -> dict:
    """Compute EDA directly from bundled UCI dataset files when available."""
    if subject not in ('mat', 'por'):
        raise ValueError('Live CSV EDA available for mat and por; custom datasets store EDA inside their trained report.')
    path = ROOT / 'data' / f'student-{subject}.csv'
    df, meta = read_data_with_meta(path)
    return compute_eda(df, meta)
