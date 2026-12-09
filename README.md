<div align="center">

# CS_Project

### LRTA Bus Stop Network Value Model

*Quantifying the relative value of individual bus stops through demographic, spatial, and infrastructure analysis.*

**Preliminary Prototype (V1)**  
Developed by Rishik Kundu 

[View Interactive ArcGIS Results Map](https://arcg.is/1q5yWD4)

</div>

---

## The Problem

> Urban transit authorities and city planners routinely struggle to evaluate the individual contributions of specific elements within a broader transportation network. Without data-driven insights into how individual bus stops contribute to transit accessibility, equity, and regional mobility, prioritizing improvements and optimizing transit networks becomes more difficult.

**The Solution:** **CS_Project** addresses this analytical gap by integrating spatial analysis, demographic data, and bus stop infrastructure assessments. This preliminary system processes the LRTA 2026 bus stop inventory alongside American Community Survey (ACS) data and OpenStreetMap points of interest (POIs) to calculate and rank the relative network value of individual bus stops in Massachusetts.

The prototype uses three active scoring subdomains: **ridership potential, transit equity, and existing infrastructure**. Each indicator is normalized to a 0–1 scale and combined using experimental weights to produce a final network value score between 0 and 1.

The model is intended to support preliminary, data-informed transportation planning rather than replace professional engineering judgment or quantify the monetary value of a bus stop.

---

## Key Features

- **Node-Level Valuation:** Calculates a relative network value score and ranking for each eligible bus stop.
- **Demographic Integration:** Incorporates ACS indicators to evaluate transit equity and potential demand.
- **Destination Accessibility:** Incorporates points of interest within quarter-mile walking service areas.
- **Infrastructure Assessment:** Evaluates walkability, shelters, seating, lighting, boarding slabs, and other recorded stop attributes.
- **Geospatial Visualization:** Generates ArcGIS-compatible CSV outputs and provides an interactive map of the results.
- **Automated Data Processing:** Transforms the supplied inventory into normalized indicators, weighted subdomain scores, and final rankings.
- **Extensible Python Architecture:** Uses configurable weights and modular functions to support future methodological improvements.

---

## Technical Architecture

### Technology Stack

| Technology | Version | Purpose |
| :--- | :--- | :--- |
| **Python** | 3.13.5 | Core processing, normalization, and scoring logic |
| **Polars** | 2.2.0 | Dataframe manipulation and spreadsheet processing |
| **fastexcel** | 0.22.0 | Reading the supplied Excel workbook without Microsoft Excel |
| **pip** | Included with standard Python installation | Dependency installation |
| **ArcGIS Online** | Web application; optional | Spatial analysis and interactive results visualization |

The software versions above are the recommended version-pinned environment supplied for this prototype, not independently verified versions from the original development computer. To record the exact tested versions, run:

```bash
python --version
python -m pip show polars fastexcel
```

Software references: [Python downloads](https://www.python.org/downloads/), [Polars](https://pypi.org/project/polars/2.2.0/), and [fastexcel](https://pypi.org/project/fastexcel/0.22.0/).

### Directory Structure

```text
CS_Project/
│
├── cs_project.py                          # Core analysis and data processing script
├── LRTA2026BusStopInventoryWithACS.xlsx    # Combined inventory and demographic data
├── ArcGIS_Map_Visualizing_Code_Results.txt # Link to interactive ArcGIS Online results
└── README.md                              # GitHub project documentation
```

### Scoring Methodology

The model normalizes indicators to a 0–1 scale, calculates weighted subdomain scores, and combines those scores into the final network value index.

```text
Final Score = Ridership Potential × Weight1
            + Transit Equity × Weight2
            + Infrastructure × Weight3
```

The active weights are experimental. Inactive indicators and domains are excluded and their weights are redistributed proportionally among active components. Higher final scores represent higher modeled network value, not probabilities or validated measures of absolute stop quality.

---

## Operational Setup

### Prerequisites

- Python 3.13.5 (recommended version)
- Polars 2.2.0
- fastexcel 0.22.0
- pip package manager
- The supplied `LRTA2026BusStopInventoryWithACS.xlsx` dataset

Microsoft Excel software, an ArcGIS license, a Census API key, and a separate compiler are not required to run the offline prototype. Internet access is required for initial setup and viewing the interactive map, but not for calculating scores once setup is complete.

### Installation

1. Open this GitHub repository and select **Code > Download ZIP**.
2. Extract the ZIP file.
3. Ensure `cs_project.py` and `LRTA2026BusStopInventoryWithACS.xlsx` are in the same folder, with the documentation and map link files.
4. Open PowerShell, Command Prompt, or a terminal in that folder.
5. Install the required Python packages:

```bash
python -m pip install polars==2.2.0 fastexcel==0.22.0
```

On macOS or Linux, use `python3` instead of `python` if necessary.

### Building and Compiling

Python runs the source script directly; no separate build or compilation step is required. An optional syntax check is:

```bash
python -m py_compile cs_project.py
```

### Execution

Run the primary analysis script from the project folder:

```bash
python cs_project.py
```

The script loads the supplied workbook, normalizes indicators, calculates weighted subdomain and final scores, ranks the stops, and exports the results. The original workbook is not modified.

---

## Output Files

| Generated File | Description |
| :--- | :--- |
| `LRTA_Bus_Stop_Scores.csv` | Full results, including original attributes, normalized indicators, subdomain scores, final scores, and ranks. |
| `LRTA_Bus_Stop_Scores_Benchmarks.csv` | Benchmark values and their sources. |
| `LRTA_Scores_For_ArcGIS.csv` | Reduced results table containing subdomain scores, final scores, ranks, and Facility ID. |
| `LRTA_Final_Scores.csv` | Facility ID and Final_Score only, for a simple GIS attribute join. |

With the supplied inventory, the expected study population is **917 Massachusetts bus stops**. Facility ID 748, a New Hampshire stop, is intentionally excluded to maintain consistency with the Massachusetts-only study scope. The terminal reports the number of eligible and ranked stops.

---

## Interactive ArcGIS Visualization

**[View the LRTA Bus Stop Network Value Map](https://arcg.is/1q5yWD4)**

The map visualizes the results generated by the Python program. Click on any bus stop to view its network value score and associated attributes. The link is also provided in `ArcGIS_Map_Visualizing_Code_Results.txt`.

ArcGIS is not required to run the analysis. Internet access is required to view the interactive map.

---

## Limitations and Future Work

This is a preliminary prototype using experimental weights. Observed ridership, route counts, service days, and EPDO crash scoring are reserved for future versions.

Planned improvements include:

- Reconcile GTFS stop identifiers to incorporate observed ridership, route counts, and service availability.
- Implement severity-weighted vulnerable road user (VRU) crash analysis using an appropriate benchmark.
- Develop comparable external benchmarks for demographic indicators and points of interest.
- Refine the experimental weights using transportation planning literature and sensitivity analysis.
- Improve data integration and remove redundant GIS attribute fields.
- Make code more readable and concise.

---

## Troubleshooting

| Error | Recommended Solution |
| :--- | :--- |
| `ModuleNotFoundError` | Run the dependency installation command using the same Python interpreter used to run the script. |
| `FileNotFoundError` | Confirm that the workbook is in the same folder as the script and has the exact required filename. |
| Missing column errors | Use the original supplied workbook without renaming or deleting its attribute fields. |
| Permission errors writing CSV files | Close any open output files and ensure the project folder is writable. |
