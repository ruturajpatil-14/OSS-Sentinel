# Isolation Forest and risk policy

Isolation Forest ranks behavioral deviations using recent and prior release counts, days since release, declared dependency count, unpacked size, and observed 30-day commit and contributor counts. The training path requires at least eight rows with sufficient observations and a seeded package holdout. Median imputation uses only training rows. Known advisory count is evaluated by the deterministic vulnerability dimension.

The serving score uses transparent rules, bounded anomaly influence, and separately reported coverage. Empty or unavailable advisory responses retain separate states. Feature attributions compare how replacing an observed feature with the training median changes the model output. The score is an investigation priority from 0 to 100.

Local run `ac2ab6d96a9b4d1b8fcc2f8afaaf7761` trained on 17 packages, held out four, and successfully scored 21 packages from registered model version 1. Holdout raw scores ranged from −0.1380 to 0.0161 with approximately 3.9 ms batch inference. This was an unlabeled smoke test. Precision, recall, comparative detection performance and early-detection lead time were unavailable.

The XGBoost path requires verified positive and negative labels with observation and label times, source provenance, temporal isolation, and adequate per-class support across train and held-out partitions. It reports classification metrics, the heuristic baseline and Tree SHAP summaries when training runs. Unlabeled packages and packages with known vulnerabilities are excluded as negative training data.

Train with `make train`. Inspect and approve a candidate before changing the alias. To roll back, reassign the alias to a previously approved version after confirming model and feature compatibility. Treat the model registry as a trusted deployment boundary.
