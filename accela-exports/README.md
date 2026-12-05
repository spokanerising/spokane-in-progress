# Accela exports go here

CSV files downloaded from the city's permit portal (issue 158). Each one holds a search's results
for one record type. The site keeps every record it has ever seen, so old exports never need
downloading again.

## Once a month

1. Go to <https://aca.spokanepermits.org/CitizenAccess/>, open the record type's search (Building,
   Planning, Incentives…) and search the last few months, or longer the first time.
2. Press **Download results**. A file called `RecordList…csv` downloads.
3. Upload it in the editor, <https://projects.spokanerising.com/admin/>, under **Accela exports**
   (several at once is fine). Or upload it here on GitHub as is. Any file name works.

Worth exporting: Commercial Building New, Commercial Change of Use, Commercial Building Addition,
Commercial Building Remodel (the site keeps only conversions to homes), Pre-Development Conference,
SEPA Review, MFTE Incentives, Parking to People, Incentives, and Residential Building Permit
(duplexes, townhouses and small plexes; before mid-2023 the city called it "Residential (New,
Addition, Alteration or Change of Use)", which the site reads as the same type).

## What the site does with them

- **Reads homes from each description.** The exports have no unit-count column. A building permit's
  count is often for one building, so these only fill blanks and never replace a number on the map.
- **Reads housing the city's map names in a few words** ("Falls Tower" → 36 new homes).
- **Sends housing it hasn't seen to the editor's To review list.** Pre-development meetings and SEPA
  reviews older than 36 months with nothing since are left out.
- **Keeps incentive applications** for the "Applied" incentive tags to come.

The newest export's status wins. A record missing from a later export is kept as it was.
