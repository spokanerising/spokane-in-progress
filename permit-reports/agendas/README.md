# Agendas and Official Gazettes (incentive contracts)

**Easiest:** upload the Gazette on the editor page (<https://projects.spokanerising.com/admin/>) under
**Permit reports and the Official Gazette**, choosing "Official Gazette". The page lists the weeks
that are missing, with links. Or drop PDFs here by hand to add the city's conditional incentive contracts to the map: MFTE
(Multi-Family Tax Exemption), Parking 2 People and Commercial Conversion. Each contract states the address and the exact number of homes, and it's approved before plan
review, so it's often the first sign of a project.

Any of these work (keep the date in the file name):

- **The Official Gazette** (easiest: one file a week covers every council action).
  <https://my.spokanecity.org/gazettes/>, e.g. `official-gazette-2026-09-30.pdf`
- **Urban Experience Committee agendas**: <https://my.spokanecity.org/bcc/committees/urban-development/>
- **City Council agendas**

The build reads every conditional contract item (`agendas.py` → `data/incentives-from-agendas.csv`):
"Conditional Multifamily Tax Exemption contract with …", "Conditional Pavement to People contract
with …" / "Parking 2 People Sales and use Tax Deferral and Conditional Agreement with …", and
"conditional commercial building conversion contract with …". Contracts can also be typed straight
into `data/incentives.csv` (columns: date, program [mfte, p2p or conversion], term, status [blank or
final], address, units, affordable_units, applicant, project, source_url).
