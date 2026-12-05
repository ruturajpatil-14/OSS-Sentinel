import argparse
import hashlib
import json
import os
import time
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd
from mlflow import MlflowClient
from pyspark.sql import Window
from pyspark.sql import functions as f
from sklearn.ensemble import IsolationForest
from sklearn.impute import SimpleImputer
from sklearn.metrics import average_precision_score, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.pipeline import make_pipeline
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.database import engine
from backend.app.models import ModelRun, Package
from backend.app.risk import score_package
from data_platform.lake import spark_session

FEATURES = [
    "releases30",
    "releases_prior90",
    "days_since_release",
    "dependency_count",
    "unpacked_size",
    "commits30",
    "contributors30",
]
MODEL = "sentinel-isolation-forest"
SEED = 27


def setup_tracking() -> None:
    uri = os.getenv("MLFLOW_TRACKING_URI")
    if not uri:
        state = Path(".state")
        state.mkdir(exist_ok=True)
        uri = f"sqlite:///{state.resolve() / 'mlflow.db'}"
        mlflow.set_tracking_uri(uri)
        mlflow.set_experiment("oss-sentinel")
    else:
        mlflow.set_tracking_uri(uri)
        mlflow.set_experiment(os.getenv("MLFLOW_EXPERIMENT", "oss-sentinel"))


def feature_frame(spark, lake: str, mode: str, max_rows: int, *, history: bool = False, cutoff=None):
    location = lake.rstrip("/") + "/gold/package_features"
    from delta.tables import DeltaTable

    version = DeltaTable.forPath(spark, location).history(1).select("version").first()["version"]
    rows = (
        spark.read.format("delta").option("versionAsOf", version).load(location).where(f.col("mode") == mode)
    )
    if cutoff is not None:
        rows = rows.where(f.col("cutoff") == f.lit(cutoff))
    elif not history:
        order = Window.partitionBy("purl").orderBy(f.col("cutoff").desc())
        rows = rows.withColumn("row", f.row_number().over(order)).where("row = 1")
    sample = (
        rows.select("purl", "version", "cutoff", "observed_at", *FEATURES)
        .orderBy("purl", "cutoff")
        .limit(max_rows + 1)
        .toPandas()
    )
    if len(sample) > max_rows:
        raise ValueError(f"Feature collection exceeds the configured {max_rows} row limit")
    return sample, int(version)


def load_features(lake: str, mode: str, max_rows: int, *, history: bool = False) -> tuple[pd.DataFrame, int]:
    spark = spark_session()
    try:
        return feature_frame(spark, lake, mode, max_rows, history=history)
    finally:
        spark.stop()


def features(rows: pd.DataFrame) -> pd.DataFrame:
    if not set(FEATURES).issubset(rows):
        raise ValueError("Incompatible Gold feature schema")
    return rows[FEATURES].astype("float64").replace([np.inf, -np.inf], np.nan)


def persistence(run_id: str, name: str, status: str, metrics: dict) -> None:
    with Session(engine()) as db, db.begin():
        db.merge(ModelRun(id=run_id, name=name, status=status, metrics=metrics))


def train(rows: pd.DataFrame, delta_version: int, mode: str) -> dict:
    x = features(rows)
    available = x.notna().sum(axis=1) >= 2
    x = x.loc[available].reset_index(drop=True)
    if len(x) < 8:
        raise ValueError("At least eight packages with two observed features are required")
    rng = np.random.default_rng(SEED)
    indices = rng.permutation(len(x))
    holdout_count = max(2, int(len(x) * 0.2))
    fit, holdout = x.iloc[indices[holdout_count:]], x.iloc[indices[:holdout_count]]
    model = make_pipeline(
        SimpleImputer(strategy="median", keep_empty_features=True),
        IsolationForest(n_estimators=200, contamination="auto", random_state=SEED, n_jobs=1),
    )
    model.fit(fit)
    started = time.perf_counter()
    holdout_scores = -model.decision_function(holdout)
    inference_ms = 1000 * (time.perf_counter() - started)
    fit_scores = -model.decision_function(fit)
    quantiles = [float(x) for x in np.quantile(fit_scores, [0.5, 0.95])]
    medians = np.nan_to_num(np.asarray(fit.median(), dtype=float), nan=0).tolist()
    metrics = {
        "training_rows": len(fit),
        "holdout_rows": len(holdout),
        "holdout_score_min": float(np.min(holdout_scores)),
        "holdout_score_max": float(np.max(holdout_scores)),
        "holdout_inference_ms": round(inference_ms, 3),
    }
    with mlflow.start_run(run_name="isolation-forest") as run:
        mlflow.log_params(
            {
                "seed": SEED,
                "delta_version": delta_version,
                "mode": mode,
                "estimator_count": 200,
                "features": ",".join(FEATURES),
            }
        )
        mlflow.set_tags(
            {
                "classification_metrics": "unavailable_without_labels",
                "validation_split": "package_holdout_no_labels",
            }
        )
        mlflow.log_metrics(metrics)
        mlflow.log_dict(
            {
                "quantiles": quantiles,
                "medians": medians,
                "features": FEATURES,
                "mode": mode,
                "delta_version": delta_version,
            },
            "calibration.json",
        )
        uri = mlflow.sklearn.log_model(
            model,
            name="isolation_forest",
            serialization_format="skops",
            skops_trusted_types=["numpy.dtype", "sklearn.tree._tree.Tree"],
            input_example=fit.head(1).fillna(0),
            registered_model_name=MODEL,
        ).model_uri
        run_id = run.info.run_id
    persistence(run_id, "Isolation Forest", "completed", metrics)
    return {"run_id": run_id, "model_uri": uri, "metrics": metrics, "classification_metrics": "unavailable"}


def score(rows: pd.DataFrame, model_name: str, selector: str, mode: str) -> dict:
    client = MlflowClient()
    registered = (
        client.get_model_version(model_name, selector)
        if selector.isdecimal()
        else client.get_model_version_by_alias(model_name, selector)
    )
    run_id = registered.run_id
    if not run_id:
        raise ValueError("Registered model has no training run")
    config = mlflow.artifacts.load_dict(f"runs:/{run_id}/calibration.json")
    if config["features"] != FEATURES or config["mode"] != mode:
        raise ValueError("Model feature schema or data mode does not match scoring data")
    model = mlflow.sklearn.load_model(f"models:/{model_name}/{registered.version}")
    checked = features(rows)
    raw = -model.decision_function(checked)
    lower, upper = config["quantiles"]
    scaled = np.clip((raw - lower) / max(upper - lower, 0.001), 0, 1)
    verified = 0
    with Session(engine()) as db, db.begin():
        for index, row in rows.iterrows():
            package = db.scalar(select(Package).where(Package.purl == row["purl"], Package.mode == mode))
            if not package or package.version != row["version"]:
                continue
            point = checked.iloc[index].to_numpy()
            deviations = []
            base = float(raw[index])
            for i, value in enumerate(point):
                if np.isfinite(value):
                    altered = checked.iloc[[index]].copy()
                    altered.iloc[0, i] = config["medians"][i]
                    difference = base + float(model.decision_function(altered)[0])
                    if difference > 0.0001:
                        deviations.append((difference, FEATURES[i], float(value), config["medians"][i]))
            attribution = (
                [
                    {"feature": key, "description": f"Observed {observed:g}. Training median {median:g}."}
                    for _, key, observed, median in sorted(deviations, reverse=True)[:3]
                ]
                if scaled[index]
                else []
            )
            score_package(
                db, package, float(scaled[index]), attribution, f"{model_name}:{registered.version}"
            )
            verified += 1
    return {"packages_scored": verified, "model_version": registered.version, "run_id": run_id}


def supervised(rows: pd.DataFrame, labels: Path, *, mode: str = "public") -> dict:
    labels_data = pd.read_json(labels, lines=True, convert_dates=False)
    required = {"purl", "version", "label", "verified", "source", "known_at"}
    if not required.issubset(labels_data):
        raise ValueError("Label records are missing required fields")
    allowed = {"confirmed_malicious": 1, "verified_benign": 0}
    valid = labels_data.loc[
        labels_data["verified"].map(lambda value: value is True)
        & labels_data["label"].isin(allowed)
        & labels_data["source"].str.startswith("https://", na=False)
    ].copy()  # noqa: E712
    valid["known_at"] = pd.to_datetime(valid["known_at"], utc=True, errors="coerce")
    valid = valid.dropna(subset=["known_at"])
    if valid.duplicated(["purl", "version"], keep=False).any():
        raise ValueError("Labels must contain one verified record per PURL and version")
    merged = rows.merge(valid, on=["purl", "version"])
    merged["cutoff"] = pd.to_datetime(merged["cutoff"], utc=True)
    merged = (
        merged.loc[merged["cutoff"] < merged["known_at"]]
        .sort_values("cutoff")
        .drop_duplicates(["purl", "version"], keep="last")
    )
    if len(merged) < 40:
        return {
            "status": "unavailable",
            "reason": "At least 40 matched, verified pre-label observations are required.",
        }
    split = merged["cutoff"].quantile(0.75)
    validate = merged[merged["cutoff"] >= split]
    learn = merged[
        (merged["cutoff"] < split) & (merged["known_at"] < split) & ~merged["purl"].isin(validate["purl"])
    ]
    y_fit, y_test = learn["label"].map(allowed), validate["label"].map(allowed)
    if any(y.value_counts().reindex([0, 1], fill_value=0).min() < 5 for y in (y_fit, y_test)):
        return {
            "status": "unavailable",
            "reason": "Temporal and package separation leaves fewer than five samples per class.",
        }

    import xgboost as xgb

    model = xgb.XGBClassifier(
        n_estimators=120,
        max_depth=3,
        learning_rate=0.05,
        random_state=SEED,
        n_jobs=1,
        scale_pos_weight=float((y_fit == 0).sum() / (y_fit == 1).sum()),
    )
    x_train, x_test = features(learn), features(validate)
    model.fit(x_train, y_fit)
    probabilities = model.predict_proba(x_test)[:, 1]
    predictions = probabilities >= 0.5
    baseline = (
        validate["heuristic_flag"]
        if "heuristic_flag" in validate
        else (
            (validate["releases30"] >= 4)
            & (validate["releases_prior90"] >= 3)
            & (validate["releases30"] >= validate["releases_prior90"])
        )
    ).fillna(False)
    metrics = {
        "precision": precision_score(y_test, predictions, zero_division=0),
        "recall": recall_score(y_test, predictions),
        "f1": f1_score(y_test, predictions, zero_division=0),
        "pr_auc": average_precision_score(y_test, probabilities),
        "roc_auc": roc_auc_score(y_test, probabilities),
        "heuristic_f1": f1_score(y_test, baseline, zero_division=0),
    }
    contributions = model.get_booster().predict(xgb.DMatrix(x_test), pred_contribs=True)[:, :-1]
    with mlflow.start_run(run_name="xgboost-temporal") as run:
        mlflow.log_params(
            {
                "mode": mode,
                "train_count": len(learn),
                "held_out_count": len(validate),
                "split": str(split),
                "labels_sha256": hashlib.sha256(labels.read_bytes()).hexdigest(),
            }
        )
        mlflow.log_metrics(metrics)
        mlflow.log_dict(
            dict(zip(FEATURES, np.abs(contributions).mean(axis=0).tolist(), strict=True)),
            "tree_shap_mean_absolute.json",
        )
        mlflow.xgboost.log_model(
            model,
            name="xgboost",
            input_example=x_train.head(1).fillna(0),
            registered_model_name="sentinel-xgboost" if mode == "public" else f"sentinel-xgboost-{mode}",
        )
        run_id = run.info.run_id
    persistence(run_id, "XGBoost" if mode == "public" else f"XGBoost ({mode})", "completed", metrics)
    return {"run_id": run_id, "metrics": metrics, "status": "completed"}


def promote(version: str, alias: str) -> dict:
    client = MlflowClient()
    candidate = client.get_model_version(MODEL, version)
    if not candidate.run_id or candidate.status != "READY":
        raise ValueError("Candidate model is not ready")
    run = client.get_run(candidate.run_id)
    if run.info.status != "FINISHED" or run.data.metrics.get("holdout_rows", 0) < 2:
        raise ValueError("Candidate failed the minimum evaluation gate")
    if alias == "champion" and run.data.params.get("mode") != "public":
        raise ValueError("Only a model trained on public data can become champion")
    client.set_registered_model_alias(MODEL, alias, version)
    return {"alias": alias, "version": version, "run_id": candidate.run_id}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["train", "score", "supervised", "promote"])
    parser.add_argument("--lake", default=os.getenv("SENTINEL_LAKE", ".state/lake"))
    parser.add_argument("--mode", choices=["public", "fixture", "replay"], default="public")
    parser.add_argument("--max-rows", type=int, default=50000)
    parser.add_argument("--version", default="champion")
    parser.add_argument("--alias", choices=["champion", "candidate", "demo"], default="candidate")
    parser.add_argument("--labels", type=Path)
    args = parser.parse_args()
    setup_tracking()
    if args.action == "promote":
        result = promote(args.version, args.alias)
    elif args.action == "supervised" and not args.labels:
        result = {"status": "unavailable", "reason": "No verified label dataset was provided."}
    else:
        rows, version = load_features(
            args.lake, args.mode, args.max_rows, history=args.action == "supervised"
        )
        if args.action == "train":
            result = train(rows, version, args.mode)
        elif args.action == "score":
            result = score(rows, MODEL, args.version, args.mode)
        else:
            result = supervised(rows, args.labels, mode=args.mode)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
