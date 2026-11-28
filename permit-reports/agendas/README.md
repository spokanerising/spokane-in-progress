# Agendas and Official Gazettes (MFTE contracts)

**Easiest:** upload the Gazette on the editor page (<https://projects.spokanerising.com/admin/>) under
**Permit reports and the Official Gazette**, choosing "Official Gazette". The page lists the weeks
that are missing, with links. Or drop PDFs here by hand to add the city's conditional MFTE (Multi-Family Tax Exemption) contracts to the
map. Each contract states the address and the exact number of homes, and it's approved before plan
review, so it's often the first sign of a project.

Any of these work (keep the date in the file name):

- **The Official Gazette** (easiest: one file a week covers every council action).
  <https://my.spokanecity.org/gazettes/>, e.g. `official-gazette-2026-09-30.pdf`
- **Urban Experience Committee agendas**: <https://my.spokanecity.org/bcc/committees/urban-development/>
- **City Council agendas**

The build reads every "Conditional Multifamily Tax Exemption contract with … for the property
located at … to create N dwelling units" item (`agendas.py` → `data/mfte-from-agendas.csv`).
Contracts can also be typed straight into `data/mfte-contracts.csv`.
