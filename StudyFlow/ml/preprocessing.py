import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import OneHotEncoder, StandardScaler
NUM=['G1','G2','studytime','failures','absences']
CAT=['higher','internet']
FEATURES=NUM+CAT
def preprocess():
    return ColumnTransformer([('numeric',Pipeline([('impute',SimpleImputer(strategy='median')),('scale',StandardScaler())]),NUM),('category',Pipeline([('impute',SimpleImputer(strategy='most_frequent')),('encode',OneHotEncoder(handle_unknown='ignore',sparse_output=False))]),CAT)])
def read_data(path):
    df=pd.read_csv(path,sep=None,engine='python')
    df=df.rename(columns={'term1':'G1','term2':'G2','final_grade':'G3','study_time':'studytime','past_failures':'failures'})
    if not set(FEATURES+['G3'])<=set(df):raise ValueError('Required: '+', '.join(FEATURES+['G3']))
    df=df[FEATURES+['G3']].copy()
    for k in NUM+['G3']:
        df[k]=pd.to_numeric(df[k],errors='raise')
        lo,hi={'studytime':(1,4),'failures':(0,3),'absences':(0,93)}.get(k,(0,20))
        if not df[k].dropna().between(lo,hi).all():raise ValueError(k+' outside valid range')
    for k in CAT:
        if not df[k].dropna().isin(['yes','no']).all():raise ValueError(k+' must be yes/no')
    df=df.dropna(subset=['G3'])
    if len(df)<80 or min((df.G3<10).value_counts().reindex([True,False],fill_value=0))<12:raise ValueError('Need 80+ labelled records and 12+ in each risk class')
    return df
