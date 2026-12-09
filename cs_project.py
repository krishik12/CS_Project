"""LRTA bus stop network value model — preliminary V1.

Install: python -m pip install -U polars fastexcel
Run:     python LRTA_Bus_Stop_Value.py
Optional: python LRTA_Bus_Stop_Value.py --input inventory.xlsx --state-acs

Scores are dimensionless indices from 0 to 1, not probabilities.
All weights are experimental adaptations, informed by SRTA Bus Stop Design
Guidelines (2022), Figure 57, not official SRTA or LRTA weights (yet):
https://www.srtabus.com/wp-content/uploads/SRTA_BSDG_-Final-Draft-with-Appendices_20221121_reduced-size.pdf

ACS benchmarks: --state-acs requests Massachusetts ACS five-year estimates
from the US Census API (set CENSUS_API_KEY if required). Without verified
state values, the script explicitly uses means across unique represented
census tracts as provisional benchmarks, NOT statewide estimates. These
means are not population-weighted. Population density uses the 2020 Census
MA land-area density (901.2 persons/sq mi) provisionally.
https://www.census.gov/quickfacts/fact/table/MA/POP060220
https://api.census.gov/data/2022/acs/acs5/groups.html

No crash/EPDO calculations or ridership spatial matching are performed because ridership is having ID issues which prevent it from being joined properly and thus integrated.
Raw input columns (including duplicate GIS fields) are retained. Outputs are
new CSV files; original Excel files are never edited.

Note: One stop, the Pheasant Lane seasonal New Hampshire stop (Facility ID 748), is excluded from the analysis because it is outside Massachusetts, in New Hampshire, and I wanted to keep the methodology consistent, especially if I decide to incorporate Mass-specific layers later on.
"""

import argparse
import json
import math
import os
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

import polars as pl
import polars.selectors as cs

# 1. SETTINGS / EXPERIMENTAL WEIGHTS (to be editted)

BASE_DIR = Path(__file__).resolve().parent
INPUT_FILE = BASE_DIR / "LRTA2026BusStopInventoryWithACS.xlsx"
OUTPUT_FILE = BASE_DIR / "LRTA_Bus_Stop_Scores.csv"
ACS_YEAR = 2026  # Verify source ACS vintage before final research submission.
EXCLUDED_FACILITY_ID = 748  # Seasonal New Hampshire stop; MA-only analysis.
MA_POPULATION_DENSITY = 901.2  # 2020 Census, persons per square mile

#weights for each variable within each subdomain, determining the final subdomain score. This is then weighted again for the final score.

DOMAIN_WEIGHTS = {
    "Ridership_Potential": 0.45,
    "Transit_Equity": 0.20,
    "Infrastructure": 0.20,
    "Safety": 0.15,
    "Actual_Demand": 0.00,  # Future work; revise all weights when activated.
}

POTENTIAL_WEIGHTS = {
    "Population_Density_Normalized": 0.25,
    "POI_Normalized": 0.25,
    "Route_Count_Normalized": 0.25,  # inactive until verified integration
    "Bus_Commute_Normalized": 0.15,
    "Service_Days_Normalized": 0.10,  # inactive until verified integration
}

EQUITY_WEIGHTS = {
    "No_Vehicle_Normalized": 0.30,
    "Poverty_Normalized": 0.25,
    "Disability_Normalized": 0.20,
    "Dependent_Age_Normalized": 0.15,
    "Minority_Normalized": 0.10,
}

INFRASTRUCTURE_WEIGHTS = {
    "Walkability_Normalized": 0.25,
    "Slab_Normalized": 0.20,
    "Shelter_Normalized": 0.15,
    "Lighting_Normalized": 0.10,
    "Seating_Normalized": 0.10,
    "Sign_Normalized": 0.05,
    "Poor_condition_Normalized": 0.05,
    "Needs_trimming_Normalized": 0.05,
    "Shade_Normalized": 0.025,
    "Trash_bin_Normalized": 0.025,
}

# Source names are from the ArcGIS exported Excel. Percent fields are 0-100.
ACS_FIELDS = {
    "Bus_Commute": "Workers_Commuting_by_Bus____",
    "No_Vehicle": "__of_Households_without_vehicles",
    "Poverty": "__of_Population_in_Poverty",
    "Disability": "__of_Population_with_Disabilities",
    "Dependent_Age": "Dependent_Age__",
    "Minority": "Percent_Minority",
}
# Optional manually verified statewide proportions (e.g., 0.12, NOT 12).
# Leave None until verified. Overrides take precedence over API and fallback.
STATE_BENCHMARK_OVERRIDES = {key: None for key in ACS_FIELDS}

# POI categories: experimental grouping and importance weights. Every amenity
# field in the current export is included exactly once. No shop_* columns
# exist in this export. If added later, classify them before scoring.

#Points of interest, grouped/weighted by category. I found this through Open Street Maps and parsing via overpass-turbo

POI_GROUPS = {
    "Healthcare": (0.25, ["clinic", "dentist", "doctors", "hospital", "pharmacy"]),
    "Education": (0.25, ["childcare", "college", "driving_school", "kindergarten",
                          "library", "prep_school", "school", "university"]),
    "Essential_Retail": (0.20, ["marketplace"]),
    "Commercial": (0.15, ["animal_boarding", "bank", "bar", "bicycle_repair_station",
                            "cafe", "car_rental", "fast_food", "food_court", "ice_cream",
                            "money_transfer", "pub", "restaurant", "veterinary"]),
    "Civic_Services": (0.10, ["animal_shelter", "bus_station", "comm", "community_centre",
                               "courthouse", "fire_station", "place_of_worship", "police",
                               "post_office", "social_centre", "social_facility", "townhall"]),
    "Recreation": (0.05, ["arts_centre", "cinema", "dojo", "events_venue", "studio", "theatre"]),
}

# 'comm' is an ambiguous source tag, provisionally grouped under civic services.
# Marketplace is only a proxy for essential retail; no grocery shop layer is present here yet.

# 2. GENERAL NORMALIZATION / WEIGHTING FUNCTIONS

def numeric(column_name):
    """Convert a numeric source field without treating unknown values as zero."""
    return pl.col(column_name).cast(pl.Float64, strict=False).fill_nan(None)


def normalizationOfLetters(df, column_name):
    """Walkability grades reflect five infrastructure/accessibility criteria."""

    #This is from the original LRTA Bus Stop Inventory 2026 layer, with letter grades they provided; This has been mapped to represent a score 0-1.
    gradeMapping = {"A": 1.0, "B": 0.8, "C": 0.6,
                    "D": 0.4, "E": 0.2, "F": 0.0}
    return df.with_columns(
        pl.col(column_name).cast(pl.String).str.strip_chars().str.to_uppercase()
        .replace_strict(gradeMapping, default=None, return_dtype=pl.Float64)
        .alias(column_name + "_Normalized")
    )


def bounded_score(column_name, benchmark, output_name):
    """x/(x+b): a positive benchmark b always receives a score of 0.5. Scores higher than it are performing better than the benchmark, and scores lower than it are performing worse than the benchmark. This is a simple bounded score that is easy to interpret and compare across indicators."""
    if not math.isfinite(benchmark) or benchmark <= 0:
        raise ValueError(f"Invalid benchmark for {column_name}: {benchmark}")
    x = numeric(column_name)
    return pl.when(x >= 0).then(x / (x + benchmark)).otherwise(None).alias(output_name)


def binary_score(column_name, reverse=False):
    """0 or 1, if infrastructure present. Reverse deficiency flags; unknown stays null."""
    x = numeric(column_name)
    return (pl.when(x.is_in([0.0, 1.0])).then(1 - x if reverse else x)
            .otherwise(None).alias(column_name + "_Normalized"))


def active_weights(weights, active_columns):
    """Redistribute globally unavailable indicators, preserving weight ratios."""
    chosen = {k: w for k, w in weights.items() if k in active_columns and w > 0}
    total = sum(chosen.values())
    if total <= 0:
        raise ValueError("No positively weighted active indicators.")
    return {k: w / total for k, w in chosen.items()}


def weighted_score(df, weights, output_name, allow_missing=False):
    """Score = indicator1*weight1 + indicator2*weight2 + ... .

    Normally a missing input leaves the score unknown. For infrastructure only,
    reweight the few missing values over the observed indicators and record
    the original available weight (coverage). No default 0 or 0.5 imputation.
    """
    if not weights or not math.isclose(sum(weights.values()), 1.0):
        raise ValueError(f"Weights for {output_name} must sum to one.")
    terms = [pl.col(c) * w for c, w in weights.items()]
    if allow_missing:
        available = pl.sum_horizontal([
            pl.when(pl.col(c).is_not_null()).then(w).otherwise(0.0)
            for c, w in weights.items()
        ])
        numerator = pl.sum_horizontal([t.fill_null(0.0) for t in terms])
        return df.with_columns(
            pl.when(available > 0).then(numerator / available).otherwise(None)
            .alias(output_name), available.alias(output_name + "_Coverage")
        )
    # Explicit addition propagates nulls; sum_horizontal would ignore them.
    return df.with_columns(sum(terms).alias(output_name))




# 3. POI SCORING

def add_poi_scores(df, benchmark_log):
    poi_cols = [c for c in df.columns if c.startswith(("amenity_", "shop_"))]
    mapped = ["amenity_" + tag for _, tags in POI_GROUPS.values() for tag in tags]
    if len(mapped) != len(set(mapped)):
        raise ValueError("Duplicate POI category assignment")
    if set(mapped) != set(poi_cols):
        raise ValueError(f"Update POI_GROUPS: unmapped={set(poi_cols)-set(mapped)}, "
                         f"missing={set(mapped)-set(poi_cols)}")
    # Validate count reconciliation BEFORE interpreting null as zero.
    total = pl.sum_horizontal([numeric(c).fill_null(0) for c in poi_cols])
    mismatch = df.filter(numeric("Count of Points 1").is_null() |
                         (total != numeric("Count of Points 1")))
    if mismatch.height:
        raise ValueError(f"POI counts do not reconcile for {mismatch.height} stops.")
    df = df.with_columns(cs.starts_with("amenity_", "shop_").fill_null(0))
    group_weights = {}
    for group, (weight, tags) in POI_GROUPS.items():
        count_col = "POI_" + group + "_Count"
        score_col = "POI_" + group + "_Normalized"
        df = df.with_columns(pl.sum_horizontal([numeric("amenity_" + tag) for tag in tags])
                             .alias(count_col))
        benchmark = df[count_col].mean()
        if benchmark is None or benchmark <= 0:
            print(f"WARNING: {group} has no recorded POIs; category inactive.")
            continue
        benchmark_log.append(("POI_" + group, benchmark, "POIs per walking service area",
                              "Provisional mean across eligible LRTA stops"))
        df = df.with_columns(bounded_score(count_col, benchmark, score_col))
        group_weights[score_col] = weight
    return weighted_score(df, active_weights(group_weights, df.columns), "POI_Normalized")


# 
# 4. FUTURE WORK / DISABLED DATA INTEGRATION to be implemented in later versions
# 
#counts # of routes stop is on, requires ridership data/GTFS tags to work
def count_unique_routes(ridership_df):
    
    stopCounts = ridership_df.group_by("stop_id").agg(
        pl.col("route_short_name").drop_nulls().n_unique().alias("Route_Count")
    )
    return ridership_df.drop("Route_Count", strict=False).join(
        stopCounts, on="stop_id", how="left"
    )


def add_future_placeholders(df):
    # TODO: verified GTFS stop crosswalk; route count, service days and demand.
    # TODO: crash-level VRU severity counts and a comparable statewide benchmark.
    # Current crash fields count crashes and individual injuries, not injury
    # crashes by severity. They cannot be used interchangeably for EPDO.
    # No crash metric is calculated until the methodology is finalized.
    return df.with_columns([
        pl.lit(None, dtype=pl.Float64).alias(c) for c in [
            "Route_Count_Normalized", "Service_Days_Normalized",
            "Actual_Demand", "EPDO", "Safety", "Safety_Improvement_Need"
        ]
    ])


# 6. MAIN PROGRAM(where its run)


def main(input_file=INPUT_FILE, output_file=OUTPUT_FILE):
    df = pl.read_excel(input_file, infer_schema_length=None)
    required = {"Facility ID", "State_Abbreviation", "FIPS_Code", "Walkability",
                "Persons_per_square_mile", "Count of Points 1", *ACS_FIELDS.values(),
                *[c.removesuffix("_Normalized") for c in INFRASTRUCTURE_WEIGHTS]}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Missing required inventory fields: {sorted(missing)}")
    df = df.filter(pl.col("Facility ID") != EXCLUDED_FACILITY_ID)
    if df["Facility ID"].null_count() or df["Facility ID"].n_unique() != df.height:
        raise ValueError("Expected exactly one row per non-null Facility ID.")
    if df.filter(pl.col("State_Abbreviation").fill_null("") != "MA").height:
        raise ValueError("Unexpected out-of-state or unmatched ACS records.")
    if df["FIPS_Code"].null_count():
        raise ValueError("Missing tract identifier in eligible inventory.")
    benchmark_log = []

    # Normalize ACS percentages using the mean across unique represented census tracts.
    df = df.with_columns([
        pl.when(numeric(raw).is_between(0, 100)).then(numeric(raw) / 100)
        .otherwise(None).alias(key + "_Proportion")
        for key, raw in ACS_FIELDS.items()
    ])
    tracts = df.unique(subset=["FIPS_Code"])
    for key in ACS_FIELDS:
        proportion_col = key + "_Proportion"
        benchmark = STATE_BENCHMARK_OVERRIDES[key]
        source = "Manually supplied Massachusetts benchmark"
        if benchmark is None:
            benchmark = tracts[proportion_col].mean()
            source = "Provisional unweighted mean of unique LRTA-represented tracts"
        if benchmark is None or not 0 < benchmark <= 1:
            raise ValueError(f"Invalid or zero ACS benchmark for {key}: {benchmark}")
        benchmark_log.append((key, benchmark, "proportion", source))
        df = df.with_columns(bounded_score(proportion_col, benchmark, key + "_Normalized"))

    # Population density from existing tract value
    df = df.with_columns(bounded_score("Persons_per_square_mile", MA_POPULATION_DENSITY,
                                       "Population_Density_Normalized"))
    benchmark_log.append(("Population_Density", MA_POPULATION_DENSITY, "persons/sq mile",
                          "2020 Census Massachusetts land-area density"))
    df = add_poi_scores(df, benchmark_log)

    # Infrastructure quality: positive attributes = 1, deficiencies = 0.
    df = normalizationOfLetters(df, "Walkability")
    df = df.with_columns([
        binary_score(c, reverse=c in {"Poor_condition", "Needs_trimming"})
        for c in ["Shelter", "Slab", "Lighting", "Seating", "Sign", "Poor_condition",
                  "Needs_trimming", "Shade", "Trash_bin"]
    ])
    df = weighted_score(df, INFRASTRUCTURE_WEIGHTS, "Infrastructure", allow_missing=True)
    df = weighted_score(df, EQUITY_WEIGHTS, "Transit_Equity")

    # Only these demand-proxy indicators are available for V1.
    potential = active_weights(POTENTIAL_WEIGHTS, [
        "Population_Density_Normalized", "POI_Normalized", "Bus_Commute_Normalized"
    ])
    df = weighted_score(df, potential, "Ridership_Potential")
    df = add_future_placeholders(df)

    # Final score is a weighted sum of the active domains: Final score = weight1* subdomain 1 + weight2* subdomain2.... etc


    weights = active_weights(DOMAIN_WEIGHTS, ["Ridership_Potential", "Transit_Equity",
                                               "Infrastructure"])
    df = weighted_score(df, weights, "Final_Score")
    # This is NOT cost-effectiveness, or an improvement ranking yet.
    df = df.with_columns((1 - pl.col("Infrastructure")).alias("Infrastructure_Need"))
    priority_weights = {("Infrastructure_Need" if c == "Infrastructure" else c): w
                        for c, w in weights.items()}
    df = weighted_score(df, priority_weights, "Improvement_Priority")
    df = df.with_columns(
        (pl.col("Final_Score") * 100).alias("Final_Score_Percent"),
        (pl.col("Improvement_Priority") * 100).alias("Improvement_Priority_Percent"),
        pl.col("Final_Score").rank(method="min", descending=True).alias("Value_Rank"),
        pl.col("Improvement_Priority").rank(method="min", descending=True).alias("Priority_Rank"),
    ).sort(["Value_Rank", "Facility ID"])

    # Checking: no out-of-range score or silently incomplete final ranking.
    score_columns = [*weights, "Final_Score", "Improvement_Priority"]
    for name in score_columns:
        if df.filter(pl.col(name).is_not_null() & ~pl.col(name).is_between(-1e-10, 1+1e-10)).height:
            raise ValueError(f"Out-of-range score: {name}")
    if df["Final_Score"].null_count():
        print(f"WARNING: {df['Final_Score'].null_count()} stops have incomplete scores; not ranked.")

    # Preserve all raw data and write an auditable full output and benchmark log.
    output_file = Path(output_file)
    df.write_csv(output_file)
    df.select("Facility ID","Ridership_Potential","Transit_Equity","Infrastructure","Final_Score","Final_Score_Percent","Value_Rank","Improvement_Priority","Priority_Rank").write_csv("LRTA_Scores_For_ArcGIS.csv")
    benchmark_file = output_file.with_name(output_file.stem + "_Benchmarks.csv")
    pl.DataFrame(benchmark_log, schema=["Indicator", "Benchmark", "Unit", "Source"],
                 orient="row").write_csv(benchmark_file)

    
    print("\nEligible bus stops:", df.height)
    print("Ranked bus stops:", df.height - df["Final_Score"].null_count())
    print("Active domain weights:", weights)
    print("Active ridership potential weights:", potential)
    print("Stops with incomplete infrastructure:",
          df.filter(pl.col("Infrastructure_Coverage") < 0.999999).height)
    print("\nBenchmark audit:")
    for indicator, value, unit, source in benchmark_log:
        print(f"  {indicator}: {value:.6f} {unit} | {source}")
    print("\nTop 10 bus stops by existing value:")
    print(df.select("Value_Rank", "Facility ID", "Final_Score", "Ridership_Potential",
                    "Transit_Equity", "Infrastructure").head(10))

    print("\nBottom 10 bus stops by existing value:")
    print(df.select("Value_Rank", "Facility ID", "Final_Score", "Ridership_Potential",
                    "Transit_Equity", "Infrastructure").tail(10))

    print("\nFull output:", output_file)
    print("Benchmark sources:", benchmark_file)

    return df


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=INPUT_FILE)
    parser.add_argument("--output", type=Path, default=OUTPUT_FILE)
    args = parser.parse_args()
    df = main(args.input, args.output)
    df.select("Facility ID","Final_Score").write_csv("LRTA_Final_Scores.csv")
