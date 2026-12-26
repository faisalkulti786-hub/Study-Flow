from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_absolute_error,accuracy_score
from pathlib import Path
import numpy as np
from ml.preprocessing import read_data,FEATURES
from ml.predict import load
for sub in ('mat','por'):
    df=read_data(Path(__file__).parent/'ml/data'/('student-'+sub+'.csv'))
    y=df.G3;z=(y<10).astype(int);_,b=train_test_split(np.arange(len(df)),test_size=.2,random_state=42,stratify=z)
    bundle=load(sub)
    for name,(r,c) in bundle['models'].items():
        s=r.predict(df.iloc[b][FEATURES]).clip(0,20)
        p=c.predict_proba(df.iloc[b][FEATURES])[:,1]
        report=bundle['report']['models'][name]
        assert np.allclose(s,[v['predicted'] for v in report['points']])
        assert np.isclose(mean_absolute_error(y.iloc[b],s),report['MAE'])
        assert np.isclose(accuracy_score(z.iloc[b],p>=.5),report['accuracy'])
        print(sub,name,len(b),'held-out predictions match')
