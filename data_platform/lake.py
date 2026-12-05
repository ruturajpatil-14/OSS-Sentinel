import argparse
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from delta import configure_spark_with_delta_pip
from delta.tables import DeltaTable
from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as f
from pyspark.sql import types as t

RAW = t.StructType(
    [
        t.StructField(key, t.IntegerType() if key == "schema_version" else t.StringType())
        for key in (
            "source",
            "record_id",
            "entity_key",
            "purl",
            "source_url",
            "payload",
            "observed_at",
            "event_at",
            "schema_version",
            "selected_version",
            "batch_id",
            "mode",
        )
    ]
)
REGISTRY = """STRUCT<name: STRING, repository: STRUCT<url: STRING>,
    time: MAP<STRING,STRING>,
    versions: MAP<STRING,STRUCT<dependencies:MAP<STRING,STRING>,maintainers:ARRAY<STRUCT<name:STRING>>,
      dist:STRUCT<unpackedSize:BIGINT>,deprecated:STRING>>,
    releases: MAP<STRING,ARRAY<STRUCT<upload_time_iso_8601:STRING,yanked:BOOLEAN>>>,
    info: STRUCT<name:STRING,version:STRING>,
    `dist-tags`: MAP<STRING,STRING>>"""


def spark_session() -> SparkSession:
    args = (
        SparkSession.builder.appName("oss-sentinel")
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.hadoop.fs.defaultFS", os.getenv("SPARK_DEFAULT_FS", "file:///"))
        .config("spark.sql.shuffle.partitions", os.getenv("SPARK_SHUFFLE_PARTITIONS", "4"))
        .config("spark.databricks.delta.snapshotPartitions", os.getenv("DELTA_SNAPSHOT_PARTITIONS", "4"))
        .config("spark.jars.ivy", os.getenv("SPARK_IVY_DIR", str(Path(".state/ivy").resolve())))
    )
    if master := os.getenv("SPARK_MASTER"):
        args = args.master(master)
    elif os.getenv("SENTINEL_USE_MANAGED_DELTA", "0") != "1":
        args = args.master("local[2]")
    jars = os.getenv("SENTINEL_SPARK_JARS")
    extra = os.getenv("SENTINEL_SPARK_PACKAGES", "")
    if endpoint := os.getenv("S3_ENDPOINT"):
        args = (
            args.config("spark.hadoop.fs.s3a.endpoint", endpoint)
            .config("spark.hadoop.fs.s3a.path.style.access", "true")
            .config("spark.hadoop.fs.s3a.endpoint.region", os.getenv("AWS_REGION", "us-east-1"))
            .config(
                "spark.hadoop.fs.s3a.connection.ssl.enabled", str(endpoint.startswith("https://")).lower()
            )
        )
    if jars:
        args = args.config("spark.jars", jars)
    elif os.getenv("SENTINEL_USE_MANAGED_DELTA", "0") != "1":
        args = configure_spark_with_delta_pip(
            args, extra_packages=[item for item in extra.split(",") if item]
        )
    spark = args.getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    return spark


def write_once(frame: DataFrame, table: str, keys: list[str], *, compact: bool = False) -> None:
    spark = frame.sparkSession
    guard = (
        Window.partitionBy(*keys).orderBy(f.col("observed_at").asc_nulls_last())
        if "observed_at" in frame.columns
        else None
    )
    data = (
        frame.withColumn("_rank", f.row_number().over(guard)).where("_rank = 1").drop("_rank")
        if guard
        else frame.dropDuplicates(keys)
    )
    if DeltaTable.isDeltaTable(spark, table):
        condition = " AND ".join(f"target.`{key}` <=> incoming.`{key}`" for key in keys)
        merge = DeltaTable.forPath(spark, table).alias("target").merge(data.alias("incoming"), condition)
        if "observed_at" in frame.columns:
            merge = merge.whenMatchedUpdateAll(condition="incoming.observed_at < target.observed_at")
        merge.whenNotMatchedInsertAll().execute()
    else:
        data.write.format("delta").mode("errorifexists").save(table)
    if compact:
        DeltaTable.forPath(spark, table).optimize().executeCompaction()


def normalized(raw: DataFrame, corrupt_path: str) -> DataFrame:
    records = raw.withColumn("observed_at", f.try_to_timestamp("observed_at")).withColumn(
        "event_at", f.try_to_timestamp("event_at")
    )
    valid = (
        f.col("source").isNotNull()
        & f.col("record_id").rlike("^[0-9a-f]{64}$")
        & f.col("observed_at").isNotNull()
        & f.col("payload").isNotNull()
        & (f.col("schema_version") == 1)
        & f.col("mode").isin("public", "fixture", "replay")
    )
    (records.where(~f.coalesce(valid, f.lit(False))).write.mode("append").format("delta").save(corrupt_path))
    return records.where(valid)


def build(
    spark: SparkSession,
    events: str,
    lake: str,
    cutoff: datetime,
    *,
    compact: bool = False,
    ingest_bronze: bool = True,
) -> dict:
    start = time.monotonic()
    bronze_path = lake + "/bronze/observations"
    if ingest_bronze:
        raw = spark.read.schema(RAW).option("maxStringLen", 72_000_000).json(events)
        clean = normalized(raw, lake + "/bronze/quarantine")
        write_once(clean, bronze_path, ["record_id", "mode"], compact=compact)
    bronze = spark.read.format("delta").load(bronze_path)
    point = bronze.where(
        (f.col("observed_at") <= f.lit(cutoff))
        & (f.col("event_at").isNull() | (f.col("event_at") <= f.lit(cutoff)))
    )
    registry = (
        point.where("source = 'registry' AND purl IS NOT NULL")
        .withColumn("document", f.from_json("payload", REGISTRY))
        .withColumn(
            "ecosystem", f.when(f.col("purl").startswith("pkg:npm/"), f.lit("npm")).otherwise(f.lit("PyPI"))
        )
    )
    packages = registry.select(
        "record_id",
        "purl",
        "mode",
        "ecosystem",
        f.col("entity_key").alias("name"),
        "observed_at",
        "source_url",
        f.coalesce(
            f.col("selected_version"),
            f.element_at("document.dist-tags", f.lit("latest")),
            f.col("document.info.version"),
        ).alias("version"),
    ).where("version IS NOT NULL")
    npm_releases = (
        registry.where("ecosystem = 'npm'")
        .select(
            "record_id",
            "purl",
            "observed_at",
            "mode",
            "source_url",
            f.col("document.time").alias("times"),
            f.explode("document.versions").alias("version", "release"),
        )
        .select(
            "record_id",
            "purl",
            "observed_at",
            "mode",
            "source_url",
            "version",
            f.try_to_timestamp(f.element_at("times", f.col("version"))).alias("published_at"),
            f.size(f.coalesce("release.dependencies", f.create_map())).alias("dependency_count"),
            f.col("release.dist.unpackedSize").alias("unpacked_size"),
            f.col("release.deprecated").isNotNull().alias("deprecated"),
        )
    )
    pypi_releases = (
        registry.where("ecosystem = 'PyPI'")
        .select(
            "record_id",
            "purl",
            "observed_at",
            "mode",
            "source_url",
            f.explode("document.releases").alias("version", "files"),
        )
        .select(
            "record_id",
            "purl",
            "observed_at",
            "mode",
            "source_url",
            "version",
            f.try_to_timestamp(f.array_min(f.transform("files", lambda row: row.upload_time_iso_8601))).alias(
                "published_at"
            ),
            f.lit(None).cast("int").alias("dependency_count"),
            f.lit(None).cast("long").alias("unpacked_size"),
            f.lit(None).cast("boolean").alias("deprecated"),
        )
    )
    releases = npm_releases.unionByName(pypi_releases).where(
        f.col("published_at").isNull() | (f.col("published_at") <= f.lit(cutoff))
    )
    manifests = registry.where("ecosystem = 'npm'").select(
        "record_id", "purl", "observed_at", f.explode("document.versions").alias("version", "release")
    )
    dependencies = manifests.select(
        "record_id",
        "purl",
        "observed_at",
        "version",
        f.explode("release.dependencies").alias("dependency", "specifier"),
    )
    maintainers = (
        manifests.select(
            "record_id",
            "purl",
            "observed_at",
            "version",
            f.explode("release.maintainers").alias("maintainer"),
        )
        .select("record_id", "purl", "observed_at", "version", f.col("maintainer.name").alias("name"))
        .where("name IS NOT NULL")
    )
    repositories = point.where("source = 'github_repo'").select(
        "record_id",
        "purl",
        "observed_at",
        "source_url",
        f.col("entity_key").alias("repository"),
        f.lit("registry declaration, confirmed by GitHub identity").alias("mapping_provenance"),
        f.lit("declared").alias("mapping_confidence"),
    )
    vcs = point.where("source IN ('github_commit', 'gh_archive')").select(
        "record_id",
        "mode",
        "source",
        "entity_key",
        "purl",
        "event_at",
        "observed_at",
        "source_url",
        f.get_json_object("payload", "$.type").alias("event_type"),
        f.coalesce(
            f.get_json_object("payload", "$.author.id"), f.get_json_object("payload", "$.actor.id")
        ).alias("actor_id"),
        f.get_json_object("payload", "$.repo.id").alias("repository_id"),
        f.get_json_object("payload", "$.repo.name").alias("repository_name"),
    )
    advisories = point.where("source IN ('osv', 'nvd')").select(
        "record_id",
        "purl",
        "observed_at",
        "event_at",
        "source",
        "source_url",
        f.col("entity_key").alias("advisory_id"),
        f.from_json(f.get_json_object("payload", "$.aliases"), "ARRAY<STRING>").alias("aliases"),
    )
    tables = (
        ("packages", packages, ["record_id", "mode"]),
        ("versions", releases, ["record_id", "mode", "version"]),
        ("dependencies", dependencies, ["record_id", "version", "dependency"]),
        ("maintainers", maintainers, ["record_id", "version", "name"]),
        ("repositories", repositories, ["record_id"]),
        ("events", vcs, ["record_id", "mode"]),
        ("advisories", advisories, ["record_id"]),
    )
    for name, frame, keys in tables:
        write_once(frame, f"{lake}/silver/{name}", keys, compact=compact)
    newest = Window.partitionBy("purl", "mode").orderBy(
        f.col("observed_at").desc(), f.col("record_id").desc()
    )
    current = packages.withColumn("r", f.row_number().over(newest)).where("r = 1").drop("r")
    release_features = (
        releases.join(current.select("record_id", "mode"), ["record_id", "mode"])
        .groupBy("purl", "mode")
        .agg(
            f.count("version").alias("versions_seen"),
            f.count(f.when(f.datediff(f.lit(cutoff), "published_at") < 30, True)).alias("releases30"),
            f.count(f.when(f.datediff(f.lit(cutoff), "published_at").between(30, 119), True)).alias(
                "releases_prior90"
            ),
            f.max("published_at").alias("last_release"),
        )
    )
    version_features = releases.select(
        "record_id", "mode", "version", "dependency_count", "unpacked_size", "deprecated"
    )
    commit_features = (
        vcs.where((f.col("source") == "github_commit") & (f.datediff(f.lit(cutoff), "event_at") < 30))
        .groupBy("purl", "mode")
        .agg(
            f.countDistinct("entity_key").alias("commits30"),
            f.countDistinct("actor_id").alias("contributors30"),
        )
    )
    advisory_features = (
        point.where("source = 'osv_observation'")
        .withColumn(
            "r",
            f.row_number().over(
                Window.partitionBy("purl", "mode", "entity_key").orderBy(
                    f.col("observed_at").desc(), f.col("record_id").desc()
                )
            ),
        )
        .where("r = 1")
        .select(
            "purl",
            "mode",
            f.col("entity_key").alias("version"),
            f.size(f.from_json(f.get_json_object("payload", "$.advisory_ids"), "ARRAY<STRING>")).alias(
                "advisory_groups"
            ),
        )
    )
    features = (
        current.join(release_features, ["purl", "mode"], "left")
        .join(version_features, ["record_id", "mode", "version"], "left")
        .join(commit_features, ["purl", "mode"], "left")
        .join(advisory_features, ["purl", "mode", "version"], "left")
        .withColumn("days_since_release", f.datediff(f.lit(cutoff), "last_release"))
        .withColumn("cutoff", f.lit(cutoff))
    )
    write_once(features, lake + "/gold/package_features", ["purl", "mode", "cutoff"], compact=compact)
    return {
        "bronze_records": bronze.count(),
        "records_at_cutoff": point.count(),
        "feature_rows": features.count(),
        "cutoff": cutoff.isoformat(),
        "elapsed_seconds": round(time.monotonic() - start, 3),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--events", default=os.getenv("SENTINEL_EVENTS", ".state/events") + "/*.jsonl")
    parser.add_argument("--lake", default=os.getenv("SENTINEL_LAKE", ".state/lake"))
    parser.add_argument("--as-of", default=datetime.now(timezone.utc).isoformat())
    parser.add_argument("--compact", action="store_true")
    parser.add_argument("--skip-bronze", action="store_true")
    args = parser.parse_args()
    cutoff = datetime.fromisoformat(args.as_of)
    if not cutoff.tzinfo:
        parser.error("Supply a timezone-aware --as-of timestamp")
    spark = spark_session()
    try:
        print(
            json.dumps(
                build(
                    spark,
                    args.events,
                    args.lake.rstrip("/"),
                    cutoff,
                    compact=args.compact,
                    ingest_bronze=not args.skip_bronze,
                )
            )
        )
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
