# Databricks notebook source
import json
import re

import mlflow
import numpy as np
from pyspark.sql import functions as F
from sklearn.ensemble import IsolationForest

dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("schema", "oss_sentinel")
catalog = dbutils.widgets.get("catalog")
schema = dbutils.widgets.get("schema")
if not all(re.fullmatch(r"[a-z][a-z0-9_]{0,62}", item) for item in (catalog, schema)):
    raise ValueError("Use existing lowercase Unity Catalog identifiers")

namespace = f"`{catalog}`.`{schema}`"
volume = f"/Volumes/{catalog}/{schema}/sentinel"
mode = "validation" if schema == "oss_sentinel_validation" else "live"
columns = ["recent_commit_sample", "advisory_count", "dependency_declarations"]
frame = (
    spark.table(f"{namespace}.gold_package_activity_features")
    .where(
        (F.col("processing_mode") == mode) & (F.col("osv_status") == "ok") & (F.col("github_status") == "ok")
    )
    .orderBy("observed_at", "purl")
    .limit(501)
    .toPandas()
)
if len(frame) > 500:
    raise ValueError("Select a bounded training window before training")
dates = list(frame["observed_at"].drop_duplicates().sort_values())
if len(dates) < 4:
    raise ValueError("Collect at least four distinct observation times for temporal evaluation")
split = dates[max(1, int(len(dates) * 0.75))]
train = frame[frame["observed_at"] < split]
holdout = frame[frame["observed_at"] >= split].copy()
if len(train) < 8 or len(holdout) < 2 or len(train[columns].drop_duplicates()) < 2:
    raise ValueError("Insufficient training variation or holdout samples")

model = IsolationForest(n_estimators=100, random_state=42, n_jobs=1).fit(train[columns])
training = -model.decision_function(train[columns])
raw = -model.decision_function(holdout[columns])
low, high = np.quantile(training, [0.10, 0.90])
holdout["anomaly"] = np.clip((raw - low) / max(high - low, 0.001), 0, 1)
with mlflow.start_run(run_name="cloud-v1-isolation-forest") as run:
    mlflow.log_params(
        {"feature_version": "cloud-v1", "processing_mode": mode, "split_utc": str(split), "seed": 42}
    )
    mlflow.log_metrics(
        {"train_rows": len(train), "holdout_rows": len(holdout), "holdout_median": float(np.median(raw))}
    )
    mlflow.sklearn.log_model(model, name="isolation_forest", input_example=train[columns].head(2))
    mlflow.log_dict({"features": columns, "quantiles": [float(low), float(high)]}, "normalization.json")
    run_id = run.info.run_id

scored = holdout[["purl", "version", "correlation_id", "anomaly"]].to_dict(orient="records")
events = (
    spark.table(f"{namespace}.silver_events")
    .where(F.col("processing_mode") == mode)
    .where(F.col("correlation_id").isin(sorted({row["correlation_id"] for row in scored})))
    .limit(513)
    .collect()
)
if len(events) > 512:
    raise ValueError("Export exceeds the bounded event count")
body = json.dumps(
    {
        "schema_version": 1,
        "feature_version": "cloud-v1",
        "processing_mode": mode,
        "mlflow_run_id": run_id,
        "scores": scored,
        "events": [event.asDict(recursive=True) for event in events],
    },
    ensure_ascii=True,
    allow_nan=False,
    separators=(",", ":"),
)
if len(body.encode()) > 8 * 1024 * 1024:
    raise ValueError("Export exceeds the serving release limit")
dbutils.fs.put(f"{volume}/exports/{run_id}.json", body, False)
dbutils.notebook.exit(
    json.dumps(
        {
            "run_id": run_id,
            "processing_mode": mode,
            "holdout_rows": len(holdout),
            "exported_events": len(events),
        }
    )
)
