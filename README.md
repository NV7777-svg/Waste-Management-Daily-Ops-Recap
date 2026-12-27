# Waste Management Daily Ops Recap

**Power BI · DAX · Power Automate · HTML email**

A waste management operations analytics project: a scheduled Power Automate flow that runs Power BI DAX queries against a compacting-can fleet model and emails a mobile-safe HTML daily operations brief to site operations teams.

This is a sanitized portfolio copy. The organization is presented as **North Campus Operations** (site prefix `NC`), and all names, zones, units, and metrics are synthetic.

## Run the offline reliability demo

[**Synthetic model and regression tests →**](demo/README.md)

A portable Python/SQLite reference model exercises effective-dated asset assignments, report-local day boundaries, source coverage, replay protection and delivery failure handling without sending email. [Synthetic inputs](demo/fixture.json) · [Expected output](demo/expected.json) · [Tests](demo/test_recap_demo.py) · [CI](.github/workflows/recap-demo.yml).

The local model is separate from the Power Automate reference export. It does not modify a live semantic model or execute Power BI Service / Graph.

## Preview

| Desktop (760 px) | Mobile (390 px, iPhone viewport) |
| --- | --- |
| ![Daily Operations Brief, desktop](images/daily-recap-desktop.png) | ![Daily Operations Brief, mobile](images/daily-recap-mobile.png) |

[Open the rendered sample email](sample/sample_daily_recap.html)

## What the brief answers

Every morning at 5:30 AM (Eastern), the flow reports on the **previous day** of waste collections for one site:

- **Daily snapshot**: Fullness Collections (with the change vs. the prior day), Aged Collections, Guest Uses, Active Cans, and Highest This Week.
- **Highest Can Demand**: the top 5 units by fullness collections, with uses.
- **Hourly Demand**: stacked Fullness / Age bars by hour, with 12 AM–5 AM rolled into one `12A–5A` bucket, to show when collection crews are busiest.
- **Zone Demand**: the highest and lowest demand zones side by side, to spot overloaded and underused areas.
- **Operational Area Performance**: fullness collections and the daily peak hour for every zone.
- **Active Work Orders**: open maintenance items for cans on the site, with how long each has been open.

## Architecture

```mermaid
flowchart TD
    T[Recurrence: daily 5:30 AM ET] --> Q1[Power BI: Query - Daily KPIs]
    Q1 --> Q2[Power BI: Query - Zones]
    Q2 --> Q3[Power BI: Query - Hours]
    Q3 --> Q4[Power BI: Query - Top 5 Cans]
    Q4 --> Q5[Power BI: Query - Top 5 Zones]
    Q5 --> Q6[Power BI: Query - Lowest 5 Zones]
    Q6 --> Q7[Pair top and lowest zones into rows]
    Q7 --> Q8[Power BI: Query - Active Work Orders]
    Q8 --> C[Compose - Daily Operations Email<br/>HTML template + row variables]
    C --> L[Compose - Logo Base64]
    L --> F1[OneDrive: Create temp HTML file]
    F1 --> F2[OneDrive: Convert to PDF]
    F2 --> R[Select - Graph Recipients]
    R --> G1[Graph: Create draft with inline logo + PDF]
    G1 --> G2[Graph: Send draft]
    G2 -- Failed or TimedOut --> O[Outlook: Send an email V2 fallback]
    G2 --> D[Delete temp file if created]
    O --> D
```

Each query result is looped into an HTML row string variable (`TopCanRows`, `HourRows`, `ZonePairRows`, `ZoneRows`, `WorkOrderRows`). One Compose action then drops those strings into the email template.

## Engineering highlights

### Site scoping with a dual match (`_SiteCans`)

Every query starts with the same scope block. A can is in scope when **either** its `Can Locations[Site]` value matches the site list **or** its `Can Locations[Can Name]` starts with the site prefix (`NC-`). Both checks are case-insensitive and trimmed, so renamed or moved cans still land in the right site. The block is the only place site filtering is edited.

### Consistent date windows

The report date is `TODAY () - 1` (yesterday), and the prior day is the day before that. "Highest This Week" runs from Sunday of the operational week (Sunday–Saturday) through the report date and counts Fullness + Age collections. Work-order open age is measured against `TODAY ()`.

### Dark-mode-safe and iPhone Mail-safe HTML

- **Single-table KPI strip**: one table layout for desktop and phone. There is no second hidden mobile grid, because iPhone Mail can show both and overlap the cards.
- **Age yellow `#FFD43B`** is set both as `bgcolor` and as `background-image:linear-gradient(#FFD43B,#FFD43B)`, which stops Outlook dark mode from darkening the Age bars into brown.
- Table-based layout with inline styles, MSO conditional blocks for Outlook desktop, and a small mobile media query that stacks the header logo and quick-link buttons.
- The logo is embedded as an inline CID attachment through Microsoft Graph; the Outlook V2 fallback swaps the CID for a base64 data URI.

### Reliable delivery

The email is sent through Microsoft Graph (draft with inline logo and PDF attachment, then send). If the Graph send fails or times out, the flow falls back to Outlook's Send an email (V2). A temporary HTML file used for the PDF conversion is deleted at the end.

## Files

```
.
├── README.md
├── flow/
│   └── daily_ops_recap.definition.json   # Sanitized Power Automate flow definition
├── dax/
│   ├── 01_kpi_summary.dax
│   ├── 02_hourly_demand.dax
│   ├── 03_highest_demand_units.dax
│   ├── 04_operational_area_performance.dax
│   ├── 05_highest_demand_zones.dax
│   ├── 06_lowest_demand_zones.dax
│   └── 07_active_work_orders.dax
├── sample/
│   └── sample_daily_recap.html           # Rendered email with synthetic data
├── images/
│   ├── daily-recap-desktop.png
│   └── daily-recap-mobile.png
└── .gitignore
```

| DAX file | Flow action | Returns |
| --- | --- | --- |
| [`01_kpi_summary.dax`](dax/01_kpi_summary.dax) | `Query - Daily KPIs` | Report date, active cans, fullness and aged collections, uses, prior-day change, highest day this week |
| [`02_hourly_demand.dax`](dax/02_hourly_demand.dax) | `Query - Hours` | Hourly Fullness / Age counts and bar heights (215 px chart) |
| [`03_highest_demand_units.dax`](dax/03_highest_demand_units.dax) | `Query - Top 5 Cans` | Top 5 units by fullness collections, with uses |
| [`04_operational_area_performance.dax`](dax/04_operational_area_performance.dax) | `Query - Zones` | Zone fullness collections, operational area, daily peak hour |
| [`05_highest_demand_zones.dax`](dax/05_highest_demand_zones.dax) | `Query - Top 5 Zones` | Highest 5 zones by fullness collections |
| [`06_lowest_demand_zones.dax`](dax/06_lowest_demand_zones.dax) | `Query - Lowest 5 Zones` | Lowest 5 zones with fullness collections |
| [`07_active_work_orders.dax`](dax/07_active_work_orders.dax) | `Query - Active Work Orders` | Open work orders for cans on the site, with open age in days |

**Model objects referenced.** Tables `Daily Collection Activity - CLEAN`, `Can Locations`, `Can Metrics`, `Maintenance`, `Calendar`; measures `[Fullness Collections]` and `[Total Collections]`.

## Setup

The definition is a reference copy for reading and review. To rebuild the flow in your own tenant:

1. Create a scheduled cloud flow (daily, 5:30 AM) and recreate the actions in the order shown in the architecture diagram, using [`flow/daily_ops_recap.definition.json`](flow/daily_ops_recap.definition.json) as the reference.
2. Replace the placeholders:

| Placeholder | Where | Replace with |
| --- | --- | --- |
| `<YOUR_POWERBI_WORKSPACE_ID>` | `groupid` in all 7 Power BI query actions | Your Power BI workspace ID |
| `<YOUR_POWERBI_DATASET_ID>` | `datasetid` in all 7 Power BI query actions | Your semantic model ID |
| `<YOUR_POWERBI_CONNECTION_NAME>` | `connectionReferences.shared_powerbi` | Your Power BI connection |
| `<YOUR_OUTLOOK_CONNECTION_NAME>` | `connectionReferences.shared_office365` | Your Office 365 Outlook connection |
| `<YOUR_ONEDRIVE_CONNECTION_NAME>` | `connectionReferences.shared_onedriveforbusiness` | Your OneDrive for Business connection |
| `<YOUR_TENANT_ID>`, `<YOUR_USER_OBJECT_ID>` | `definition.metadata` | Your tenant and user IDs (or remove the metadata block) |
| `ops-team@example.com;ops-leads@example.com;analytics@example.com` | `Select - Graph Recipients` and `Send an email (V2)` → To | Your recipients, separated by `;` in **both** places |
| `https://example.com/forms/...` | Quick Links in `Compose - Daily Operations Email` | Your maintenance request and change intake forms |
| `https://app.powerbi.com/groups/&lt;YOUR_WORKSPACE_ID&gt;/reports/&lt;YOUR_REPORT_ID&gt;` | Quick Links | Your dashboard report link |

3. In each DAX query, set `_ScopeSiteValues` (for example `{ "North Campus" }`) and `_ScopeNamePrefixes` (for example `{ "NC-" }`) for your site.
4. Replace the base64 string in `Compose - Logo Base64` with your own logo (360×70 px PNG works with the header sizing).
5. Make sure the OneDrive folder `/Recap PDF Temp` exists; the flow writes a temporary HTML file there, converts it to PDF for the attachment, and deletes it at the end.

## Disclaimer

All names, zones, unit codes, serials, email addresses, links, identifiers, and metrics in this repository are **synthetic or generic placeholders**. "North Campus Operations" is a fictional organization used for this portfolio copy. The sample email and preview images were rendered from the flow's HTML template with made-up data. No production data is included.
