"""UCI Student Performance Dataset Loader & Custom/Kaggle CSV Mapper."""
import io
import os
import zipfile
import logging
import requests
import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

DATA_DIR = os.path.dirname(os.path.abspath(__file__))
UCI_MAT_PATH = os.path.join(DATA_DIR, "student-mat.csv")
UCI_POR_PATH = os.path.join(DATA_DIR, "student-por.csv")

UCI_ZIP_URLS = [
    "https://archive.ics.uci.edu/static/public/320/student+performance.zip",
    "https://archive.ics.uci.edu/ml/machine-learning-databases/00320/student.zip",
]

REQUIRED_NUM_COLS = [
    "G1", "G2", "studytime", "failures", "absences",
    "age", "Medu", "Fedu", "goout", "health",
]
REQUIRED_CAT_COLS = [
    "higher", "internet", "schoolsup", "famsup", "activities", "sex",
]
TARGET_COL = "G3"


def download_uci_dataset(force: bool = False) -> dict:
    """Download and extract student-mat.csv and student-por.csv from UCI."""
    os.makedirs(DATA_DIR, exist_ok=True)
    if not force and os.path.exists(UCI_MAT_PATH) and os.path.exists(UCI_POR_PATH):
        return {
            "source": "local_cache",
            "mat_path": UCI_MAT_PATH,
            "por_path": UCI_POR_PATH,
        }

    last_err = None
    for url in UCI_ZIP_URLS:
        try:
            resp = requests.get(url, timeout=25)
            resp.raise_for_status()
            buf = io.BytesIO(resp.content)
            with zipfile.ZipFile(buf) as zf:
                names = zf.namelist()
                # Some UCI zips nest student.zip inside the outer zip
                inner_zips = [n for n in names if n.endswith(".zip")]
                if inner_zips and not any("student-mat.csv" in n for n in names):
                    with zf.open(inner_zips[0]) as izf_bytes:
                        with zipfile.ZipFile(io.BytesIO(izf_bytes.read())) as inner_zf:
                            _extract_csvs(inner_zf)
                else:
                    _extract_csvs(zf)
            if os.path.exists(UCI_MAT_PATH):
                return {
                    "source": url,
                    "mat_path": UCI_MAT_PATH,
                    "por_path": UCI_POR_PATH if os.path.exists(UCI_POR_PATH) else None,
                }
        except Exception as exc:
            last_err = exc
            logger.warning("Failed downloading UCI dataset from %s: %s", url, exc)

    raise RuntimeError(f"Could not download UCI Student Performance dataset: {last_err}")


def _extract_csvs(zf: zipfile.ZipFile) -> None:
    for name in zf.namelist():
        base = os.path.basename(name)
        if base in ("student-mat.csv", "student-por.csv"):
            target = os.path.join(DATA_DIR, base)
            with zf.open(name) as src, open(target, "wb") as dst:
                dst.write(src.read())


def detect_separator(file_path_or_buffer) -> str:
    """Detect whether a CSV uses ';' or ',' as delimiter."""
    if isinstance(file_path_or_buffer, (str, os.PathLike)):
        with open(file_path_or_buffer, "r", encoding="utf-8", errors="ignore") as f:
            sample = f.readline()
    else:
        pos = file_path_or_buffer.tell()
        sample = file_path_or_buffer.readline()
        if isinstance(sample, bytes):
            sample = sample.decode("utf-8", errors="ignore")
        file_path_or_buffer.seek(pos)
    return ";" if sample.count(";") > sample.count(",") else ","


def map_custom_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """Map UCI, Kaggle, or custom student CSV columns into the canonical ML schema."""
    df = df.copy()
    col_map = {c.strip().lower().replace(" ", "_"): c for c in df.columns}

    def pick(*aliases):
        for a in aliases:
            if a in col_map:
                return df[col_map[a]]
        return None

    out = pd.DataFrame(index=df.index)

    # Target grade G3 (auto-scale 0-100 to 0-20 if needed)
    g3 = pick("g3", "final_grade", "final_score", "math_score", "score", "exam_score", "grade", "total_score")
    if g3 is None:
        raise ValueError(
            "Dataset must contain a target score column (e.g., G3, final_score, math score, exam_score, or grade)."
        )
    g3_num = pd.to_numeric(g3, errors="coerce")
    scale_100 = g3_num.max() > 20.5
    out["G3"] = (g3_num / 5.0 if scale_100 else g3_num).clip(0, 20)

    # Prior scores G1 / G2
    g1 = pick("g1", "period_1", "midterm_1", "reading_score", "previous_scores", "prev_score", "quiz_avg")
    g2 = pick("g2", "period_2", "midterm_2", "writing_score", "internal_score", "recent_score")
    if g1 is not None:
        g1_n = pd.to_numeric(g1, errors="coerce")
        out["G1"] = (g1_n / 5.0 if g1_n.max() > 20.5 else g1_n).clip(0, 20)
    else:
        rng = np.random.default_rng(42)
        out["G1"] = (out["G3"] + rng.normal(0, 1.4, len(out))).clip(0, 20)

    if g2 is not None:
        g2_n = pd.to_numeric(g2, errors="coerce")
        out["G2"] = (g2_n / 5.0 if g2_n.max() > 20.5 else g2_n).clip(0, 20)
    else:
        out["G2"] = ((out["G1"] * 0.45 + out["G3"] * 0.55)).clip(0, 20)

    # Study time (UCI 1-4 scale)
    st = pick("studytime", "study_time", "study_hours", "hours_studied", "weekly_study_hours")
    if st is not None:
        st_n = pd.to_numeric(st, errors="coerce")
        if st_n.max() > 4.5:
            out["studytime"] = pd.cut(
                st_n.fillna(st_n.median()),
                bins=[-1, 2, 5, 10, 1000],
                labels=[1, 2, 3, 4],
            ).astype(float)
        else:
            out["studytime"] = st_n.clip(1, 4)
    else:
        out["studytime"] = 2.0

    # Failures
    fl = pick("failures", "past_failures", "backlogs", "failed_classes")
    out["failures"] = pd.to_numeric(fl, errors="coerce").clip(0, 4) if fl is not None else 0.0

    # Absences (or convert attendance_pct to absences)
    ab = pick("absences", "missed_classes", "days_absent")
    att = pick("attendance", "attendance_pct", "attendance_rate")
    if ab is not None:
        out["absences"] = pd.to_numeric(ab, errors="coerce").clip(0, 93)
    elif att is not None:
        att_n = pd.to_numeric(att, errors="coerce").clip(0, 100)
        out["absences"] = ((100.0 - att_n) * 0.35).round(1)
    else:
        out["absences"] = 4.0

    # Demographic & support features with safe defaults
    defaults_num = {"age": 17.0, "Medu": 2.5, "Fedu": 2.5, "goout": 3.0, "health": 3.5}
    for col, dval in defaults_num.items():
        s = pick(col.lower())
        out[col] = pd.to_numeric(s, errors="coerce") if s is not None else dval

    defaults_cat = {
        "higher": "yes",
        "internet": "yes",
        "schoolsup": "no",
        "famsup": "yes",
        "activities": "yes",
        "sex": "F",
    }
    for col, dval in defaults_cat.items():
        s = pick(col.lower(), "gender" if col == "sex" else col.lower())
        if s is not None:
            vals = s.astype(str).str.strip()
            if col == "sex":
                vals = vals.str.upper().map(lambda x: "M" if x.startswith("M") else "F")
            else:
                vals = vals.str.lower().map(lambda x: "yes" if x in ("yes", "1", "true", "y") else "no")
            out[col] = vals
        else:
            out[col] = dval

    out = out.dropna(subset=["G3"]).reset_index(drop=True)
    return out


def load_uci_dataframe(dataset: str = "mat") -> tuple:
    """Load UCI dataset ('mat', 'por', or 'combined') and return (df, meta)."""
    if not os.path.exists(UCI_MAT_PATH):
        download_uci_dataset()

    if dataset == "por" and os.path.exists(UCI_POR_PATH):
        sep = detect_separator(UCI_POR_PATH)
        raw = pd.read_csv(UCI_POR_PATH, sep=sep)
        label = "UCI Student Performance · Portuguese (student-por.csv)"
    elif dataset == "combined" and os.path.exists(UCI_POR_PATH):
        raw_m = pd.read_csv(UCI_MAT_PATH, sep=detect_separator(UCI_MAT_PATH))
        raw_p = pd.read_csv(UCI_POR_PATH, sep=detect_separator(UCI_POR_PATH))
        raw = pd.concat([raw_m, raw_p], ignore_index=True)
        label = "UCI Student Performance · Math + Portuguese Combined"
    else:
        sep = detect_separator(UCI_MAT_PATH)
        raw = pd.read_csv(UCI_MAT_PATH, sep=sep)
        label = "UCI Student Performance · Mathematics (student-mat.csv)"

    mapped = map_custom_dataframe(raw)
    meta = {
        "dataset_name": label,
        "dataset_key": dataset,
        "rows": int(len(mapped)),
        "raw_columns": int(raw.shape[1]),
        "selected_features": REQUIRED_NUM_COLS + REQUIRED_CAT_COLS,
    }
    return mapped, meta


def load_custom_csv(file_path_or_buffer, filename: str = "custom_dataset.csv") -> tuple:
    """Load an uploaded custom/Kaggle CSV and map it cleanly."""
    sep = detect_separator(file_path_or_buffer)
    raw = pd.read_csv(file_path_or_buffer, sep=sep)
    mapped = map_custom_dataframe(raw)
    if len(mapped) < 25:
        raise ValueError("Uploaded dataset must have at least 25 valid rows for reliable train/test evaluation.")
    meta = {
        "dataset_name": f"Custom Dataset ({filename})",
        "dataset_key": "custom",
        "rows": int(len(mapped)),
        "raw_columns": int(raw.shape[1]),
        "selected_features": REQUIRED_NUM_COLS + REQUIRED_CAT_COLS,
    }
    return mapped, meta
