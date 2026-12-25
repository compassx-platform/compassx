# BluConnect Management dashboard

Date: 2026-12-25

Build one CompassX dashboard that reproduces BluConnect Management PDF pages 1 to 4. Store dummy renewable data in Iceberg tables. Query that data from the dashboard through the SQL warehouse. Use existing product features only. Do not change application code.

Source report: `BluConnect_Management (2).pdf`, pages 1 to 4.

## Goals

- One dashboard named **BluConnect Management** with four pages that match the PDF pages.
- Dummy July 2026 renewable data that stays realistic and keeps the PDF page 1 totals and the MH50 snapshot KPIs.
- Iceberg tables in `bluconnect.renewable`.
- Dashboard datasets that query those tables through the SQL warehouse.
- Existing counters, tables, charts, filters, and page tabs only.

## Non-goals

- Application code changes, custom widgets, or a Power BI left-rail clone.
- Catalog Pages as the delivery surface.
- PDF pages 5 to 9, including module cleaning.
- Live BluConnect or SCADA integration.
- Inventing undocumented business formulas beyond what is needed to keep dummy totals consistent.

## Architecture

```
Dummy seed
  -> Iceberg tables in bluconnect.renewable
    -> SQL warehouse
      -> dashboard datasets
        -> counters, tables, charts, filters
```

The dashboard reads warehouse SQL. It does not read files directly.

## Data model

Catalog: `bluconnect`  
Schema: `renewable`

### `site_master`

One row per solar site.

| Column | Notes |
|---|---|
| site_key | KA10, KA20, MH50, MP10, MP20, MP-Susner, NEPL-01, NEPL-02, NSTN-01, NSTN-02, NVR Infra, RDA10, TS15 |
| site_name | Display name used by page 2 site lists where the PDF uses plant names |
| plant_type | Solar |
| portfolio_type | BPT1 for the current dummy set |
| consumer_type | Utility |
| ops_status | Operational |
| state | Karnataka, Madhya Pradesh, Maharashtra, Rajasthan, Tamil Nadu, Telangana |
| region | North or South |
| regional_manager | Deepak Gupta, Mufarak, Sambasiva Rao |
| om_contractor | Site contractor, MH50 = MTPL |
| ac_mw | PDF page 1 AC capacity |
| dc_mwp | PDF page 1 DC capacity |
| ppa | PDF page 1 WA PPA at site level |

Page 1 totals must remain:

- AC 355.0 MW
- DC 403.7 MWp
- Site Qty 13
- WA PPA 4.37

Site-level AC, DC, and PPA values come from PDF page 1.

### `solar_daily`

One row per solar site per day for 1 July 2026 through 30 July 2026.

Fields include date, site_key, budget and measured energy (MWh), budget and measured resource (kWh/m2), budget and measured PA/GA (%), budget and actual soiling (%), budget and measured module temperature (C), rain (mm), unforeseen (%), final unforeseen (%), known underperformance (%), curtailment MWh, curtailment revenue loss (INR Mn), budget revenue, measured revenue, and revenue achieved (%).

MH50 on 30 July 2026, aggregated to the PDF snapshot, must support:

- Portfolio / solar / utility capacity 50.0 AC and 65.0 DC
- Day PA 98.7%, MTD PA 99.4%, YTD PA 99.8%
- Day GA 100.0%, MTD GA 96.8%, YTD GA 99.1%
- Unforeseen -1.70%
- % Revenue Achieved 103.1%
- Curtailment Loss 1.19 Mn
- BE 6,687.17 MWh, ME 6,895.3 MWh, ΔE 3.1%
- BR 114.7, MR 123.2, ΔR 7.4%
- WA PPA 4.43
- MRain 13.4 mm

Other sites get realistic dummy daily values so filters and aggregations work. Daily series should look like solar operations: irradiance movement, availability dips, curtailment spikes, rain, and soiling.

### `breakdown_events`

Major breakdown rows for solar sites, with MH50 matching the PDF page 3 events where the PDF lists them.

Columns: cap_dn_id, site_key, affected_cap_kw, eloss_kwh, revenue_loss_inr, bd_date, bd_time, equipment_type, fault_type, affected_equipment, fault_description, action_taken, resolution_date, resolution_time, bd_hours.

Reliability tables for MTBF and MTTR are queried from these events, grouped by equipment category, fault, and affected equipment.

### `wind_daily`

Same grain as `solar_daily`, with wind resource in m/s. The table is created and left empty so page 4 shows empty visuals. Solar values are never copied onto page 4.

## Dashboard

Name: **BluConnect Management**  
Workspace: `default`  
Pages, in order:

1. Capacity Overview
2. Solar Portfolio Summary
3. Solar Site Detail
4. Wind Site Detail

### Page 1 — Capacity Overview

- Counters: AC, DC, Site Qty, WA PPA
- Tables: Capacity by Site, State, Regional Manager, Region, Portfolio Type
- Filters: Plant Type, Portfolio Type
- Dataset SQL aggregates `site_master`

### Page 2 — Solar Portfolio Summary

- KPI counters: Day/MTD/YTD PA and GA, Unforeseen, % Revenue Achieved, Curtailment Loss
- Capacity counters for portfolio, solar, utility, and C&I
- Tables: P50 Assumptions, P50 Assumptions (Revenue), Curtailment
- Chart: curtailment loss % by month
- Filters: date range, site, region, state, regional manager, month, quarter, O&M contractor, impact, ops status
- Dataset SQL joins `solar_daily` to `site_master`

### Page 3 — Solar Site Detail

- Same KPI strip as page 2, scoped by the selected site
- Site P50 table, including rain
- Waterfall charts for energy and revenue
- Loss charts by site, equipment, impact, and subcategory
- Daily trend charts: resource vs energy shortfall, availability, resource, energy, temperature, unforeseen, soiling, known underperformance, curtailment, rain
- MTTR/MTBF tables and Major Breakdown table
- Dataset SQL uses `solar_daily`, `site_master`, and `breakdown_events`

### Page 4 — Wind Site Detail

- Same layout pattern as page 3, using wind fields
- Empty tables and charts while `wind_daily` has no rows
- No solar substitution

## Filters and empty states

Each page uses the existing dashboard filter bar. Changing a filter refreshes widgets on that page. Totals follow the filtered rows. Page 4 stays empty when wind tables have no rows. Widget empty states stay in place; they do not show stale values from another page.

## Build sequence

1. Create catalog `bluconnect` and schema `renewable`.
2. Create the four Iceberg tables and load dummy July 2026 data.
3. Confirm a SQL warehouse is running and can query the tables.
4. Create the dashboard and four pages.
5. Add SQL datasets, then counters, tables, and charts.
6. Save and open the dashboard in the UI.

No repository code is edited for this work.

## Acceptance checks

- Page 1 totals are 355.0 MW AC, 403.7 MWp DC, 13 sites, WA PPA 4.37.
- Selecting MH50 on pages 2 and 3 shows the July snapshot KPIs above.
- Page 3 charts and breakdown tables follow the selected site.
- Page 4 shows empty wind visuals.
- Refresh keeps the same dashboard page.
- Warehouse queries against `bluconnect.renewable.*` succeed.

## Open points carried from the source FRD

These stay as dummy-data conventions, not product formulas:

- WA PPA is capacity-weighted by AC MW unless a later business rule replaces it.
- Day/MTD/YTD PA and GA on multi-site views are capacity-weighted averages.
- Waterfall steps are stored or derived so the dummy MH50 snapshot matches the PDF.
