# Spokane housing market model for the Development Atlas

Implementation plan for [Spokane in Progress](https://projects.spokanerising.com/atlas) · [spokanerising/spokane-in-progress](https://github.com/spokanerising/spokane-in-progress) · December 13, 2026

## The decision

On a parcel, which homes could realistically sell or rent, at what price, how quickly, with how much parking, and at what maximum land price? Show what would change the answer. This is an early feasibility screen. It cannot promise a loan, a permit, a tenant, or a profit.

Use a hypothetical 12,000-square-foot West Central lot as a design exercise. Compare six townhouses, 12 walk-up flats, and 16 smaller flats. Test rentals separately from individual sales. Check fit first. Allow fewer homes to win. The reader should see why the leader wins, whether a more resilient alternative exists, and what premium, extra cash, or faster sales the other design would need. These counts are test inputs, not findings for any real lot.

**First deliverable:** On one rental parcel, change a bedroom mix, see the evidence behind rent and vacancy for each group, and see the resulting change in monthly income, margin, and maximum offer in both Atlas modes. Include a sparse-data example where the answer stays conditional. Do this before expanding search or fitting a complex statistical model.

## Boundaries and ownership

The implementer has full repo access and needs no previous conversation. Read CLAUDE.md, README.md, and current main first. Reconcile open issues and merged changes before editing. This plan owns the translation from evidence to design-level estimates, comparisons, and verdicts. Keep one shared calculation path.

| Related work | Reuse and division of labor |
|---|---|
| [#314](https://github.com/spokanerising/spokane-in-progress/issues/314), [#320](https://github.com/spokanerising/spokane-in-progress/issues/320) | Existing pro forma, site rules, building fit, parking geometry, ownership, and program eligibility. Return explicit constraints to the comparison. |
| [#324](https://github.com/spokanerising/spokane-in-progress/issues/324) | Owns public-source ingestion, dated evidence, fallback and local validation. Extend its collectors where needed. If unshipped, implement the smallest compatible adapter with frozen fixtures and coordinate in both issues. Never build two feeds. |
| [#329](https://github.com/spokanerising/spokane-in-progress/issues/329) | Owns design enumeration and reproducible simulation. Supply feasible mixes, pricing, distributions where supported, and a deterministic evaluator. No simulation dependency for basic use. |
| [#330](https://github.com/spokanerising/spokane-in-progress/issues/330), [#331](https://github.com/spokanerising/spokane-in-progress/issues/331), [#332](https://github.com/spokanerising/spokane-in-progress/issues/332), [#334](https://github.com/spokanerising/spokane-in-progress/issues/334) | Reuse the same estimates for parcel search, assemblages, comparable project replay, and the cost calculator. Project similarity alone does not establish sale price or rent. |

### Operating constraints

- Free public data, unattended refreshes, no outreach, quotes, surveys, manual downloads, maintained listing samples, paid subscriptions, new credentials, or new backend required. No scraping around access restrictions. Respect redistribution limits. An unsupported source must never block all estimates.
- Static Cloudflare Pages, existing Python and browser JS. Use existing dependencies and repository workflows. No new dependencies without approval. Aggregate large files offline. No Census or county requests on parcel click. Preserve privacy by publishing aggregate estimates and safe source references only. Never collect or log reader scenarios.
- Prices, rates, coverage requirements, time, and parking may have private local overrides. Preserve locks in search, comparison, stress, exports, and the maximum-offer solver. Display overrides distinctly and provide reset. Preserve existing links and saved scenarios.
- No invented premiums, arbitrary neighborhood desirability scores, predictions of future zoning, or assumptions about individual lenders. Never infer household preferences from permit volume, vehicle availability alone, or scarcity alone. Do not use protected characteristics to score places, residents, or loan eligibility. Keep affordability context separate from financial eligibility.
- Every material input is an observation, derived proxy, scenario, or reader value. Missing evidence is unknown. Use thresholds where no responsible estimate exists. Never silently assume an unknown cost is zero or qualify a subsidy by default.

## Inspect and reproduce the baseline

Start with [the engine](https://github.com/spokanerising/spokane-in-progress/blob/main/proforma/engine.js), [defaults](https://github.com/spokanerising/spokane-in-progress/blob/main/data/proforma.json), [UI](https://github.com/spokanerising/spokane-in-progress/blob/main/proforma.js), market.py, benefits.py, parcel_facts.py, capacity.py, layers.py, city_records.py, permit_reports.py, atlas.html, proforma.css, and .github/workflows/market.yml. Inspect defaults, assumptions, settle, parking, model, evaluate, maxLand, stress, flip, verdict, search, and pick. Confirm values on the implementation branch. The following are audit targets, never calibration targets.

| Behavior when reviewed | Regression or decision to test |
|---|---|
| Rent starts at $2.10/sf for 750 sf and scales with size and ZIP. Sale prices use a different size curve and ZIP value or condo ratios. | At a neutral ZIP, 683 and 976 sf produce about $1,480 and $1,870 per month. Compare the same period, bedroom count, vintage, and utility basis before replacing defaults. |
| Vacancy 7%, rental pace 15/month, sales pace 3/month, with duration floors and caps | Separate stabilized vacancy and initial fill. Never let a duration cap silently speed up slow sales. |
| Supplied rental stalls earn $60/month each at residential occupancy by default. | Included stalls earn no second fee. Separately paid demand can be lower than residential occupancy. |
| Annual expenses are $4,200/home through six, then $5,800 for every home. | Six to seven jumps from $25,200 to $40,600. Remove the unexplained $15,400 marginal cost. Keep verified regulatory thresholds. |
| Townhouses cost $195/gross sf at 100% efficiency, walk-ups $165 at 82%. | Before parking, roughly $195 vs $201 per residential sf. Audit area definitions and sensitivity to stairs and circulation. |
| Margin is profit / total development cost. Base target and nonnegative stressed profit matter. Search sorts eligible rows by margin. | Preserve the financial test and explain when the best supported or most resilient choice differs. Use one resolved target everywhere. |

Record frozen inputs and actual before/after outputs, including excluded designs and reasons. Keep legacy calculations available for comparisons and rollback.

## Shared evidence and calculation contract

1. Build dated observations in Python. Store source URL, release and observation dates, retrieval date, geography and boundary vintage, physical form, tenure and legal ownership, bedrooms, conditioned area definition, age band, utility and parking basis, sample and distinct properties, uncertainty, exclusions, units, transformation version, and expiry. Keep observed, projected, and imputed fields distinct.
2. Publish a compact versioned manifest plus indexed aggregates through the existing generated-data refresh. Cache by evidence version, geography, date, and product. Validate schema, units, duplicate keys, geography matches, outliers, and impossible percentages. Keep last good snapshots with visible ages and independent stale flags. Expired law cannot authorize benefits. Keep old snapshots reproducible.
3. Pass the same immutable snapshot into both modes. Add a pure resolver in or alongside proforma/engine.js. Proposed interface: resolveMarket(scenario, context) returns group estimates, parking demand scenarios, sales and rental pace, comparable support, warnings, and evidence IDs. Financial math stays in the engine. Keep DOM and fetch calls outside it.
4. Extend scenarios with integer groups, for example [{beds:1, count:8, netSqFt:675}, {beds:2, count:4, netSqFt:925}]. This is 12 homes and 9,100 residential sf. Validate counts, positive areas, total area, tenure, locks, and fit. Round only for display. Preserve the legacy average-size proxy when bedroom count is unknown. Do not manufacture bedrooms. Define explicit behavior for building-wide price overrides and group overrides, preserving existing totals and avoiding duplicate adjustments.
5. Resolve a reader override first, then reliable like-for-like local evidence, then broader matched evidence with justified adjustments, then an identified proxy or range, then a break-even question. Geography alone cannot rescue a product mismatch. Show every adjustment exactly once. Do not mix city, county, ZIP, tract, and PUMA as if interchangeable.
6. Predeclare cohort-specific support gates for independent properties, effective sample size, age, and error. Start unvalidated cohorts as provisional. Use survey weights and replicate-weight uncertainty where available. Widen or pool sparse groups and report the fallback. Do not multiply separate tract marginals as though they were joint observations. Publish no neighborhood estimate inferred solely from regional microdata.

## Work packages and acceptance checks

The numbered ranges cover the 100 candidate assumptions. Some belong in the default calculation, some in contextual comparisons, and others only in a sensitivity test. Track each as live, proxy, scenario, or unsupported with a reason.

### A. Rents and unit mix · 1–10

- **1–4.** Estimate monthly contract rent by studio, 1BR, 2BR, and 3BR+ where supported. Fit within-bedroom size curves only with verified area data and sufficient variation. Use diminishing marginal rent and bounds against extrapolation. Derive monthly rent per net residential sf. Compare vintage and location with bedroom mix held constant. Do not derive a size elasticity from two county averages or assign a blanket new-build premium.
- **5–6.** Show asking, effective, and gross household rent separately. Effective monthly rent equals (contract rent × paid months − other concessions) / lease months. Subtract a free month once. Separate recurring mandatory fees, tenant utilities, and included parking from owner collections. Treat first-lease concessions as temporary unless supported as recurring.
- **7–10.** Search studio-heavy, one-bedroom-heavy, balanced, and family-sized mixes plus reader locks. Refit counts for footprint, circulation, parking, and total area. Apply group vacancy to group revenue. Flag extreme monthly price and unsupported sizes. Show implied income at an editable housing-cost share and a dated comparison with household income distributions.
- Start with UW Spokane County 1BR and 2BR tables. Apply same-series time growth once and a compatible, same-period location adjustment once. Only use city-relative ZIP ratios on a city baseline or with a justified county-to-city bridge. HUD gross rents are cross-checks. A county stock benchmark is provisional for new homes.
- **Test:** Eight homes at $1,200 with 5% vacancy plus four at $1,600 with 10% vacancy yield $14,880/month before other income and expenses. One month free on $1,200 for 12 months yields $1,100 effective. Confirm both modes, CSV, stress, and offer solver agree.

### B. Parking demand, supply, and price · 11–21

- **11–13.** Begin with tract ACS B25044 renter and owner shares for zero, one, two, and additional vehicles. Use weighted PUMS housing records for regional differences by tenure, bedroom count, and structure. Preserve top-coded bins. Reweight to local margins only where stable. Publish a vehicle-availability range, not a count of guaranteed customers.
- **14–16.** If accessible, use STA scheduled departures reachable by walking network, evening/weekend span, grocery and employment access as context. Document service date and missing paths. Avoid arbitrary transit discounts and counting the neighborhood effect twice. Separate first-space and additional-space demand.
- **17–20.** Evaluate 0, 0.25, 0.5, 0.75, 1, and 1.5 stalls/home plus exact reader requests and geometry thresholds. Convert to explicit integers and deduplicate. Check legal requirements, physical fit, likely use, and return separately. Preserve locked requests, flag shortfalls. Refit lost homes and include circulation, ramps, structure, operating costs, and additional months. Compare included, paid, and no-space cases by surface, pad, garage, podium, or underground where valid.
- **21.** Monthly receipts equal fee × min(separately rentable supply, paying demand). If demand is already based on occupied homes, do not subtract vacancy twice. Without paid take-up evidence show bundled and editable take-up scenarios. Solve for break-even fee, lost rent, vacancy increase, or sale premium by rerunning full cash flows, first holding design fixed and then allowing redesign. Distinguish equal-profit from meeting the return target.
- **Test:** 24 homes at 0.5 versus 1.0 save 12 surface stalls, or $108,000 at the legacy $9,000 each before indirect effects. Twelve available, seven paid at $60 yield $420/month. Included parking yields no extra receipts. More empty spaces cannot increase income.

### C. Product demand and comparable sales · 22–32

- **22–25.** Record physical form separately from legal title and tenure. Compare fee-simple attached sales with comparable detached and condo sales, then rental townhomes with flats and small walk-ups with larger properties. Match on date, geography, size, bedrooms, age, condition where known, and parking. An attached ACS category is only a proxy for a townhouse. Do not call a title difference a design premium.
- **26–28.** Estimate new-home and verified garage effects only with overlap between comparable groups. Treat HOA dues as a monthly buyer cost. Do not stack adjusted premiums on comparables that already include the feature. Unknown yard, finish, and entrance effects stay bundled.
- **29–32.** Join permits and completions to parcel lineage and deeds. Deduplicate by instrument before joining parcels. Exclude transfers without defensible arm's-length prices, bulk or partial sales without allocations, and ambiguous classifications. Keep individual closings, whole properties, and land distinct. Measure time to first sale, closing pace, unsold exposure, historical transactions per price band, stock by bedroom and tenure, and nearby comparable pipeline. Retain unsold units as censored observations.
- Show matched count, distinct projects, dates, distance, relevant differences, and price range. Calculate the price or rent needed for a townhouse design to match the alternative's profit, margin, and maximum land offer separately. Use the same acquisition, timing basis, and locks. Handle no crossing or multiple crossings explicitly.
- **Test:** A multi-parcel deed counts once. A completed six-home plat with four sales cannot be treated as a four-home sellout. Sparse evidence yields a required premium, never a claim that residents prefer one form.

### D. Purchasing power and market depth · 33–40

- **33–36.** Estimate monthly principal and interest at a separate buyer mortgage benchmark, property tax, insurance, applicable mortgage insurance, and dues. Test 3%, 5%, 10%, and 20% down as illustrative cases where applicable. Show upfront cash separately. Annual income benchmark = 12 × monthly housing cost / selected share. Report income-band bounds and uncertainty. This is a budget comparison, never underwriting or a count of ready buyers.
- **37–40.** Compare comparable rent, new ownership, and existing sales on consistent utility and parking terms. Measure quarterly sales by form and price. Required historical market share = planned closings / comparable historical volume prorated to the sales window. Show the actual period and seasonality. Keep zero denominators unknown. Do not cap shares at 100% or interpret them as failure probabilities.
- **Test:** 24 sales over eight months against 48/year imply 75% of historical volume. Holding all else constant, higher dues lower purchasing capacity.

### E. Construction and usable area · 41–52

- **41–45.** Split fixed project, per-building, per-home, kitchen, bathroom, exterior wall (perimeter × height), roof and foundation (footprint), and remaining area costs. Compare rectangular, narrow, L-shaped, and courtyard forms only when the geometry supports them. Reconcile components to an all-in reference by removing embedded allowances. Never add all components on top of a complete cost per sf.
- **46–50.** Deduct circulation, cores, and mechanical areas consistently. Identify verified stair, elevator, and accessibility thresholds by effective date and scope. Compare repeated plans as scenarios, account for duplicate cores and mobilization across buildings, and distinguish townhouse internal stairs, garages, conditioned area, and marketable area. Preserve comparable area definitions.
- **51–52.** Escalate time-dated costs to anticipated spend or midpoint once. Separate contingency from escalation and stress by site complexity. Permit valuation cannot stand in for total development cost.
- **Test:** With equal gross area, 30 studios and 15 larger homes have different kitchen counts. A reference design reconciles to its original complete benchmark. Verify threshold pairs on both sides of actual rules.

### F. Parcel costs · 53–64

- **53–56.** Measure slope across the proposed pad and vehicle approach, estimate cut/fill and potential retaining length, inventory missing frontage improvements by linear foot, and test alley connection and turning room. Show geometry uncertainty. A parcel-wide slope average is insufficient.
- **57–60.** Measure distance to available mapped water/sewer lines without assuming service capacity. Price documented meter and connection fees, impervious surface and stormwater footprint, and existing pavement removal. Count overlapping improvements once.
- **61–64.** Model demolition by building type, size, and count. Flag relevant flood or cleanup records without asserting contamination. Deduct access and unusable land. Include surveying, platting, separate services and recording for individual lots. Keep existing-home retention, demolition, and already-owned scenarios distinct.
- **Test:** An unverified extension or remediation cost produces an allowable extra sitework budget and conditional result when material. A mapped nearby line cannot clear the capacity warning.

### G. Operations · 65–78

- **65–70.** Replace the six-home cliff with fixed costs, per-home costs, and variable costs. Model management on collections with an optional minimum, water/sewer by service and consumption, waste by container and pickup, common electricity by equipment and area, maintenance by unit and area, and turnover by rate × cost.
- **71–75.** Estimate insurance as a disclosed range against replacement value, reserves by useful life or allowance, annual elevator contracts by count, parking upkeep by type, and landscaping and snow removal by maintained area. Without defensible evidence solve the maximum tolerable cost. Separate below-line reserves from comparable NOI definitions.
- **76–78.** Apply tax district, assessable basis, exemption start and expiry. Distinguish collection loss from physical vacancy. Grow expense categories independently from rents. During lease-up charge fixed operating costs from opening and vary only occupancy-sensitive amounts. Avoid double charging tenant utilities.
- **Test:** Compare 5/6/7/8 homes, empty opening month, stabilized year, exemption expiry, and high-cost scenario. Explain every discrete jump. Reconcile costs to benchmark categories before replacing the legacy allowance.

### H. Bankability · 79–90

- **79–81.** Maintain construction LTC separately. For permanent debt calculate annual debt service per dollar using the monthly amortization formula times 12. Handle zero rates and explicit interest-only periods. Maximum supported loan = min(value × LTV, qualifying annual NOI / (minimum DSCR × annual debt service per dollar)). Align NOI, reserves, tax treatment, and valuation date. Nonpositive NOI supports no conventional income-based debt. No-debt scenarios have no DSCR test. Terms are dated scenarios unless independently verified.
- **82–85.** Refinance gap = max(0, outstanding construction balance + applicable closing costs − net permanent proceeds available for payoff). Count fees once. Track peak cumulative equity, reserve funding, draws, interest, fees, and principal monthly. Replace the existing interest-only approximation when amortizing debt is selected. Repay the remaining balance at exit. For individual sales use actual phased releases and unsold carrying costs.
- **86–90.** Solve for financing rent and maximum viable capitalization rate. Test exemption expiry and independent construction and takeout rates. Report margin, yield on cost, cash-on-cash, equity multiple, and annualized equity IRR with timing and denominators. Handle absent or ambiguous IRR. Distinguish stabilized valuation from discounted temporary tax savings and avoid capitalizing exemptions forever.
- **Test:** At $120,000 qualifying NOI, 1.25× DSCR, 8% annual debt constant, $2m value, and 70% LTV, maximum debt is $1.2m. A $1.35m balance leaves $150,000 before fees. A profitable design can require additional equity. Never relabel the lender scenario as a loan offer.

### I. Timing and supply · 91–100

- **91–94.** Estimate application-to-issuance and issuance-to-completion distributions by class and scale from actual events. Distinguish first-observed status from event date. Retain censored records and separate cancellations. Treat winter exposure as context unless matched data support a delay. Count competing deliveries by segment and overlapping opening window. Show construction, permits, and proposals separately. Deduplicate phases, exclude the subject, and avoid invented delivery probabilities.
- **95–98.** Use published rental absorption only at compatible scale, otherwise show slow/base/fast scenarios. Do not infer signed leases from permit history. Use actual closing cohorts for sales. Model phased completion, integer closings, cash releases, fixed expenses, vacancy, and negative opening cash flow. Do not apply vacancy twice to stabilized occupied counts.
- **99–100.** Recompute 3/6/12-month planning, construction, or absorption delays separately including carrying costs, fee dates, rates, escalation, and revenues. Solve maximum tolerable delay in whole months. Report a bounded result if no crossing.
- **Test:** Delaying an identical sale raises carry with positive debt and constant prices. A phased building cannot earn rent before its opening. A slow case may extend beyond legacy duration caps.

## Data acquisition checklist

Verify actual availability, definitions, effective dates, license, and automation before enabling a source. These are entry points, not promises that every desired field exists.

| Source and cadence | Action and safe fallback |
|---|---|
| [UW WCRER](https://wcrer.be.uw.edu/) · quarterly · [historical fixture](https://wcrer.be.uw.edu/wp-content/uploads/sites/60/2026/02/Washington-Apartment-Market-Report-Q4-2025.pdf) | Discover releases, parse Spokane County tables 1–3, verify sample and units. Historical checks: 12,002 one-bedroom homes averaging 683 sf, $1,129 and 6.0% vacancy, 18,438 two-bedroom homes averaging 976 sf, $1,356 and 5.6%. Never ship 2025 as current. If parsing fails, keep flagged data and exercise the fallback. |
| [ACS bulk](https://www2.census.gov/programs-surveys/acs/summary_file/) and [PUMS](https://www.census.gov/programs-surveys/acs/microdata.html) · annual | Use five-year B25044, B25032, B25042, B25031, B25074, B19001 with margins of error and geography crosswalks. Check housing record definitions for TEN, BLD, BDSP, VEH, RNTP, GRNTP, YBL, WGTP and replicate weights. Use vintage-specific adjustment factors. Avoid overlapping survey releases as independent samples. PUMS does not supply parcel-level rents or reliable floor area. |
| [Zillow](https://www.zillow.com/research/data/) · monthly, [HUD](https://www.huduser.gov/portal/datasets/fmr/smallarea/index.html) · annual | Reuse market.py for changes and location checks. Normalize utility treatment and observed dates. ZIP and ZCTA are different. |
| [County Property MapServer](https://gismo.spokanecounty.org/arcgis/rest/services/OpenData/Property/MapServer) · monthly | Discover annual Sales children under group 4 from metadata. Verify parcel, gross_sale_price, document_date, excise_nbr, transfer type and lineage availability before joining. Query in batches. Withhold per-sf values without reliable area. |
| [City permit layer](https://services.spokanegis.org/arcgis/rest/services/Permit/Permit_WM_Dynamic2/MapServer/0) and repo history · existing schedule | Preserve edits and unit trust rules. Record earliest reliable coverage by field. Use observed pipeline as descriptive evidence. |
| [City fees](https://my.spokanecity.org/business/resources/) and [utilities](https://my.spokanecity.org/publicworks/utility-billing/rates/) · annually and on change | Verify applicable service class, fee basis, credits, and effective date. Keep last validated schedules with expiry warnings. |
| [FRED buyer rate](https://fred.stlouisfed.org/series/MORTGAGE30US), existing SOFR and Treasury series · weekly, [BLS](https://www.bls.gov/ppi/) · monthly | Separate household borrowing from construction and takeout. Use permitted public downloads. Index cost changes, never substitute a national index for a local bid. |
| [STA](https://www.spokanetransit.com/), [OSM](https://www.openstreetmap.org/), [LEHD](https://lehd.ces.census.gov/) · on release | Verify a public machine-readable schedule and permitted extracts. Use precomputed walking routes and employment context. Omit inaccessible data and unvalidated dollar adjustments. |
| [USGS](https://www.usgs.gov/3d-elevation-program), [Ecology](https://apps.ecology.wa.gov/cleanupsearch/), [FEMA](https://msc.fema.gov/portal/home), local GIS and bid tabs · on release | Check coverage, resolution, quantities, dates, and access. No automatic engineering clearance. |

## Reader experience and ranking

- In **Find what pencils** and **Test my building**, give a short answer, decisive reason, strongest alternative, and one useful threshold. Expand **See the math** for groups, monthly household costs, matched evidence, dates, assumptions, warnings, and reset. Preserve phone usability, keyboard access, and link behavior. Use existing design tokens and plain language.
- Show five separate assessments: physical fit, financial return, market support, financing under selected terms, and resilience. Keep evidence confidence separate. Physical failure or unmet parking locks cannot win. Preserve condo and credit eligibility conditions. Missing pivotal inputs, unsupported premiums required to pass, or a funding gap require a visible condition. A weak contextual signal alone cannot veto a design.
- Keep highest modeled margin visible. Compare eligible, supported designs using the same resolved target and stress settings. Identify the strongest downside margin among eligible alternatives separately. Never silently blend outcomes into an opaque score. If none qualify, say so and give the smallest defensible change needed. Show gross and net new homes, cost, profit, maximum acquisition price, required equity, and downside side by side.
- Example copy using synthetic numbers: “The townhouses need $2,175 a month to match the flats’ profit. Comparable rents are too sparse to confirm that price.” Show equal-profit, target-return, and maximum-offer thresholds with distinct labels. Use the full engine, check monotonicity and discontinuities, and verify both sides of a crossing.
- Share market shocks across designs in #329. Respect dependencies among rates, prices, demand, and absorption. Use transparent scenarios where no joint distribution is justified. Never describe a simulation pass share as an observed probability of development.

## Delivery order and release gates

1. **Baseline and first rental example.** Freeze audit fixtures, add contract and compatible #324 adapter, render 1BR/2BR breakdown, compare both modes, export, and verify the maximum offer. Include missing and stale paths. If UW refresh is blocked, use an archived offline fixture and a flagged fallback while pursuing county sales independently.
2. **Parking and mix search.** Add local vehicle evidence, paid versus bundled cases, fit and opportunity cost, and #329 integration. Preserve exact locks.
3. **Products and buyers.** Add clean sale cohorts, comparative pricing, required premium, affordability, and capture. Connect #332 where available.
4. **Operating cost and financing corrections.** Remove the artificial expense cliff, model opening costs, amortization, refinancing, and exemption expiry.
5. **Building and site estimates.** Reconcile physical cost quantities, site flags, and thresholds with #320 and #324.
6. **Timing and competing supply.** Implement censored durations, phases, delay sensitivity, and market-depth checks.
7. **Validation and rollout.** Show the five assessments, alternative rankings, evidence coverage, and held-out accuracy. Enable validated cohorts incrementally. Keep provisional ones visible only with warnings. No need to wait for every source to ship the first slice.

For each PR report changed files, source coverage, missing evidence, before/after outputs and winner changes, tests, and rollback. Follow CLAUDE.md for checks and generated files. Start with tests/test_market.py, tests/test_proforma_engine.py, and tests/test_atlas_page.py, adding parser and scenario fixtures. Run python3 tests/run.py --changed and the full applicable offline suite. Use tools/drop_generated.sh before pushing as directed. No production merge without Anthony’s explicit approval.

### Definition of done

- [ ] Each assumption range has a documented implementation state, source or scenario basis, units, fallback, and test. Stale, suppressed, missing, and zero are distinct. One failed source cannot invalidate unrelated estimates.
- [ ] Exercise a fourplex, 6/7/8-home boundary, 12/13-home condo pair, the three West Central alternatives, a downtown podium, 817 S Perry from #320, a retained building, a parking-constrained lot, and a no-fit case. Include a smaller winner, an unsupported high-margin result, and a profitable financing shortfall.
- [ ] Use identical inputs across selection, comparison, search, CSV, stress, and maximum offer. Re-evaluate the solved offer and adjacent increment. Confirm legacy links, offline fallback, overrides, and reset. Measure mobile load, payload and search time against baseline, with no live external calls on click.
- [ ] Hold out later periods and entire developments. Use only information available at prediction time. Compare sale and rent median absolute dollar and percentage errors, signed bias, interval coverage, sample counts, duration errors with censoring, and changes in design ranking against legacy and simple matched baselines. County rent aggregates validate aggregates only. Do not claim unit-level accuracy, actual parking demand, or profitability without observed outcomes.
- [ ] Publish cohort-level coverage, sparse cases, test periods, uncertainty, and model version. Predeclare promotion criteria before examining holdouts. Promote only where error improves without material bias or where a verified accounting correction reconciles. Retain the simpler fallback elsewhere. Roll back by version without breaking saved scenarios.
- [ ] Update the tracking issue after each PR. State what remains conditional and why. End with a worked comparison showing what changed the verdict and what evidence could reverse it.
