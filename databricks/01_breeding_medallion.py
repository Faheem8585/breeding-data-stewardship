# Databricks notebook source
# MAGIC %md
# MAGIC # Breeding trial data: medallion pipeline (Databricks version)
# MAGIC
# MAGIC Same logic as `src/bds/` but in PySpark + Delta, the way it would run on a
# MAGIC Databricks workspace with Unity Catalog. Reference data (germplasm, locations,
# MAGIC trait ontology) lives in governed tables owned by the data steward.
# MAGIC
# MAGIC | Layer  | Table                                   | Grain                          |
# MAGIC |--------|-----------------------------------------|--------------------------------|
# MAGIC | bronze | `breeding.bronze.fieldbook_raw` etc.    | source row, as delivered       |
# MAGIC | silver | `breeding.silver.observations`          | plot x trait, standard units   |
# MAGIC | silver | `breeding.silver.dq_issues`             | observation x rule finding     |
# MAGIC | gold   | `breeding.gold.plot_traits`             | plot                           |
# MAGIC | gold   | `breeding.gold.entry_performance`       | crop x germplasm               |
# MAGIC
# MAGIC Not executed in this repository; the local DuckDB pipeline (`bds run`) is the tested
# MAGIC reference. Source contracts in `config/sources/*.yaml` drive both versions.

# COMMAND ----------
from pyspark.sql import functions as F

CATALOG = "breeding"
RAW_PATH = "/Volumes/breeding/landing/trials_2025"
MISSING = ["", "NA", "n/a", "-", ".", "999"]

# COMMAND ----------
# MAGIC %md ## Bronze: land files untouched, add lineage columns

# COMMAND ----------
def land(file, sep, name):
    df = (spark.read.option("header", True).option("sep", sep).option("inferSchema", False)
          .csv(f"{RAW_PATH}/{file}")
          .withColumn("_source_system", F.lit(name))
          .withColumn("_source_file", F.col("_metadata.file_path"))
          .withColumn("_ingested_at", F.current_timestamp()))
    df.write.mode("overwrite").saveAsTable(f"{CATALOG}.bronze.{name}_raw")

land("fieldbook_export_sugarbeet_2025.csv", ";", "fieldbook")
land("lims_root_quality_2025.csv", ",", "lims")
land("legacy_maize_trials_2025.csv", ",", "legacy_maize")
# Excel sources (partner CRO) are converted to CSV on landing, or read with the
# spark-excel library: format("com.crealytics.spark.excel").option("dataAddress", "'Results'!A1")

# COMMAND ----------
# MAGIC %md ## Silver: map to the observation model
# MAGIC Germplasm resolution order: exact name -> documented synonym -> normalised code.
# MAGIC Fuzzy suggestions are produced by the steward job and never auto-merged across
# MAGIC different code lengths (see `standardize.py`).

# COMMAND ----------
germ = spark.table(f"{CATALOG}.reference.germplasm_master")
syn = (germ.select("germplasm_id", "crop", F.explode(F.split("synonyms", r"\|")).alias("name"))
       .unionByName(germ.select("germplasm_id", "crop", F.col("accepted_name").alias("name"))))
loc = (spark.table(f"{CATALOG}.reference.locations_master")
       .select("location_code", F.explode(F.split("aliases", r"\|")).alias("alias"))
       .withColumn("alias_key", F.regexp_replace(F.lower("alias"), "[^a-z0-9]", "")))
trait_map = spark.createDataFrame(
    [("Rübenertrag", "SB_RY"), ("Bestand", "SB_PC"), ("Schosser", "SB_BO"), ("Cercospora", "SB_CLS")],
    ["Merkmal", "trait_id"])

def norm_code(c):
    c = F.regexp_replace(F.upper(F.trim(c)), r"[\s_]+", "-")
    return F.regexp_replace(c, r"^(SB|ZM)-?(\d{4})$", "KWS-$1-$2")

fb = (spark.table(f"{CATALOG}.bronze.fieldbook_raw")
      .join(trait_map, "Merkmal", "left")
      .withColumn("value_raw", F.when(F.trim("Wert").isin(MISSING), None).otherwise(F.col("Wert")))
      .withColumn("value", F.col("value_raw").cast("double")
                  * F.when(F.col("Einheit") == "dt/ha", 0.1).otherwise(1.0))
      .withColumn("obs_date", F.coalesce(F.to_date("Datum", "dd.MM.yyyy"), F.to_date("Datum", "yyyy-MM-dd"),
                                         F.to_date("Datum", "MM/dd/yyyy")))
      .withColumn("alias_key", F.regexp_replace(F.lower("Standort"), "[^a-z0-9]", ""))
      .join(loc.select("alias_key", "location_code"), "alias_key", "left")
      .withColumn("germ_norm", norm_code("Sorte"))
      .join(syn.where("crop = 'sugar_beet'").select(F.col("name").alias("germ_norm"), "germplasm_id"),
            "germ_norm", "left")
      .select(F.col("Parzelle").alias("plot_id"), F.col("Versuch").alias("trial_id"), "location_code",
              "germplasm_id", F.col("Sorte").alias("germplasm_raw"), F.col("Wdh").cast("int").alias("rep"),
              "obs_date", "trait_id", F.col("Wert").alias("raw_value"), "value", "_source_system"))

fb.write.mode("overwrite").option("overwriteSchema", True).saveAsTable(f"{CATALOG}.silver.observations")

# COMMAND ----------
# MAGIC %md ## Data quality: declarative expectations
# MAGIC In a Delta Live Tables / Lakeflow pipeline the same rules become expectations,
# MAGIC e.g. `@dlt.expect_or_drop("DQ-C01", "value IS NOT NULL")`, and the event log
# MAGIC feeds the steward dashboard.

# COMMAND ----------
ranges = spark.table(f"{CATALOG}.reference.trait_ontology").select("trait_id", "valid_min", "valid_max")
obs = spark.table(f"{CATALOG}.silver.observations").join(ranges, "trait_id", "left")
issues = (obs.select("*",
            F.when(F.col("value").isNull(), "DQ-C01").alias("c01"),
            F.when((F.col("value") < F.col("valid_min")) | (F.col("value") > F.col("valid_max")), "DQ-V01").alias("v01"),
            F.when(F.col("germplasm_id").isNull(), "DQ-R01").alias("r01"))
          .withColumn("rule_id", F.explode(F.array_compact(F.array("c01", "v01", "r01"))))
          .select("plot_id", "trait_id", "rule_id", "raw_value", "germplasm_raw"))
issues.write.mode("overwrite").saveAsTable(f"{CATALOG}.silver.dq_issues")

# COMMAND ----------
# MAGIC %md ## Gold: the same SQL models as `sql/` (run in file-name order)
# MAGIC The DuckDB-specific `dmean` macro maps to `avg(CAST(x AS DECIMAL(18,6)))` in Spark SQL.

# COMMAND ----------
import glob, os
for path in sorted(glob.glob("../sql/*.sql")):
    text = open(path).read()
    text = text.replace("CREATE OR REPLACE TABLE ", f"CREATE OR REPLACE TABLE {CATALOG}.gold.")
    print(f"-- {os.path.basename(path)}")
    # spark.sql(text)  # enable once silver carries the quarantine flags from the quality job

# COMMAND ----------
# MAGIC %md ## Scheduling
# MAGIC Run as a Databricks Workflow: task 1 `bds validate` (fails fast on a contract breach),
# MAGIC task 2 this notebook, task 3 `bds run` quality gates; notify the data steward on failure.
