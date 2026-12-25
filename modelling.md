# Modelling, solving and testing in PLEXOS

What was learned by testing, mostly on LT expansion models in PLEXOS 10.0 R08 with Gurobi 12 (Dec 2026). Another
version can behave differently: repeat the small test before relying on a point. "Seen once" marks weaker evidence.
Safety rules: see SKILL.md.

## Test on a small copy first
Most wrong inputs give **no error and no warning**. The result is just wrong, or the input does nothing.
1. Make a throwaway copy with a short horizon (1 to 4 years) and a copy of the model (`db_writer.py`).
2. Run it with and without the change (`run_local.ps1`), one run at a time.
3. Compare the **objective, the builds and the dispatch**, not only the reported property. If the objective is the same
   to all digits, LT did not see the change, even if the report shows it.
4. Compare the size of the change with a hand calculation (cost x share of the year, discounted).

Settings that can mislead in a test:
- **1 sampled day per year:** a rule with a date inside the year is then on or off for the whole year, and firm capacity
  counts the plants of that one day. Use 1 day per month to test dates.
- **Lead Time counts from the start of the horizon.** A test that starts in a later year needs Lead Time 0, or nothing is built.
- **A short horizon builds little or nothing.** Force the units with `Min Units Built in Year` when only the operation is tested.
- For solver trouble keep the full number of years and cut the days: 1 day per year over 25 years showed the same
  numerical failure as the full run, in 1 to 2 minutes. Shorter horizons did not.

## LT expansion
- Candidates are built on **1 January**, once a year.
- **Entry during the year:** PV: rating 0 until the date. Batteries: one hourly constraint, generation + charging +
  reserve provision, `RHS` 0 until the date, then a very large number. Leave reserve provision out and an idle battery
  still sells reserve. PV can be in the same constraint. Firm capacity and the build cost still count from 1 January.
- **FO&M Charge that changes inside a year:** the report shows it correctly, but the objective and the builds do not
  change. Enter the equivalent for the whole year instead (June entry: x 214/365).
- **End Effects Method** (LT Plan): 1 = Perpetuity (default), repeats the last year for ever; 0 = None. With a special
  last year (for example a net zero target) the default moved the builds of many years before it. Test both and state which one is used.
- With end effects off, a low `Capacity Shortage Price` lets LT skip the reserve margin of the last year and pay the
  penalty. Check that the margin is met in every year, and raise the price if it is not.
- **Nominal prices:** discount rate, WACC, fuel, O&M and build costs must all be nominal. One yearly index as a Variable
  with the multiply action does it. Mixing real and nominal changes the build mix.
- **Max Units Built:** as low as possible without being reached. Start from the sum of the yearly limits plus a little,
  and check after the run that no limit was reached by accident.
- **New plants:** separate gas and steam turbines, not one block, when the existing plants are modelled that way. One
  block is more flexible and wins unfairly. The steam turbine needs its `Heat Input` links, or the exhaust heat is lost without a message.
- **Battery range:** the build cost is per full kWh. With Min/Max SoC of 10/90% a 6h battery delivers 4.8h, which
  changes the preferred duration and the PV build. Agree on the range explicitly.
- **More days per month** hardly changed the builds, but changed unserved energy in the tightest year several times over. So 1 day per
  month is enough for comparing builds; take unserved energy from ST. Compare scenarios only at the same number of days.
- LT with typical days does not see rare events such as several cloudy days in a row. It undervalues firm capacity.
- `Sample Type` and `Sampling Interval` in LT Plan set the days (`Sampling Interval` 3 = month, 4 = year). An outage of 45 days becomes one or two whole
  months. For LT, move start and end dates to the nearest month start; keep the exact dates in a scenario for ST.

## Constraints
- **Coefficients ignored in LT without a message:** `Firm Capacity Coefficient`, and `Installed Capacity Coefficient` for
  units that LT builds (it counts existing capacity only). Use `Units Coefficient` x size.
- **RHS:** the plain `RHS` applies to every hour, `RHS Day` and `RHS Year` to sums. With `RHS Year` and units coefficients the units
  were scaled but the constant was not (seen once). Results for an hourly constraint are summed over the hours of the year: divide by 8,760.
- **"No limit":** 1E+30 works in the hourly `RHS`, but was read as zero in `RHS Day`. A large finite number, clearly above any
  possible value, is safe in both. Not larger than needed: it hurts the numerics.
- **A constraint without an RHS has RHS 0** and binds in every model. Give new constraints an untagged "no limit" RHS and put
  the real RHS and the coefficients in the scenario.
- **Switch a constraint off:** tag its RHS with a scenario that no model uses (for example `Ignore`).
- `Max Energy Month` and similar caps apply to the **whole object, not to each unit**. For candidates use a constraint with `Units Coefficient`.
- `Rating Factor` of water plants is ignored in LT; lower `Max Capacity` instead.
- **One value per day, chosen by the model** (for example a base level): a Decision Variable with `Objective Function
  Coefficient Day` (a tiny cost). With the hourly property every hour gets its own value and the limit does nothing.
- **A credit that falls with the amount built** (firm capacity of batteries, depending on PV): bands per object give every type the best
  step. What works: a free helper generator (firm capacity 1 MW per unit, no energy) that holds the credit, batteries with firm
  capacity 0, and one constraint per straight line: helper units <= constant + a x battery units + b x PV units. The curve must be concave. Leave the helper out of capacity tables.

## Solver
- **Read the log after every LT run.** Good: `Barrier solved model in N iterations`. Bad: `Numerical trouble encountered` or
  `Sub-optimal termination`: the slow simplex takes over and a 20 minute run takes hours. Cancel and fix instead of waiting.
- **Fixes that worked, in this order:**
  1. Remove extreme penalty prices. An `Internal VoLL` of 1E+8 (default 1E+5) made the numerics worse and most of the objective was penalty. Keep the
     order: unserved energy > missing reserve > every real cost.
  2. `PLEXOS_SolverParam.xml` in the folder of the database, with Gurobi `BarHomogeneous` = 1, and `NumericFocus` = 1 if it still fails. Same objective, much faster.
  3. Fewer sampled days.
  4. `Crossover` = 0 in the Performance object also solved it, but the solution is not a corner solution. Ask the user first; some do not accept it.
- The log must show `Loaded solver parameter file`. A local PLEXOS loads the file, **PLEXOS Cloud does not** (see cloud.md).
```xml
<?xml version="1.0" standalone="yes"?>
<SolverParam xmlns="http://tempuri.org/SolverParam.xsd">
  <Gurobi><ParameterName>BarHomogeneous</ParameterName><Type>Integer</Type><Value>1</Value></Gurobi>
  <Gurobi><ParameterName>NumericFocus</ParameterName><Type>Integer</Type><Value>1</Value></Gurobi>
</SolverParam>
```
- **Memory decides, not cores.** LT peak memory is about 0.8 GB per million non-zeros (`Optimize a model with ... nonzeros` in the log) and grows with
  years x sampled days. 8 and 16 cores took the same time. Example, 25 years, 67M non-zeros at 1 day per month: 52 GB and 21 min; 2 days 93 GB and 43 min; 3 days 123 GB and 90 min.
- Do not compare total cost between runs when the objective holds large penalty costs.

## Run a model locally
`powershell -ExecutionPolicy Bypass -File run_local.ps1 <db.xml> "<model>" <output folder> [-MaxMB 6000] [-MaxSeconds 560]`
- Runs `PLEXOS64.exe <db.xml> -n -o <output folder> -m <model>` in the background and stops it at the limits. It needs a free license.
- Data files are read relative to the folder of the database: copy or link them next to a test database.
- "One or more selected Models could not be found" = wrong model name, also when the text says "out of 0".
- Stop only processes you started. A `PLEXOSGUI.exe` belongs to the user.

## Check a finished run
1. Zip complete, `Completed`, barrier solved, no infeasibilities.
2. Unserved energy and capacity shortage per year; reserve margin met.
3. No build limit reached by accident, nothing built before its first year.
4. Every plant that should run does run. A plant at zero often has a forgotten constraint, a missing heat link or a wrong band.
5. Builds that jump in the last year: check the end effects and the special rules of that year.
6. The same model run locally and in the cloud gave the same objective and builds, so either can be used.
