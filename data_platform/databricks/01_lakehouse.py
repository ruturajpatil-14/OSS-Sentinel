# Databricks notebook source
import re

from pyspark.sql import functions as F

dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("schema", "oss_sentinel")
catalog = dbutils.widgets.get("catalog")
schema = dbutils.widgets.get("schema")
if not all(re.fullmatch(r"[a-z][a-z0-9_]{0,62}", item) for item in (catalog, schema)):
    raise ValueError("Use existing lowercase Unity Catalog identifiers")

namespace = f"`{catalog}`.`{schema}`"
volume = f"/Volumes/{catalog}/{schema}/sentinel"
spark.sql(f"CREATE SCHEMA IF NOT EXISTS {namespace}")
spark.sql(f"CREATE VOLUME IF NOT EXISTS {namespace}.sentinel")
dbutils.fs.mkdirs(volume + "/events")
dbutils.fs.mkdirs(volume + "/exports")
dbutils.fs.mkdirs(volume + "/probes")

# COMMAND ----------

dbutils.widgets.dropdown("bootstrap_only", "true", ["true", "false"])
if dbutils.widgets.get("bootstrap_only") == "true":
    dbutils.notebook.exit("Managed volume available at " + volume)

bronze = f"{namespace}.bronze_events"
silver = f"{namespace}.silver_events"
gold = f"{namespace}.gold_package_activity_features"
allowed_modes = "'validation'" if schema == "oss_sentinel_validation" else "'live', 'replay'"
event_schema = """
  event_id STRING, schema_version INT, source STRING, ecosystem STRING, package_name STRING,
  package_version STRING, repository_url STRING, event_type STRING, event_time STRING,
  observed_at STRING, ingested_at STRING, processing_mode STRING, correlation_id STRING,
  batch_id STRING, purl STRING, payload STRING, payload_hash STRING, source_url STRING,
  kinesis_sequence STRING, provenance STRUCT<url:STRING>
"""

(
    spark.readStream.format("cloudFiles")
    .option("cloudFiles.format", "json")
    .option("cloudFiles.maxFilesPerTrigger", 32)
    .option("cloudFiles.schemaLocation", volume + "/checkpoints/landing-schema")
    .schema(event_schema)
    .load(volume + "/events")
    .withColumn("source_file", F.col("_metadata.file_path"))
    .writeStream.option("checkpointLocation", volume + "/checkpoints/bronze-v1")
    .trigger(availableNow=True)
    .toTable(bronze)
    .awaitTermination()
)

# COMMAND ----------

spark.sql(f"""
    CREATE OR REPLACE TABLE {namespace}.silver_quarantine AS
    SELECT source_file, event_id, correlation_id FROM {bronze}
    WHERE NOT COALESCE(
        schema_version = 1 AND event_id RLIKE '^[a-f0-9]{{64}}$'
        AND sha2(payload, 256) = payload_hash
        AND processing_mode IN ({allowed_modes})
        AND try_to_timestamp(observed_at) IS NOT NULL
        AND try_to_timestamp(ingested_at) IS NOT NULL
        AND correlation_id IS NOT NULL
        AND (
          (source IN ('registry', 'github_commit', 'github_observation', 'osv', 'osv_observation')
            AND purl IS NOT NULL AND package_version IS NOT NULL)
          OR (source = 'gh_archive' AND processing_mode = 'replay'
            AND repository_url IS NOT NULL AND try_to_timestamp(event_time) IS NOT NULL)
        ),
        false)
""")
spark.sql(f"CREATE TABLE IF NOT EXISTS {silver} LIKE {bronze}")
spark.sql(f"""
    MERGE INTO {silver} AS target
    USING (
        SELECT * FROM {bronze} b
        LEFT ANTI JOIN {namespace}.silver_quarantine q
          ON b.source_file = q.source_file
        QUALIFY row_number() OVER (
            PARTITION BY b.event_id, b.correlation_id, b.processing_mode
            ORDER BY b.ingested_at, b.source_file
        ) = 1
    ) AS incoming
    ON target.event_id = incoming.event_id
      AND target.correlation_id = incoming.correlation_id
      AND target.processing_mode = incoming.processing_mode
    WHEN NOT MATCHED THEN INSERT *
""")
spark.sql(f"""
    CREATE OR REPLACE TABLE {gold} AS
    SELECT purl, package_version AS version, processing_mode, correlation_id,
      max(to_timestamp(observed_at)) AS observed_at,
      count_if(source = 'github_commit') AS recent_commit_sample,
      count_if(source = 'osv') AS advisory_count,
      max(CASE WHEN source = 'osv_observation' THEN get_json_object(payload, '$.status') END) AS osv_status,
      max(CASE WHEN source = 'github_observation' THEN get_json_object(payload, '$.status') END) AS github_status,
      max(CASE WHEN source = 'registry' THEN coalesce(
        CASE WHEN ecosystem = 'npm' THEN size(element_at(
          from_json(get_json_object(payload, '$.versions'), 'MAP<STRING,STRUCT<dependencies:MAP<STRING,STRING>>>'),
          package_version
        ).dependencies)
        ELSE size(from_json(get_json_object(payload, '$.info.requires_dist'), 'ARRAY<STRING>'))
        END, 0)
      END) AS dependency_declarations,
      count_if(source = 'registry') AS registry_observations, 'cloud-v1' AS feature_version
    FROM {silver}
    GROUP BY purl, package_version, processing_mode, correlation_id
    HAVING registry_observations = 1
""")
spark.sql(f"""
    CREATE OR REPLACE TABLE {namespace}.gold_replay_activity AS
    SELECT repository_url, date_trunc('hour', to_timestamp(event_time)) AS event_hour,
        count(DISTINCT event_id) AS historical_observations,
        min(to_timestamp(observed_at)) AS earliest_collection_time
    FROM {silver}
    WHERE processing_mode = 'replay' AND source = 'gh_archive'
    GROUP BY repository_url, event_hour
""")
display(spark.table(gold).orderBy(F.col("observed_at").desc()).limit(30))
