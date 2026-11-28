# Monthly DSC permit reports go here

The Development Services Center's monthly permit report, presented to the City Council's
Urban Experience Committee. Files live at:

`https://static.spokanecity.org/documents/bcc/committees/urban-development/presentations/{YEAR}/{MONTH}/monthly-permit-report.pdf`

The month in the address is the council meeting's month, so the `2026/11` file is the
**October 2026** report. Upload it on the editor page (<https://projects.spokanerising.com/admin/>, **Permit reports →
Monthly**) and pick the month it covers; the editor names it, e.g. `monthly-permit-report-2026-10.pdf`.
Uploading here by hand works too if you rename it that way.

The build also reads each report's citywide totals (homes permitted January through that month, this year and the four before, and certificates of occupancy so far this year) into `data/housing-totals.json`. The Stats page measures them against the PlanSpokane 2046 target in `data/housing-target.json` (hand-kept). A **December** report gives full-year totals; once full years from 2022 on are in, the page adds a running total since 2022.
