"""Train Decision Tree, Random Forest, XGBoost (reg + clf), K-Means, PCA, and EDA artifacts."""
from pathlib import Path
import json
import os
import numpy as np
import joblib
from sklearn.pipeline import Pipeline
from sklearn.model_selection import train_test_split, GridSearchCV, StratifiedKFold
from sklearn.ensemble import RandomForestRegressor, RandomForestClassifier
from sklearn.tree import DecisionTreeRegressor, DecisionTreeClassifier, export_text
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.metrics import (
    mean_absolute_error, mean_squared_error, r2_score,
    accuracy_score, precision_score, recall_score, f1_score,
    roc_auc_score, confusion_matrix, silhouette_score,
)
from xgboost import XGBRegressor, XGBClassifier

try:
    from .preprocessing import FEATURES, NUM, CAT, preprocess, read_data_with_meta
    from .eda import compute_eda
except ImportError:
    from preprocessing import FEATURES, NUM, CAT, preprocess, read_data_with_meta
    from eda import compute_eda

ROOT = Path(__file__).resolve().parent

CLUSTER_TIERS = {
    2: ['On-Track Performers', 'Needs Support'],
    3: ['High Achievers', 'Steady Builders', 'Needs Support'],
    4: ['High Achievers', 'Steady Builders', 'Developing Learners', 'High-Risk Support'],
    5: ['High Achievers', 'Consistent Performers', 'Steady Builders', 'Needs Attention', 'High-Risk Support'],
}


def _build_cluster_profiles(trainx, labels, k):
    stats = []
    for i in range(k):
        mask = np.where(labels == i)[0]
        sub = trainx.iloc[mask]
        stats.append({
            'id': i,
            'count': int(len(mask)),
            'mean_G2': float(sub['G2'].mean()),
            'mean_absences': round(float(sub['absences'].mean()), 1),
            'mean_studytime': round(float(sub['studytime'].mean()), 2),
        })
    order = sorted(stats, key=lambda x: (-x['mean_G2'], x['mean_absences']))
    names = CLUSTER_TIERS.get(k, [f'Profile {i + 1}' for i in range(k)])
    label_by_id = {item['id']: names[rank] for rank, item in enumerate(order)}
    for item in stats:
        item['label'] = label_by_id[item['id']]
    return stats


def train(subject, path=None, out=None, progress=lambda x: None):
    out = Path(out or ROOT / 'artifacts' / subject)
    out.mkdir(parents=True, exist_ok=True)
    df, meta = read_data_with_meta(path or ROOT / 'data' / ('student-' + subject + '.csv'))
    eda = compute_eda(df, meta)
    X = df[FEATURES]
    y = df.G3
    z = (y < 10).astype(int)
    a, b = train_test_split(np.arange(len(df)), test_size=.2, random_state=42, stratify=z)
    trainx, testx = X.iloc[a], X.iloc[b]
    prep = preprocess().fit(trainx)
    V = prep.transform(trainx)

    report = dict(
        rows=len(df),
        train=len(a),
        test=len(b),
        features=FEATURES,
        source_schema=meta['source_schema'],
        column_mapping=meta['column_mapping'],
        eda=eda,
        models={},
        baseline_mae=float(mean_absolute_error(y.iloc[b], testx.G2.fillna(trainx.G2.median()))),
    )

    names = [
        (
            'Decision Tree',
            DecisionTreeRegressor(random_state=42, min_samples_leaf=4),
            DecisionTreeClassifier(random_state=42, min_samples_leaf=4),
            {'max_depth': [3, 5, 6]},
        ),
        (
            'Random Forest',
            RandomForestRegressor(n_estimators=100, random_state=42, n_jobs=1, min_samples_leaf=3),
            RandomForestClassifier(n_estimators=100, random_state=42, n_jobs=1, min_samples_leaf=3),
            {'max_depth': [4, 6, 8]},
        ),
        (
            'XGBoost',
            XGBRegressor(n_estimators=75, learning_rate=.06, n_jobs=1, random_state=42),
            XGBClassifier(n_estimators=75, learning_rate=.06, n_jobs=1, random_state=42),
            {'max_depth': [2, 3, 4]},
        ),
    ]

    models = {}
    for i, (name, reg, clf, grid) in enumerate(names):
        progress(10 + i * 25)
        grid = {'model__' + k: v for k, v in grid.items()}
        r = GridSearchCV(
            Pipeline([('prep', preprocess()), ('model', reg)]),
            grid, cv=3, scoring='neg_mean_absolute_error', n_jobs=1,
        ).fit(trainx, y.iloc[a])
        c = GridSearchCV(
            Pipeline([('prep', preprocess()), ('model', clf)]),
            grid, cv=StratifiedKFold(3, shuffle=True, random_state=42), scoring='f1', n_jobs=1,
        ).fit(trainx, z.iloc[a])
        s = r.predict(testx).clip(0, 20)
        p = c.predict_proba(testx)[:, 1]
        q = p >= .5
        report['models'][name] = dict(
            MAE=float(mean_absolute_error(y.iloc[b], s)),
            RMSE=float(np.sqrt(mean_squared_error(y.iloc[b], s))),
            R2=float(r2_score(y.iloc[b], s)),
            accuracy=float(accuracy_score(z.iloc[b], q)),
            precision=float(precision_score(z.iloc[b], q, zero_division=0)),
            recall=float(recall_score(z.iloc[b], q, zero_division=0)),
            F1=float(f1_score(z.iloc[b], q)),
            AUC=float(roc_auc_score(z.iloc[b], p)),
            matrix=confusion_matrix(z.iloc[b], q, labels=[0, 1]).tolist(),
            cv_MAE=float(-r.best_score_),
            cv_F1=float(c.best_score_),
            points=[dict(actual=float(t), predicted=float(v)) for t, v in zip(y.iloc[b], s)],
            params=r.best_params_,
            clf_params=c.best_params_,
        )
        models[name] = (r.best_estimator_, c.best_estimator_)

    progress(87)
    curve = []
    for k in range(2, 6):
        m = KMeans(n_clusters=k, n_init=10, random_state=42).fit(V)
        curve.append(dict(k=k, inertia=float(m.inertia_), silhouette=float(silhouette_score(V, m.labels_))))
    k = max(curve, key=lambda x: x['silhouette'])['k']
    km = KMeans(n_clusters=k, n_init=10, random_state=42).fit(V)
    pca = PCA(n_components=2).fit(V)
    coords = pca.transform(V)
    profiles = _build_cluster_profiles(trainx, km.labels_, k)

    forest = models['Random Forest'][0]
    report.update(
        curve=curve,
        clusters=profiles,
        scatter=[dict(x=float(x), y=float(y), cluster=int(c)) for (x, y), c in zip(coords, km.labels_)],
        rules=export_text(
            models['Decision Tree'][0].named_steps['model'],
            feature_names=list(models['Decision Tree'][0].named_steps['prep'].get_feature_names_out()),
        ),
        importance=dict(zip(
            forest.named_steps['prep'].get_feature_names_out(),
            map(float, forest.named_steps['model'].feature_importances_),
        )),
    )
    default = {k: float(trainx[k].median()) for k in NUM}
    default.update({k: str(trainx[k].mode().iloc[0]) for k in CAT})
    bundle = dict(models=models, prep=prep, km=km, pca=pca, default=default, report=report)
    joblib.dump(bundle, out / 'bundle.tmp')
    os.replace(out / 'bundle.tmp', out / 'bundle.joblib')
    (out / 'model_metrics.json').write_text(json.dumps(report, indent=2))
    for name, (r, c) in models.items():
        joblib.dump(r, out / (name.lower().replace(' ', '_') + '_reg.joblib'))
        joblib.dump(c, out / (name.lower().replace(' ', '_') + '_clf.joblib'))
    for name, obj in [('kmeans', km), ('pca', pca), ('preprocessor', prep)]:
        joblib.dump(obj, out / (name + '.joblib'))
    for name, key in [('feature_importance', 'importance'), ('cluster_profiles', 'clusters')]:
        (out / (name + '.json')).write_text(json.dumps(report[key], indent=2))
    progress(100)
    return report


if __name__ == '__main__':
    for s in ('mat', 'por'):
        r = train(s, progress=lambda p: print(s, p, flush=True))
        print(s, {k: {t: round(v[t], 3) for t in ('MAE', 'F1', 'accuracy')} for k, v in r['models'].items()}, flush=True)
