# BluConnect Management Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create one CompassX dashboard with four PDF pages, backed by dummy renewable Iceberg tables queried through the SQL warehouse.

**Architecture:** Seed `bluconnect.renewable` Iceberg tables, register SQL warehouse datasets on the dashboard, and assemble existing counters, tables, charts, and filters. No application code changes.

**Tech Stack:** CompassX catalog Iceberg APIs, SQL warehouse, dashboard APIs/UI, dummy July 2026 renewable data.

**Spec:** `docs/superpowers/specs/2026-12-25-bluconnect-management-dashboard-design.md`

**Commit rule:** Do not commit unless the user asks. No repository application files are modified.

---

## File map

No application source files are created or modified. Runtime objects:

| Object | Responsibility |
| --- | --- |
| `bluconnect.renewable.site_master` | 13-site capacity master |
| `bluconnect.renewable.solar_daily` | July 2026 daily solar operations |
| `bluconnect.renewable.breakdown_events` | Breakdown and reliability events |
| `bluconnect.renewable.wind_daily` | Empty wind table for page 4 |
| Dashboard `BluConnect Management` | Four pages, datasets, widgets, filters |

---

### Task 1: Confirm platform and login

- [ ] Confirm `http://localhost:8000/healthcheck` and `http://localhost:5173/` return 200.
- [ ] Log in to CompassX.
- [ ] Confirm a SQL warehouse exists and start it if needed.

### Task 2: Create Iceberg catalog objects

- [ ] Create catalog `bluconnect` if missing.
- [ ] Create Iceberg schema `bluconnect.renewable` on the default storage backend.
- [ ] Create tables `site_master`, `solar_daily`, `breakdown_events`, and `wind_daily`.

### Task 3: Load dummy data

- [ ] Insert 13 `site_master` rows matching PDF page 1 capacities.
- [ ] Insert July 2026 `solar_daily` rows for all 13 sites, with MH50 matching the PDF snapshot.
- [ ] Insert MH50 `breakdown_events` from PDF page 3.
- [ ] Leave `wind_daily` empty.
- [ ] Query the tables through the SQL warehouse and verify page 1 totals.

### Task 4: Create the dashboard shell

- [ ] Create dashboard `BluConnect Management`.
- [ ] Create pages Capacity Overview, Solar Portfolio Summary, Solar Site Detail, Wind Site Detail.
- [ ] Add SQL datasets for each page.

### Task 5: Build page widgets and filters

- [ ] Page 1 counters, capacity tables, plant/portfolio filters.
- [ ] Page 2 KPI counters, P50 tables, curtailment chart, filters.
- [ ] Page 3 site KPIs, waterfalls, loss charts, daily trends, reliability and breakdown tables.
- [ ] Page 4 wind layout with empty states.
- [ ] Save the dashboard.

### Task 6: Verify in the browser

- [ ] Open the dashboard and check all four pages.
- [ ] Confirm page 1 totals, MH50 KPIs, page 3 site filtering, and page 4 empty wind visuals.
- [ ] Refresh and confirm the same page remains open.
