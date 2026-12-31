"""Preprocessing and schema mapping for UCI & Kaggle education CSV datasets."""
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import OneHotEncoder, StandardScaler

NUM = ['G1', 'G2', 'studytime', 'failures', 'absences']
CAT = ['higher', 'internet']
FEATURES = NUM + CAT


def preprocess():
    return ColumnTransformer([
        ('numeric', Pipeline([
            ('impute', SimpleImputer(strategy='median')),
            ('scale', StandardScaler()),
        ]), NUM),
        ('category', Pipeline([
            ('impute', SimpleImputer(strategy='most_frequent')),
            ('encode', OneHotEncoder(handle_unknown='ignore', sparse_output=False)),
        ]), CAT),
    ])


def _norm_key(col: str) -> str:
    return col.strip().lower().replace(' ', '_').replace('-', '_')


def _scale_grade(series: pd.Series, *, strict_uci: bool):
    vals = pd.to_numeric(series, errors='raise' if strict_uci else 'coerce')
    finite = vals.dropna()
    if finite.empty:
        return vals, False
    if not strict_uci and finite.max() > 20.5 and finite.max() <= 100.0 and finite.min() >= 0.0:
        return (vals / 5.0).clip(0, 20), True
    return vals, False


def _map_yes_no(series: pd.Series, default: str = 'yes') -> pd.Series:
    def conv(v):
        if pd.isna(v):
            return None
        s = str(v).strip().lower()
        if s in ('yes', 'y', '1', 'true', 'high', 'completed'):
            return 'yes'
        if s in ('no', 'n', '0', 'false', 'low', 'none'):
            return 'no'
        return default
    return series.map(conv)


def read_data_with_meta(path):
    """Load a UCI, Kaggle Education, or custom student CSV into the canonical 7-feature schema.

    Never leaks target G3 into input features G1/G2.
    """
    raw = pd.read_csv(path, sep=None, engine='python')
    col_map = {_norm_key(c): c for c in raw.columns}
    mapping = {}

    def pick(*aliases):
        for a in aliases:
            if a in col_map:
                return col_map[a]
        return None

    # Detect whether this is a strict UCI-schema CSV (exact or classic alias columns)
    direct_aliases = {'term1': 'G1', 'term2': 'G2', 'final_grade': 'G3', 'study_time': 'studytime', 'past_failures': 'failures'}
    renamed = raw.rename(columns=direct_aliases)
    is_strict_uci = set(FEATURES + ['G3']) <= set(renamed.columns)

    if is_strict_uci:
        df = renamed[FEATURES + ['G3']].copy()
        for k in NUM + ['G3']:
            df[k] = pd.to_numeric(df[k], errors='raise')
            lo, hi = {'studytime': (1, 4), 'failures': (0, 3), 'absences': (0, 93)}.get(k, (0, 20))
            if not df[k].dropna().between(lo, hi).all():
                raise ValueError(k + ' outside valid range')
        for k in CAT:
            if not df[k].dropna().isin(['yes', 'no']).all():
                raise ValueError(k + ' must be yes/no')
        mapping = {k: k for k in FEATURES + ['G3']}
        source_schema = 'UCI Student Performance schema'
    else:
        # Kaggle & custom education dataset mapper (leakage-free)
        out = pd.DataFrame(index=raw.index)
        g3_col = pick('g3', 'final_grade', 'final_score', 'exam_score', 'math_score', 'final_exam', 'score', 'grade', 'total_score')
        if not g3_col:
            raise ValueError(
                'Required target column not found (e.g., G3, final_grade, exam_score, math score, or grade) '
                'along with prior score columns (e.g., G1/G2, reading score/writing score, or previous_scores).'
            )
        out['G3'], g3_scaled = _scale_grade(raw[g3_col], strict_uci=False)
        mapping['G3'] = f'{g3_col} (÷5 from 0–100)' if g3_scaled else g3_col

        g1_col = pick('g1', 'term1', 'period_1', 'midterm_1', 'reading_score', 'previous_scores', 'prev_score', 'quiz_avg', 'internal_1')
        g2_col = pick('g2', 'term2', 'period_2', 'midterm_2', 'writing_score', 'internal_score', 'recent_score', 'internal_2', 'previous_scores')
        if not g1_col and not g2_col:
            raise ValueError(
                'At least one prior assessment score column is required (e.g., G1, G2, reading score, writing score, or Previous_Scores) '
                'to avoid target leakage.'
            )
        if g1_col:
            out['G1'], s1 = _scale_grade(raw[g1_col], strict_uci=False)
            mapping['G1'] = f'{g1_col} (÷5)' if s1 else g1_col
        if g2_col:
            out['G2'], s2 = _scale_grade(raw[g2_col], strict_uci=False)
            mapping['G2'] = f'{g2_col} (÷5)' if s2 else g2_col
        if not g1_col:
            out['G1'] = out['G2']
            mapping['G1'] = f'{g2_col} (mirrored)'
        if not g2_col:
            out['G2'] = out['G1']
            mapping['G2'] = f'{g1_col} (mirrored)'

        st_col = pick('studytime', 'study_time', 'study_hours', 'hours_studied', 'weekly_study_hours', 'study_hours_per_week', 'test_preparation_course')
        if st_col:
            if _norm_key(st_col) == 'test_preparation_course':
                out['studytime'] = raw[st_col].astype(str).str.strip().str.lower().map(lambda x: 3.0 if x == 'completed' else 2.0)
                mapping['studytime'] = f'{st_col} (completed→3, none→2)'
            else:
                st_n = pd.to_numeric(raw[st_col], errors='coerce')
                if st_n.dropna().max() > 4.5:
                    out['studytime'] = pd.cut(st_n.fillna(st_n.median()), bins=[-1, 2, 5, 10, 1000], labels=[1, 2, 3, 4]).astype(float)
                    mapping['studytime'] = f'{st_col} (binned 1–4)'
                else:
                    out['studytime'] = st_n.clip(1, 4)
                    mapping['studytime'] = st_col
        else:
            out['studytime'] = 2.0
            mapping['studytime'] = 'default (2)'

        fl_col = pick('failures', 'past_failures', 'backlogs', 'failed_classes')
        if fl_col:
            out['failures'] = pd.to_numeric(raw[fl_col], errors='coerce').clip(0, 3)
            mapping['failures'] = fl_col
        else:
            out['failures'] = 0.0
            mapping['failures'] = 'default (0)'

        ab_col = pick('absences', 'missed_classes', 'days_absent')
        att_col = pick('attendance', 'attendance_pct', 'attendance_rate')
        if ab_col:
            out['absences'] = pd.to_numeric(raw[ab_col], errors='coerce').clip(0, 93)
            mapping['absences'] = ab_col
        elif att_col:
            att_n = pd.to_numeric(raw[att_col], errors='coerce').clip(0, 100)
            out['absences'] = ((100.0 - att_n) * 0.35).round(1).clip(0, 93)
            mapping['absences'] = f'{att_col} (derived)'
        else:
            out['absences'] = 4.0
            mapping['absences'] = 'default (4)'

        hi_col = pick('higher', 'higher_ed', 'motivation_level')
        if hi_col:
            out['higher'] = _map_yes_no(raw[hi_col], 'yes')
            mapping['higher'] = hi_col
        else:
            out['higher'] = 'yes'
            mapping['higher'] = 'default (yes)'

        net_col = pick('internet', 'internet_access')
        if net_col:
            out['internet'] = _map_yes_no(raw[net_col], 'yes')
            mapping['internet'] = net_col
        else:
            out['internet'] = 'yes'
            mapping['internet'] = 'default (yes)'

        df = out[FEATURES + ['G3']].copy()
        for k in NUM + ['G3']:
            lo, hi = {'studytime': (1, 4), 'failures': (0, 3), 'absences': (0, 93)}.get(k, (0, 20))
            if not df[k].dropna().between(lo, hi).all():
                raise ValueError(k + ' outside valid range after mapping')
        source_schema = 'Kaggle / Custom Education CSV (auto-mapped)'

    df = df.dropna(subset=['G3']).reset_index(drop=True)
    if len(df) < 80 or min((df.G3 < 10).value_counts().reindex([True, False], fill_value=0)) < 12:
        raise ValueError('Need 80+ labelled records and 12+ in each risk class (G3 < 10 vs G3 >= 10)')
    meta = {
        'source_schema': source_schema,
        'raw_rows': int(len(raw)),
        'raw_columns': int(raw.shape[1]),
        'clean_rows': int(len(df)),
        'column_mapping': mapping,
    }
    return df, meta


def read_data(path):
    """Load and validate a UCI or Kaggle education CSV into the canonical DataFrame."""
    df, _ = read_data_with_meta(path)
    return df
