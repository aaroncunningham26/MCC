#!/usr/bin/env python3
"""
MCC Finance Team Dashboard renderer.

Data source: MCC Data Warehouse (see CLAUDE.md DATA ARCHITECTURE)

Merges two data layers and writes finance-team.html:
  MCC Data Warehouse -- budget constants & loan terms (config tab), 2022-2025
                        monthly operating history and closed 2026 months
                        (observations tab). Replaces the retired
                        data/static.json + data/2026-actuals.json.
  data/live.json     -- dynamic: this week's open month, KPIs, PCO, Ramp, balances.

Weekly job only needs to: refresh live.json (closed months flow into the
warehouse automatically), then run:  python3 build_dashboard.py

The template/CSS/chart config below is stable; numbers come entirely from the
warehouse + live.json.
"""
import json, os, sys
from datetime import datetime, timedelta, date

import warehouse_reader as wh

BASE = os.path.dirname(os.path.abspath(__file__))
def load(p):
    with open(os.path.join(BASE, "data", p)) as f:
        return json.load(f)

MONTHS12 = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"]

# ══════════════════════════════════════════════════════════════════════════
# Data loading
# Data source: MCC Data Warehouse (see CLAUDE.md DATA ARCHITECTURE)
#
# The warehouse replaces the retired data/static.json + data/2026-actuals.json:
#   constants / loan_terms   <- config tab (weekly_budget, annual_budget,
#                               restricted_offset, loan_*)
#   history_income/_expense  <- monthly op_income / op_expense observations
#   closed 2026 months       <- monthly 2026 observations (give_4100,
#                               op_income, op_expense, personnel_expense,
#                               facilities_expense)
#
# data/live.json is KEPT intentionally: it carries the truly-live layer the
# warehouse does not hold -- bank & loan balances, Ramp activity, PCO
# committed/retention & giving-health, last-week giving, the open month's
# partial figures, and the run/reporting dates. The weekly job still
# refreshes live.json each run.
# ══════════════════════════════════════════════════════════════════════════
live = load("live.json")

_cfg = wh.config()
def _cfgval(key):
    if key not in _cfg or _cfg[key] in (None, ""):
        sys.exit("Warehouse config tab is missing key '%s' -- add it before building." % key)
    return _cfg[key]

_rate = _cfgval("loan_rate")
if isinstance(_rate, (int, float)):  # stored numeric; display like legacy "6.67%"
    _rate = "%.2f%%" % (_rate * 100 if _rate <= 1 else _rate)

def _year_series(mid, year):
    """Complete Jan..Dec list of monthly observations for a closed year."""
    mo = wh.monthly(mid, year)
    out = [mo.get(m) for m in range(1, 13)]
    if any(v is None for v in out):
        missing = ", ".join(MONTHS12[i] for i, v in enumerate(out) if v is None)
        sys.exit("Warehouse is missing %s %d observations for: %s" % (mid, year, missing))
    return out

static = {
    "constants": {
        "weekly_budget":     _cfgval("weekly_budget"),
        "annual_budget":     _cfgval("annual_budget"),
        "restricted_offset": _cfgval("restricted_offset"),
    },
    "loan_terms": {
        "lender":    _cfg.get("loan_lender") or "First State Bank",
        "rate":      _rate,
        "payment":   _cfgval("loan_payment"),
        "principal": _cfgval("loan_payment_principal"),
        "interest":  _cfgval("loan_payment_interest"),
    },
    "history_income":  {str(y): _year_series("op_income", y)  for y in (2022, 2023, 2024, 2025)},
    "history_expense": {str(y): _year_series("op_expense", y) for y in (2022, 2023, 2024, 2025)},
}

# Closed 2026 months from the warehouse. closed_through = latest 2026 month
# with a give_4100 row (give_4100 is only written once a month's books close;
# the open month's partial numbers stay in live.json).
_ACT_MIDS = {"giving4100": "give_4100", "op_income": "op_income",
             "op_expense": "op_expense", "personnel": "personnel_expense",
             "facilities": "facilities_expense"}
_g26 = wh.monthly("give_4100", 2026)
_closed_n = max(_g26) if _g26 else 0
_closed = {}
for _m in range(1, _closed_n + 1):
    _rec = {}
    for _field, _mid in _ACT_MIDS.items():
        _v = wh.monthly(_mid, 2026).get(_m)
        if _v is None:
            sys.exit("Warehouse is missing %s for closed month 2026-%02d." % (_mid, _m))
        _rec[_field] = _v
    _closed[MONTHS12[_m - 1]] = _rec
actuals = {"year": 2026,
           "closed_through": MONTHS12[_closed_n - 1] if _closed_n else None,
           "closed_months": _closed}

C = static["constants"]
WEEKLY_BUDGET = C["weekly_budget"]; ANNUAL_BUDGET = C["annual_budget"]; RESTR = C["restricted_offset"]
LT = static["loan_terms"]
RUN_DATE = live["run_date"]; RUN_WEEKDAY = live["run_weekday"]; DATA_THROUGH = live["data_through"]
WEEKS_YTD = live["weeks_ytd"]; RMI = live["reporting_month_index"]  # 1-based count of months Jan..reporting
# Guard: every month before the reporting month must be closed in the warehouse.
if _closed_n < RMI - 1:
    sys.exit("Warehouse closed 2026 months run only through %s, but live.json reports "
             "month index %d (%s). Promote the missing closed month(s) to the warehouse "
             "before building." % (MONTHS12[_closed_n - 1] if _closed_n else "(none)",
                                   RMI, live.get("reporting_month_name", "?")))
# Last-week giving window = the 7 days ending on the last Sunday (= DATA_THROUGH). Derived, never hardcoded.
_wk_end = datetime.strptime(DATA_THROUGH, "%B %d, %Y"); _wk_start = _wk_end - timedelta(days=6)
if _wk_start.month == _wk_end.month:
    WEEK_LABEL = "%s %d&ndash;%d" % (_wk_start.strftime("%b"), _wk_start.day, _wk_end.day)
else:
    WEEK_LABEL = "%s %d&ndash;%s %d" % (_wk_start.strftime("%b"), _wk_start.day, _wk_end.strftime("%b"), _wk_end.day)

# ---- Merge closed + current into 2026 monthly arrays (length = RMI) ----
def series(field):
    arr = [actuals["closed_months"][MONTHS12[i]][field] for i in range(RMI-1)]
    arr.append(live["current_month"][field])
    return arr
g26  = series("giving4100")
oi26 = series("op_income")
oe26 = series("op_expense")
pe26 = series("personnel")
fa26 = series("facilities")

ytd_giving = round(sum(g26),2); ytd_opinc = round(sum(oi26),2); ytd_opexp = round(sum(oe26),2)
ytd_pers   = round(sum(pe26),2); ytd_fac   = round(sum(fa26),2)
n_closed = RMI-1
avg_monthly_opexp = sum(oe26[:n_closed])/n_closed if n_closed else oe26[0]

# ---- KPIs ----
last_week_giving = live["last_week_giving"]
current_giving   = live["current_month"]["giving4100"]
bank = live["bank"]
# Unrestricted = UNRESTRICTED NET ASSETS = 3900 Net Unrestricted Funds + Net Revenue
# (YTD), read live from the QBO balance sheet each run (changed 2026-10-05).
# Equivalent identity: total equity - temporarily restricted - self-restricted.
# This nets out loan proceeds the capital-campaign fund deficit doesn't absorb;
# the old "bank - restricted_offset" (static Apr-2026 SOFP figure) counted them
# as free cash. Reserve months divide by the MONTHLY BUDGET (annual / 12), not
# trailing actual expense.
MONTHLY_BUDGET = ANNUAL_BUDGET / 12.0
_na = live.get("net_assets") or {}
if _na.get("unrestricted") is not None:
    UNR_BASIS = "net_assets"
    unrestricted = round(_na["unrestricted"], 2)
    unr_3900 = _na.get("unrestricted_funds_3900"); net_rev_ytd = _na.get("net_revenue_ytd")
    restricted_held = _na.get("designated_positive", RESTR)
else:
    UNR_BASIS = "cash_fallback"
    print("WARNING: live.json has no net_assets block -- falling back to bank - "
          "restricted_offset (stale config value). Refresh Step 2.", file=sys.stderr)
    unrestricted = round(bank - RESTR, 2); unr_3900 = net_rev_ytd = None
    restricted_held = RESTR
fund_balances = restricted_held                      # positive designated + SR fund balances
cash_less_funds = round(bank - fund_balances, 2)
loan_gap = round(cash_less_funds - unrestricted, 2)  # campaign loan cash not offset by the fund deficit
if UNR_BASIS == "net_assets":
    # Designated/Restricted card = everything in the bank that isn't unrestricted,
    # so Bank = Designated/Restricted + Unrestricted reconciles on the page (2026-10-06).
    restricted_held = round(bank - unrestricted, 2)
months_cash = unrestricted / MONTHLY_BUDGET
def _d0(x): return ("-$%s" % format(round(abs(x)), ",")) if x < 0 else ("$%s" % format(round(x), ","))
if UNR_BASIS == "net_assets":
    UNR_SUB = "Net assets: 3900 Unrestricted %s + YTD net revenue %s" % (_d0(unr_3900), _d0(net_rev_ytd))
    RESTR_SUB = "Fund balances %s + campaign loan cash %s" % (_d0(fund_balances), _d0(loan_gap))
    BANK_CAP = ("Total bank and fund balances live from the QuickBooks balance sheet; Designated / Restricted + Unrestricted = Total Bank. "
                "<strong>Unrestricted</strong> is unrestricted net assets &mdash; 3900 Net Unrestricted Funds plus year-to-date Net Revenue, "
                "i.e. total equity less every designated and self-restricted fund. "
                "<strong>Designated / Restricted</strong> is the rest of the bank: positive fund balances (%s) plus ~%s of First State loan proceeds "
                "not yet absorbed by the Capital Campaign fund deficit (net of small payables). That cash is borrowed for the campaign, not reserve. "
                "Reserve months = unrestricted &divide; monthly budget (%s annual &divide; 12)."
                % (_d0(fund_balances), _d0(loan_gap), _d0(ANNUAL_BUDGET)))
else:
    UNR_SUB = "Bank less restricted (fallback &mdash; net assets not pulled)"
    RESTR_SUB = "Configured offset (fallback &mdash; not live)"
    BANK_CAP = ("Total bank live from QuickBooks. <strong>Fallback basis this run:</strong> unrestricted = bank less the "
                "configured restricted offset (%s), because the balance-sheet net-asset figures were not refreshed. "
                "Reserve months = unrestricted &divide; monthly budget (%s annual &divide; 12)." % (_d0(RESTR), _d0(ANNUAL_BUDGET)))
loan_balance = live["loan_balance"]
loan_rate = LT["rate"]; loan_pay = LT["payment"]; loan_prin = LT["principal"]; loan_int = LT["interest"]

gh = live["giving_health"]
# `committed` is HOUSEHOLD-based (household_giving.py). Before 2026-08-12 it was
# individual donor records, which made this participation ratio divide individuals
# by households -- not a like-for-like comparison. Household basis fixes that.
committed = gh["committed"]; households = gh["households"]; participation = committed/households*100
committed_basis = gh.get("committed_basis", "individual")
committed_individuals = gh.get("committed_individuals")
if committed_basis == "household":
    basis_note = ("Committed households counts each giving household once, not each individual donor "
                  "record. Readings before August 12, 2026 were on an individual basis and ran higher "
                  "(currently %s individuals) &mdash; the step down is the change in definition, not a "
                  "drop in giving. Participation now compares households to households."
                  % (committed_individuals if committed_individuals else "~10% more"))
else:
    basis_note = ("Committed giving units count individual donor records; a couple who both give "
                  "counts twice. Participation therefore compares individuals to households.")
new_donors_year = gh["new_donors_year"]; new_donors_week = gh["new_donors_week"]
# Previous-month participation: distinct donors to 4100 last complete month / active households
prev_month_participants = gh.get("prev_month_participants")
prev_month_name = gh.get("prev_month_name", "last month")
if prev_month_participants:
    mo_participation = prev_month_participants/households*100
    part_n = "%.0f%%" % mo_participation
    part_s = "%d of %d households gave in %s" % (prev_month_participants, households, prev_month_name)
else:
    part_n = "%.0f%%" % participation
    part_s = "%d of %d committed households" % (committed, households)
# ── Attendance-based giving participation (the peer-benchmarkable number) ──
# The committed-household participation above divides households by households.
# That is internally coherent but has NO published peer benchmark, because the
# research all uses attenders as the denominator. Unique donors as a share of
# average weekly attendance is the metric peers actually publish, so it is the
# one leadership can benchmark externally.
#
# Benchmark band 35%-45%, recalibrated 2026-09-16 (was 40%-60%, which had been
# missed five years running and was not grounded in observed data). Published
# peer research puts consistent givers near 20%-27% of attenders; MCC's own
# 2022-2024 range was 38%-44%. So 35% = recover recent history while staying
# well above peer median, 45% = beat 2022's best-ever 44%.
# Keep this band in sync with build_vitals.py "Unique donors".
PART_GOAL_MIN, PART_GOAL_MAX = 35, 45
PART_YEARS = [2022, 2023, 2024, 2025, 2026]

def _pts(n, signed=True):
    """'+9 pts' / '-1 pt' -- singular when the rounded magnitude is exactly 1."""
    unit = "pt" if abs(round(n)) == 1 else "pts"
    return ("%+.0f %s" % (n, unit)) if signed else ("%.0f %s" % (abs(n), unit))

def _att_yearly_mean(year):
    """Attendance is stored as month-end monthly averages, so the annual figure
    must be averaged across the year -- never read off the Dec-31 row, which is
    December alone. Mirrors build_vitals._yearly_mean."""
    vals = [v for v in wh.monthly("att_avg_weekly", year).values() if v is not None]
    return (sum(vals)/len(vals)) if vals else None

# donors_unique is a COUNT over a window, so a year whose latest observation is
# not dated Dec 31 is a partial (YTD) count and is NOT comparable to a closed
# full year -- a half-year donor count divided by a full-year attendance average
# understates participation badly. Detect that from the observation date and
# label it rather than charting it as a peer of the closed years.
# (Durable fix: have household_giving.py emit a rolling-12-month donor count.)
_don_obs = {}
for _r in wh.observations():
    if _r["metric_id"] == "donors_unique" and _r["value"] is not None:
        _don_obs[int(_r["date"][:4])] = (_r["value"], _r["date"])   # date-sorted: last wins

part_rows = []          # (year, avg_attendance, unique_donors, pct, partial?)
for _y in PART_YEARS:
    _a = _att_yearly_mean(_y); _rec = _don_obs.get(_y)
    if _a and _rec:
        _dn, _d = _rec
        part_rows.append((_y, round(_a), int(round(_dn)), _dn/_a*100,
                          not _d.endswith("-12-31"), _d))

# Rolling-12-month donor count from household_giving.py. This is the preferred
# current reading: always a full 12 months, so it is directly comparable to a
# closed calendar year and needs no partial-year handling. When present it
# REPLACES the partial calendar-year row. If household_giving.py failed or is an
# older version, the key is absent and we fall back to the daggered partial row.
_ttm = gh.get("donors_ttm")
_ttm_win = gh.get("donors_ttm_window", "")
if _ttm and _ttm_win:
    _ttm_end = datetime.strptime(_ttm_win.split("..")[1], "%Y-%m-%d").date()
    _ttm_start = datetime.strptime(_ttm_win.split("..")[0], "%Y-%m-%d").date()
    # Attendance over the SAME trailing window: average the monthly att_avg_weekly
    # observations that fall inside it, spanning the calendar-year boundary.
    _av = []
    for _yy in {_ttm_start.year, _ttm_end.year}:
        for _m, _v in wh.monthly("att_avg_weekly", _yy).items():
            if _v is not None and _ttm_start <= date(_yy, _m, 1) <= _ttm_end:
                _av.append(_v)
    _att_ttm = (sum(_av)/len(_av)) if _av else None
    if _att_ttm:
        # Drop the partial calendar row; the TTM row supersedes it.
        part_rows = [r for r in part_rows if not r[4]]
        part_rows.append(("TTM", round(_att_ttm), int(_ttm), _ttm/_att_ttm*100,
                          False, _ttm_win))
        ttm_label = "%s &ndash; %s" % (_ttm_start.strftime("%b %Y"), _ttm_end.strftime("%b %Y"))
    else:
        ttm_label = None
else:
    ttm_label = None

closed_rows = [r for r in part_rows if not r[4]]
if closed_rows:
    # Headline on the last CLOSED year -- the only figure that can be judged
    # against the goal band. Partial current year is shown as context only.
    att_part_yr, att_avg, att_donors, att_part_cur = closed_rows[-1][:4]
    att_part_first = closed_rows[0][3]
    att_part_first_yr = closed_rows[0][0]
    att_part_n   = "%.0f%%" % att_part_cur
    att_part_col = "var(--green)" if att_part_cur >= PART_GOAL_MIN else "var(--red)"
    _pr = [r for r in part_rows if r[4]]
    if ttm_label:
        # Preferred path: the current reading is a full trailing 12 months.
        _prev = closed_rows[-2] if len(closed_rows) > 1 else None
        att_part_s = ("%s donors / %s attendance &middot; rolling 12 mo"
                      % (f"{att_donors:,}", f"{att_avg:,}"))
        att_partial_note = (
            "This is a <strong>rolling 12-month</strong> reading (%s), so it is a full year of giving "
            "and compares like-for-like with the closed calendar years &mdash; no partial-year caveat. "
            "It replaces the old calendar-year-to-date donor count, which understated participation "
            "whenever the dashboard ran mid-year." % ttm_label)
        if _prev:
            _mv = att_part_cur - _prev[3]
            att_partial_note += (" Versus %s (%.0f%%) the ratio is %s."
                                 % (_prev[0], _prev[3],
                                    "up " + _pts(_mv, signed=False) if _mv > 0.5 else
                                    "down " + _pts(_mv, signed=False) if _mv < -0.5 else "flat"))
    else:
        att_part_s = ("%s donors / %s attendance &middot; %s closed"
                      % (f"{att_donors:,}", f"{att_avg:,}", att_part_yr))
        if _pr:
            att_part_s += " &middot; %s YTD %.0f%% (partial)" % (_pr[-1][0], _pr[-1][3])
        att_partial_note = (
            "%s shows %s distinct donors through %s &mdash; a year-to-date count, not a full year, so it "
            "cannot be compared to the closed years above or judged against the goal band. It is already "
            "%.0f%% of all of %s's %s donors, so full-year %s is on track to land near or above last year."
            % (_pr[-1][0], f"{_pr[-1][2]:,}", _pr[-1][5], _pr[-1][2]/att_donors*100, att_part_yr,
               f"{att_donors:,}", _pr[-1][0]) if _pr else "")
else:
    att_part_cur = att_part_first = att_donors = att_avg = None
    att_part_yr = att_part_first_yr = PART_YEARS[0]
    att_part_n = "n/a"; att_part_s = "attendance/donor data unavailable"
    att_part_col = "var(--slate)"; att_partial_note = ""

# Caption basis note. Defined after att_part_yr so the fallback branch can name
# the closed year it fell back to.
if ttm_label:
    part_basis_note = (
        "The current reading is a <strong>rolling 12-month</strong> window (%s), computed directly "
        "from Planning Center Giving &mdash; a full year of giving, so it compares like-for-like with "
        "the closed calendar years and is judged against the goal. It replaces the calendar-year-to-date "
        "donor count previously shown here, which understated participation on any mid-year run. "
        "Closed years 2022&ndash;2025 come from the warehouse KPM series, so a small definitional "
        "difference between the two sources is possible; the rolling figure is the one to trust going forward."
        % ttm_label)
else:
    part_basis_note = (
        "&dagger; Rows marked with a dagger are <strong>year-to-date counts, not closed years</strong>, shown "
        "for context only &mdash; a part-year distinct-donor count over a full-year attendance average "
        "understates the ratio, so it is neither comparable to the closed years nor judgeable against the "
        "goal. The KPI card and the goal assessment both use the last closed year (%s). "
        "Rolling-12-month figures were unavailable on this run." % att_part_yr)

rt = live["retention"]
retained = rt["retained"]; lapsed = rt["lapsed"]; newly = rt["new"]; retention = rt["rate"]; prior_committed = rt["prior"]

ytd_budget = WEEKLY_BUDGET*WEEKS_YTD
budget_var = round(ytd_giving - ytd_budget,2)
budget_pct = ytd_giving/ytd_budget*100
avg_wk_giving = ytd_giving/WEEKS_YTD
inc_bar = ytd_giving/ANNUAL_BUDGET*100
exp_bar = ytd_opexp/ANNUAL_BUDGET*100
opinc_bar = ytd_opinc/ANNUAL_BUDGET*100
op_net = round(ytd_opinc - ytd_opexp, 2)          # >0 surplus, <0 deficit
op_ratio = ytd_opexp/ytd_opinc*100 if ytd_opinc else 0
pace = WEEKS_YTD/52*100

# ---- YTD Operating Expense vs Budget ----
# Basis: the approved ANNUAL spending plan prorated straight-line by weeks elapsed
# (same pace marker the bars already use). Both sides of the comparison stop at
# DATA_THROUGH, so a partial reporting month is matched by a partial budget.
# NOTE sign convention is the OPPOSITE of the giving section: for expense,
# actual < budget is FAVOURABLE. Never reuse the giving 'neg' styling here.
opexp_budget      = ANNUAL_BUDGET*WEEKS_YTD/52
opexp_budget_var  = round(ytd_opexp - opexp_budget, 2)   # <0 under budget (good), >0 over (bad)
opexp_budget_pct  = ytd_opexp/opexp_budget*100 if opexp_budget else 0
opexp_under       = opexp_budget_var <= 0
opexp_var_color   = "var(--green)" if opexp_under else "var(--red)"
opexp_var_word    = "under budget" if opexp_under else "over budget"
opexp_bar_color   = "var(--green)" if opexp_under else "var(--amber)"
opexp_pace_bar    = min(opexp_budget_pct, 100)           # cap fill width at the track
pers_ann = ytd_pers*52/WEEKS_YTD; pers_pct = pers_ann/ANNUAL_BUDGET*100
fac_ann  = ytd_fac*52/WEEKS_YTD;  fac_pct  = fac_ann/ANNUAL_BUDGET*100

rmp = live["ramp"]
card_mtd=rmp["card_mtd"]; card_mtd_n=rmp["card_mtd_n"]; card_7d=rmp["card_7d"]; card_7d_n=rmp["card_7d_n"]
ap_paid_mtd=rmp["ap_paid_mtd"]; ap_paid_n=rmp["ap_paid_n"]; ap_out=rmp["ap_out"]; ap_open_n=rmp["ap_open_n"]
card_over=rmp["card_over"]; bills_paid=rmp["bills_paid"]

inc = {int(y):v for y,v in static["history_income"].items()}
exp = {int(y):v for y,v in static["history_expense"].items()}
RMONTH = live["reporting_month_name"]

# ---- formatters: minus BEFORE dollar ----
def d(n):
    n=round(n); return ("-${:,}".format(abs(int(n)))) if n<0 else ("${:,}".format(int(n)))
def dc(n):
    return ("-${:,.2f}".format(abs(n))) if n<0 else ("${:,.2f}".format(n))

# ---- chart datasets (full 12-mo prior years; 2026 padded with null) ----
giving_2024 = inc[2024]; giving_2025 = inc[2025]; giving_2026 = g26 + [None]*(12-RMI)
exp_2024 = exp[2024]; exp_2025 = exp[2025]; exp_2026 = oe26 + [None]*(12-RMI)

# YoY (closed months only, apples-to-apples)
giv_yoy = (sum(g26[:n_closed])/sum(inc[2025][:n_closed])-1)*100
exp_yoy = (sum(oe26[:n_closed])/sum(exp[2025][:n_closed])-1)*100

# Monthly operating surplus/deficit across closed months (for the deficit-trend insight)
net_closed = [round(oi26[i]-oe26[i],2) for i in range(n_closed)]
ytd_net_closed = round(sum(net_closed),2)
first2 = round(sum(net_closed[:2])/2,2) if n_closed>=2 else net_closed[0]
last_closed_net = net_closed[-1]
best_closed_net = max(net_closed)

# ---- Insights engine: each rule reads THIS run's numbers, sets its own
#      severity (green/amber/red) from thresholds, and only surfaces the
#      framing the data supports. Sorted most-urgent first. ----
net_committed = newly - lapsed
def _dir(x, pos, neg):        # directional word by sign
    return pos if x >= 0 else neg
def _pct(x):                  # "up ~12%" / "down ~3%"
    return ("up ~%.0f%%" % x) if x >= 0 else ("down ~%.0f%%" % abs(x))

insights = []
def add(sev, label, title, body, sec):
    # sec = home section id; used to place non-headline items back into their section
    insights.append((sev, label, title, body, sec))

# --- Giving vs budget pace ---  [home: budget]
if budget_pct >= 100:
    add("green","Strength","Giving at or above budget",
        "Average weekly giving is %s vs the %s/week budget (%.0f%% of pace) &mdash; about %s/week ahead. YTD giving %s vs a %s budgeted pace."
        % (d(avg_wk_giving), d(WEEKLY_BUDGET), budget_pct, d(avg_wk_giving-WEEKLY_BUDGET), d(ytd_giving), d(ytd_budget)), "budget")
elif budget_pct >= 90:
    add("amber","Watch","Giving slightly behind budget",
        "Average weekly giving is %s vs the %s/week budget (%.0f%% of pace) &mdash; about %s/week behind. YTD giving %s vs a %s budgeted pace."
        % (d(avg_wk_giving), d(WEEKLY_BUDGET), budget_pct, d(avg_wk_giving-WEEKLY_BUDGET), d(ytd_giving), d(ytd_budget)), "budget")
else:
    add("red","Concern","Giving behind budget",
        "Average weekly giving is %s vs the %s/week budget (only %.0f%% of pace) &mdash; about %s/week behind. YTD giving %s trails the %s budgeted pace by %s."
        % (d(avg_wk_giving), d(WEEKLY_BUDGET), budget_pct, d(avg_wk_giving-WEEKLY_BUDGET), d(ytd_giving), d(ytd_budget), d(abs(budget_var))), "budget")

# --- Operating surplus / deficit (YTD Jan-RMONTH, matches section stat cards) ---  [home: opex]
if op_net >= 0:
    add("green","Strength","Operating surplus year-to-date",
        "Year-to-date (Jan&ndash;%s, %s partial through %s), operating income of %s exceeds expense of %s &mdash; a surplus of %s. Income sits at %.0f%% of the annual plan with %.0f%% of the year elapsed."
        % (RMONTH, RMONTH, DATA_THROUGH, d(ytd_opinc), d(ytd_opexp), d(op_net), opinc_bar, pace), "opex")
else:
    add("amber","Watch","Operating deficit year-to-date",
        "Year-to-date (Jan&ndash;%s, %s partial through %s), operating expense of %s exceeds income of %s &mdash; a deficit of %s. Income sits at %.0f%% of the annual plan with %.0f%% of the year elapsed, so receipts are trailing the spending pace."
        % (RMONTH, RMONTH, DATA_THROUGH, d(ytd_opexp), d(ytd_opinc), d(abs(op_net)), opinc_bar, pace), "opex")

# --- Expense growth vs giving growth (YoY, closed months) ---  [home: opex]
if exp_yoy - giv_yoy >= 8:
    add("red","Concern","Expenses outpacing giving",
        "Operating expenses are %s vs 2025 (Jan&ndash;%s) while giving is only %s &mdash; the widening gap is driving the operating shortfall."
        % (_pct(exp_yoy), MONTHS12[n_closed-1], _pct(giv_yoy)), "opex")
elif exp_yoy - giv_yoy >= 3:
    add("amber","Watch","Expenses growing faster than giving",
        "Operating expenses are %s vs 2025 (Jan&ndash;%s) while giving is %s &mdash; cost growth is running ahead of receipts."
        % (_pct(exp_yoy), MONTHS12[n_closed-1], _pct(giv_yoy)), "opex")
else:
    add("green","Strength","Expense growth contained",
        "Operating expenses are %s vs 2025 (Jan&ndash;%s), in line with or below giving growth (%s) &mdash; costs are not outrunning receipts."
        % (_pct(exp_yoy), MONTHS12[n_closed-1], _pct(giv_yoy)), "opex")

# --- Personnel as % of annual budget: 45-55% steady-state, 55-60% growth-investment band, >60% ceiling ---  [home: expense]
if pers_pct > 60:
    add("red","Concern","Personnel above growth ceiling",
        "Personnel annualizes to ~%.0f%% of budget &mdash; above the 60%% ceiling set for the growth season (steady-state guideline is 45&ndash;55%%). Even staffing ahead of growth, this is a structural pressure; watch that giving follows and reserves can fund the gap." % pers_pct, "expense")
elif pers_pct > 55:
    add("amber","Watch","Personnel elevated &mdash; growth investment",
        "Personnel annualizes to ~%.0f%% of budget &mdash; within the 55&ndash;60%% growth-investment band, above the 45&ndash;55%% steady-state guideline. Expected while staffing ahead of growth; watch that giving and attendance follow." % pers_pct, "expense")
elif pers_pct >= 45:
    add("green","Strength","Personnel within guideline",
        "Personnel annualizes to ~%.0f%% of budget &mdash; inside the 45&ndash;55%% steady-state range." % pers_pct, "expense")
else:
    add("green","Strength","Personnel below guideline",
        "Personnel annualizes to ~%.0f%% of budget &mdash; below the 45&ndash;55%% range, leaving room in the staffing envelope." % pers_pct, "expense")

# --- Facilities as % of annual budget (15-25% guideline) ---  [home: expense]
if fac_pct > 30:
    add("red","Concern","Facilities well above guideline",
        "Facilities annualize to ~%.0f%% of budget &mdash; well above the 15&ndash;25%% guideline." % fac_pct, "expense")
elif fac_pct > 25:
    add("amber","Watch","Facilities above guideline",
        "Facilities annualize to ~%.0f%% of budget &mdash; above the 15&ndash;25%% guideline; watch upcoming repair/utility cycles." % fac_pct, "expense")
elif fac_pct >= 15:
    add("green","Strength","Facilities in healthy range",
        "Facilities annualize to ~%.0f%% of budget &mdash; squarely inside the 15&ndash;25%% guideline." % fac_pct, "expense")
else:
    add("green","Strength","Facilities below guideline",
        "Facilities annualize to ~%.0f%% of budget &mdash; below the 15&ndash;25%% guideline." % fac_pct, "expense")

# --- Cash runway (months of unrestricted operating cash; 3-mo target) ---  [home: bank]
_gap_note = (" Designated / restricted includes ~%s of campaign loan cash the Capital Campaign fund deficit doesn&rsquo;t yet absorb &mdash; borrowed, not reserve."
             % d(loan_gap)) if (UNR_BASIS == "net_assets" and loan_gap > 1000) else ""
if months_cash >= 3:
    add("green","Strength","Healthy operating reserve",
        "Unrestricted net assets are %s &mdash; about %.1f months of the %s monthly budget, at or above the 3-month target.%s"
        % (d(unrestricted), months_cash, d(MONTHLY_BUDGET), _gap_note), "bank")
elif months_cash >= 1:
    add("amber","Watch","Lean operating reserve",
        "Unrestricted net assets are %s &mdash; about %.1f months of the %s monthly budget, under the 3-month target.%s"
        % (d(unrestricted), months_cash, d(MONTHLY_BUDGET), _gap_note), "bank")
else:
    add("red","Concern","Operating reserve under one month",
        "Unrestricted net assets are %s &mdash; under one month of the %s monthly budget (%.1f mo).%s"
        % (d(unrestricted), d(MONTHLY_BUDGET), months_cash, _gap_note), "bank")

# --- Donor retention & committed base ---  [home: retention]
if retention >= 80 and net_committed >= 0:
    add("green","Strength","Committed base holding",
        "Retention is %.1f%% (%d of %d prior committed households), with %d newly committed vs %d lapsed &mdash; a net change of %+d."
        % (retention, retained, prior_committed, newly, lapsed, net_committed), "retention")
elif retention >= 65:
    add("amber","Watch","Committed base eased",
        "Retention is %.1f%% (%d of %d prior committed households); %d lapsed vs %d newly committed &mdash; a net change of %+d, moving the base from %d to %d."
        % (retention, retained, prior_committed, lapsed, newly, net_committed, prior_committed, committed), "retention")
else:
    add("red","Concern","Committed base declining",
        "Retention has slipped to %.1f%% (%d of %d prior committed households); %d lapsed vs %d newly committed (net %+d)."
        % (retention, retained, prior_committed, lapsed, newly, net_committed), "retention")

# --- Healthy retention benchmark for a church ---  [home: retention]
if retention >= 70:
    add("green","Benchmark","Retention in the healthy range",
        "For a church our size, a healthy band for committed-household retention runs about 70&ndash;80%%+. The broader nonprofit sector averages ~69%% repeat-donor retention, and congregations typically run higher given recurring, rhythm-based giving. MCC's %.1f%% sits inside that healthy range; sustained readings below ~65%% would be the line to watch."
        % retention, "retention")
elif retention >= 65:
    add("amber","Benchmark","Retention near the low end of healthy",
        "A healthy band for a church's committed-household retention is roughly 70&ndash;80%%+ (the nonprofit sector averages ~69%% repeat-donor retention, and congregations usually run higher). MCC's %.1f%% is at the low end of healthy &mdash; still workable, but worth watching that it doesn't drift below ~65%%."
        % retention, "retention")
else:
    add("red","Benchmark","Retention below the healthy range",
        "A healthy band for a church's committed-household retention is roughly 70&ndash;80%%+ (the nonprofit sector averages ~69%% repeat-donor retention). MCC's %.1f%% is below that range, which points to committed households lapsing faster than a healthy base should &mdash; worth a focused re-engagement effort."
        % retention, "retention")

# --- Attendance-based participation vs peer benchmark ---  [home: giving_health]
# Judged on CLOSED years only. The current year's donor count is year-to-date and
# a part-year count over a full-year attendance average understates the ratio.
if closed_rows:
    _period = ("the rolling 12 months to %s" % DATA_THROUGH) if ttm_label else ("%s" % att_part_yr)
    if att_part_cur >= PART_GOAL_MIN:
        add("green","Strength","Giving participation inside the benchmark",
            "%s of %s average weekly attenders gave over %s &mdash; <strong>%.0f%%</strong>, inside the %d&ndash;%d%% goal. "
            "Published peer research puts consistent givers near 20&ndash;27%% of attenders, so MCC sits well above peer median. %s"
            % (f"{att_donors:,}", f"{att_avg:,}", _period, att_part_cur, PART_GOAL_MIN, PART_GOAL_MAX,
               att_partial_note), "giving_health")
    else:
        add("amber" if att_part_cur >= PART_GOAL_MIN-8 else "risk","Watch","Giving participation below benchmark",
            "Over %s, %s of %s average weekly attenders gave: <strong>%.0f%%</strong>, "
            "%s under the %d%% floor and down from %.0f%% in %s. Attendance grew across those years while the donor "
            "count did not, so the ratio diluted: that points to an assimilation-to-generosity gap rather than a drop in "
            "generosity among existing givers. Peer research puts consistent givers near 20&ndash;27%% of attenders, so MCC "
            "remains above peer median. %s"
            % (_period, f"{att_donors:,}", f"{att_avg:,}", att_part_cur,
               _pts(PART_GOAL_MIN-att_part_cur, signed=False),
               PART_GOAL_MIN, att_part_first, att_part_first_yr, att_partial_note), "giving_health")

# --- New givers (positive signal, only when there is activity) ---  [home: giving_health]
if new_donors_week > 0:
    add("green","Strength","New givers this week",
        "%d first-time giver(s) in the last 7 days; %d new donors to 4100 year-to-date." % (new_donors_week, new_donors_year), "giving_health")

# --- Seasonality context — only during the summer dip (Jun-Aug) ---  [home: monthly]
if RMI in (6,7,8):
    add("green","Strength","Summer seasonality",
        "Summer giving typically dips (Jun&ndash;Aug) before the December year-end surge &mdash; some softness now is consistent with the normal calendar.", "monthly")

# Rank most-urgent first; the 3 most important headline Key Insights, the rest fall to their home sections
_sev_order = {"red":0,"amber":1,"green":2}
insights.sort(key=lambda x: _sev_order[x[0]])
key_insights = insights[:3]
rest_insights = insights[3:]

# ---- table/insight builders ----
def cmp_table(arr2026, hist):
    rows=""
    for yr in (2022,2023,2024,2025):
        cells="".join("<td>%s</td>"%d(hist[yr][i]) for i in range(RMI))
        rows+="<tr><th>%d</th>%s<td class='tot'>%s</td></tr>"%(yr,cells,d(sum(hist[yr][:RMI])))
    cells="".join("<td>%s</td>"%d(arr2026[i]) for i in range(RMI))
    rows+="<tr class='cur'><th>2026</th>%s<td class='tot'>%s</td></tr>"%(cells,d(sum(arr2026)))
    return rows

def th_months():
    return "".join("<th>%s</th>"%MONTHS12[i] for i in range(RMI))

def part_table():
    """5-year attendance-based giving participation. Partial (YTD) years are
    greyed and excluded from the goal comparison -- a part-year donor count over
    a full-year attendance average is not comparable to a closed year."""
    rows = ""
    for yr,att,dn,pct,partial,obs_date in part_rows:
        if partial:
            rows += ("<tr class='cur'><th>%s &dagger;</th><td>%s</td><td>%s</td>"
                     "<td style='color:var(--muted);font-weight:900'>%.0f%%</td>"
                     "<td style='color:var(--muted)'>partial year &mdash; not comparable</td></tr>"
                     % (yr, f"{att:,}", f"{dn:,}", pct))
        else:
            col  = "var(--green)" if pct >= PART_GOAL_MIN else "var(--red)"
            vs   = pct - PART_GOAL_MIN
            vs_s = _pts(vs) if abs(vs) >= 0.5 else "at floor"
            is_ttm = (yr == "TTM")
            label  = ("Rolling 12 mo<div style='font-weight:400;color:var(--muted);font-size:11px'>%s</div>"
                      % ttm_label) if is_ttm else str(yr)
            rows += ("<tr%s><th>%s</th><td>%s</td><td>%s</td>"
                     "<td style='color:%s;font-weight:900'>%.0f%%</td><td>%s</td></tr>"
                     % (" class='cur'" if is_ttm else "", label, f"{att:,}", f"{dn:,}",
                        col, pct, vs_s))
    return rows

def insight_items(items):
    out=""
    for sev,label,title,body,sec in items:
        out+=("<div class='ins ins-%s'><div class='ins-h'><span class='dot dot-%s'></span>"
              "<span class='ins-t'>%s</span><span class='ins-tag tag-%s'>%s</span></div>"
              "<div class='ins-b'>%s</div></div>")%(sev,sev,title,sev,label,body)
    return out

def section_insights(sec):
    # Render the non-headline insights whose home is this section (empty if none / all headlined)
    items=[i for i in rest_insights if i[4]==sec]
    if not items: return ""
    return "<div style='margin-top:6px'>%s</div>" % insight_items(items)

def card_over_rows():
    if not card_over: return "<tr><td colspan='5' class='none'>None over $500 this week</td></tr>"
    return "".join("<tr><td>%s</td><td>%s</td><td>%s</td><td class='ldesc'>%s</td><td class='amt'>%s</td></tr>"%(r[0],r[1],r[2],r[3] or "&mdash;",dc(r[4])) for r in card_over)

def bills_rows():
    if not bills_paid: return "<tr><td colspan='4' class='none'>No bills paid this week</td></tr>"
    return "".join("<tr><td>%s</td><td>%s</td><td class='ldesc'>%s</td><td class='amt'>%s</td></tr>"%(r[0],r[1],r[2] or "&mdash;",dc(r[3])) for r in bills_paid)


# ---- Quarterly comparison (added 2026-12-17) ----
# Operating-income basis for every year: the warehouse only holds monthly
# op_income for 2022-2025 (no 4100 split), so 2026 uses op_income too to keep
# it apples-to-apples. 2026 4100 giving is shown as a reference row.
Q_YEARS = (2022, 2023, 2024, 2025)
Q_CUR = (RMI - 1) // 3                      # 0-based index of the open quarter
def _qsum(arr, q):
    vals = arr[q*3:q*3+3]
    return round(sum(v for v in vals if v is not None), 2) if vals else None
q_hist = {yr: [_qsum(inc[yr], q) for q in range(4)] for yr in Q_YEARS}
q_26   = [_qsum(oi26, q) if q <= Q_CUR else None for q in range(4)]
q_26g  = [_qsum(g26, q)  if q <= Q_CUR else None for q in range(4)]
def _qpct(a, b):
    return None if (a is None or not b) else (a / b - 1) * 100
_qn = "Q%d" % (Q_CUR + 1)
_q_prev_full = q_hist[2025][Q_CUR]
_q_share = (q_26[Q_CUR] / _q_prev_full * 100) if _q_prev_full else None
_q_best_prior = max(q_hist[yr][Q_CUR] for yr in Q_YEARS)
if Q_CUR >= 1:
    _lq = Q_CUR - 1
    _lq_yoy = _qpct(q_26[_lq], q_hist[2025][_lq])
    q_callout = ("Q%d 2026 finished %s vs Q%d 2025. " % (_lq + 1, _pct(_lq_yoy), _lq + 1))
else:
    q_callout = ""
q_callout += ("%s to date (through %s) is %s &mdash; %.0f%% of %s 2025's full %s%s." %
              (_qn, DATA_THROUGH, d(q_26[Q_CUR]), _q_share or 0, _qn, d(_q_prev_full),
               ", already above every prior full " + _qn + " since 2022" if q_26[Q_CUR] > _q_best_prior else ""))

def q_table():
    rows = ""
    for yr in Q_YEARS:
        cells = "".join("<td>%s</td>" % d(v) for v in q_hist[yr])
        rows += "<tr><th>%d</th>%s<td class='tot'>%s</td></tr>" % (yr, cells, d(sum(q_hist[yr])))
    cells = ""
    for q in range(4):
        v = q_26[q]
        cells += ("<td>&mdash;</td>" if v is None else
                  "<td>%s%s</td>" % (d(v), " &dagger;" if q == Q_CUR else ""))
    rows += "<tr class='cur'><th>2026</th>%s<td class='tot'>%s</td></tr>" % (cells, d(sum(v for v in q_26 if v is not None)))
    cells = ""
    for q in range(4):
        if q < Q_CUR:
            p = _qpct(q_26[q], q_hist[2025][q])
            col = "var(--green)" if p >= 0 else "var(--red)"
            cells += "<td style='color:%s;font-weight:700'>%s%.0f%%</td>" % (col, "+" if p >= 0 else "&minus;", abs(p))
        elif q == Q_CUR:
            cells += "<td style='color:var(--muted)'>%.0f%% so far</td>" % (_q_share or 0)
        else:
            cells += "<td>&mdash;</td>"
    rows += "<tr><th style='font-weight:700;color:var(--muted)'>2026 vs 2025</th>%s<td class='tot'></td></tr>" % cells
    cells = "".join("<td style='color:var(--muted)'>%s</td>" % ("&mdash;" if v is None else d(v)) for v in q_26g)
    rows += ("<tr><th style='font-weight:700;color:var(--muted)'>2026 giving (4100)</th>%s"
             "<td class='tot' style='color:var(--muted)'>%s</td></tr>" % (cells, d(sum(v for v in q_26g if v is not None))))
    return rows

ds = lambda a: json.dumps(a)
labels = json.dumps(MONTHS12)

html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>MCC Finance Team Dashboard</title>
<link rel="icon" type="image/png" href="favicon.png">
<link rel="apple-touch-icon" href="favicon.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Lato:wght@400;700;900&display=swap" rel="stylesheet">
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"></script>
<style>
:root{{--slate:#343A44;--bg:#F2F2F2;--card:#fff;--ink:#23272e;--muted:#6b7280;--line:#e3e5ea;--red:#DC2626;--green:#2F8F5B;--amber:#C8842A;--chart:#4C5564;}}
*{{box-sizing:border-box;}}
body{{margin:0;background:var(--bg);font-family:'Lato',system-ui,Arial,sans-serif;color:var(--ink);}}
.wrap{{max-width:1180px;margin:0 auto;padding:0 28px;}}
header{{position:relative;background:var(--slate);overflow:hidden;}}
header::before{{content:"";position:absolute;inset:0;background:url('https://storage1.snappages.site/VCFHFT/assets/images/21064405_1024x1024_2500.png');background-size:620px;opacity:.065;}}
.hdr-inner{{position:relative;max-width:1180px;margin:0 auto;padding:26px 28px;display:flex;justify-content:space-between;align-items:center;gap:20px;flex-wrap:wrap;}}
.brand{{display:flex;align-items:center;gap:18px;}}
.brand img{{height:42px;}}
header h1{{font-weight:900;text-transform:uppercase;letter-spacing:-.02em;color:#fff;margin:0;font-size:26px;line-height:1.05;}}
header .sub{{text-transform:uppercase;letter-spacing:.1em;font-size:11px;font-weight:700;color:#fff;opacity:.72;margin-top:5px;}}
.hdr-meta{{text-align:right;color:#fff;opacity:.85;font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.06em;line-height:1.6;}}
section{{padding:26px 0 4px;}}
h2{{font-weight:900;text-transform:uppercase;letter-spacing:.01em;color:var(--slate);font-size:18px;margin:18px 0 14px;}}
.eyebrow{{font-weight:700;text-transform:uppercase;letter-spacing:.1em;color:var(--muted);font-size:11px;}}
.grid{{display:grid;gap:16px;}}
.g4{{grid-template-columns:repeat(4,1fr);}}
.g5{{grid-template-columns:repeat(5,1fr);}}
.g6{{grid-template-columns:repeat(6,1fr);}}
@media(max-width:900px){{.g4,.g5,.g6{{grid-template-columns:repeat(2,1fr);}}}}
@media(max-width:560px){{.g4,.g5,.g6{{grid-template-columns:1fr;}}}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 18px 16px;box-shadow:0 1px 2px rgba(20,24,31,.04);}}
.kpi-l{{font-weight:700;text-transform:uppercase;letter-spacing:.08em;color:var(--muted);font-size:11px;margin-bottom:8px;}}
.kpi-n{{font-weight:900;color:var(--slate);font-size:30px;line-height:1;}}
.kpi-s{{color:var(--muted);font-size:12px;margin-top:7px;line-height:1.4;}}
.panel{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px 22px;box-shadow:0 1px 2px rgba(20,24,31,.04);}}
.legend{{display:flex;gap:16px;flex-wrap:wrap;font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);margin-bottom:14px;}}
.legend span{{display:inline-flex;align-items:center;gap:6px;}}
.sw{{width:11px;height:11px;border-radius:3px;display:inline-block;}}
.ins{{border-left:4px solid var(--line);padding:11px 14px;margin:9px 0;background:#fafbfc;border-radius:0 8px 8px 0;}}
.ins-red{{border-left-color:var(--red);}}.ins-amber{{border-left-color:var(--amber);}}.ins-green{{border-left-color:var(--green);}}
.ins-h{{display:flex;align-items:center;gap:9px;}}
.dot{{width:9px;height:9px;border-radius:50%;}}.dot-red{{background:var(--red);}}.dot-amber{{background:var(--amber);}}.dot-green{{background:var(--green);}}
.ins-t{{font-weight:900;color:var(--slate);font-size:13.5px;text-transform:uppercase;letter-spacing:.02em;}}
.ins-tag{{margin-left:auto;font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.08em;padding:2px 8px;border-radius:20px;color:#fff;}}
.tag-red{{background:var(--red);}}.tag-amber{{background:var(--amber);}}.tag-green{{background:var(--green);}}
.ins-b{{color:var(--ink);font-size:13px;line-height:1.5;margin-top:5px;}}
.cap{{color:var(--muted);font-size:11.5px;line-height:1.5;margin-top:12px;}}
.stat4{{display:grid;grid-template-columns:repeat(4,1fr);gap:0;border:1px solid var(--line);border-radius:10px;overflow:hidden;margin-bottom:16px;}}
.stat4 div{{padding:14px 16px;border-right:1px solid var(--line);}}
.stat4 div:last-child{{border-right:none;}}
.stat-l{{font-weight:700;text-transform:uppercase;letter-spacing:.07em;color:var(--muted);font-size:10.5px;}}
.stat-n{{font-weight:900;color:var(--slate);font-size:22px;margin-top:6px;}}
.neg{{color:var(--red);}}
.bar-wrap{{margin:14px 0;}}
.bar-row{{display:flex;align-items:center;gap:12px;margin:9px 0;}}
.bar-lab{{width:150px;font-weight:700;font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted);}}
.bar-track{{flex:1;position:relative;height:20px;background:#eef0f3;border-radius:6px;overflow:hidden;}}
.bar-fill{{position:absolute;left:0;top:0;bottom:0;border-radius:6px;}}
.bar-pace{{position:absolute;top:-3px;bottom:-3px;width:2px;background:var(--slate);}}
.bar-val{{width:150px;text-align:right;font-weight:900;color:var(--slate);font-size:13px;}}
.chartbox{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px;box-shadow:0 1px 2px rgba(20,24,31,.04);}}
.callout{{color:var(--muted);font-size:12.5px;margin:-6px 0 14px;}}
table.cmp{{width:100%;border-collapse:collapse;font-size:12.5px;background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:hidden;}}
table.cmp th,table.cmp td{{padding:9px 10px;text-align:right;border-bottom:1px solid var(--line);}}
table.cmp thead th{{background:var(--slate);color:#fff;font-weight:700;text-transform:uppercase;letter-spacing:.05em;font-size:11px;}}
table.cmp thead th:first-child,table.cmp tbody th{{text-align:left;}}
table.cmp tbody th{{font-weight:900;color:var(--slate);}}
table.cmp tr.cur{{background:#eef2f6;}}
table.cmp tr.cur th,table.cmp tr.cur td{{font-weight:900;}}
table.cmp td.tot{{border-left:1px solid var(--line);font-weight:900;color:var(--slate);}}
table.ramp{{width:100%;border-collapse:collapse;font-size:12.5px;background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:hidden;}}
table.ramp th,table.ramp td{{padding:9px 12px;border-bottom:1px solid var(--line);text-align:left;}}
table.ramp thead th{{background:var(--slate);color:#fff;font-weight:700;text-transform:uppercase;letter-spacing:.05em;font-size:11px;}}
table.ramp td.amt{{text-align:right;font-weight:700;}}
table.ramp td.ldesc{{color:var(--muted);}}
table.ramp td.none{{text-align:center;color:var(--muted);font-style:italic;}}
footer{{margin-top:34px;padding:26px 0 36px;border-top:1px solid var(--line);color:var(--muted);font-size:12px;text-align:center;line-height:1.7;}}
footer a{{color:var(--slate);font-weight:700;text-decoration:none;}}
</style>
</head>
<body>
<header>
  <div class="hdr-inner">
    <div class="brand">
      <img src="https://storage1.snappages.site/VCFHFT/assets/images/22645050_962x358_500.png" alt="Maple City Chapel">
      <div>
        <h1>Finance Team Dashboard</h1>
        <div class="sub">General Fund &middot; Operating figures only (excl. designated)</div>
      </div>
    </div>
    <div class="hdr-meta">Week of {RUN_DATE}<br>Data through {DATA_THROUGH}</div>
  </div>
</header>
<div class="wrap">

<section>
  <div class="grid g5">
    <div class="card"><div class="kpi-l">Last Week's Giving</div><div class="kpi-n">{d(last_week_giving)}</div><div class="kpi-s">Week of {WEEK_LABEL} &middot; QBO 4100</div></div>
    <div class="card"><div class="kpi-l">{RMONTH} Giving</div><div class="kpi-n">{d(current_giving)}</div><div class="kpi-s">Month to date (through {DATA_THROUGH})</div></div>
    <div class="card"><div class="kpi-l">YTD Giving</div><div class="kpi-n">{d(ytd_giving)}</div><div class="kpi-s">Jan&ndash;{RMONTH} &middot; sum of 4100</div></div>
    <div class="card"><div class="kpi-l">YTD Operating Income</div><div class="kpi-n">{d(ytd_opinc)}</div><div class="kpi-s">Jan&ndash;{RMONTH} &middot; total operating revenue</div></div>
    <div class="card"><div class="kpi-l">YTD Operating Expense</div><div class="kpi-n">{d(ytd_opexp)}</div><div class="kpi-s">Jan&ndash;{RMONTH} &middot; total operating expense</div></div>
  </div>
</section>

<section>
  <h2>Key Insights &amp; Watch Items</h2>
  <div class="panel">
    <div class="legend"><span><span class="sw" style="background:var(--green)"></span>Strength</span><span><span class="sw" style="background:var(--amber)"></span>Watch</span><span><span class="sw" style="background:var(--red)"></span>Concern</span></div>
    {insight_items(key_insights)}
    <div class="cap">The three most important items this week, ranked by urgency; the rest appear within their own sections below. Internal trend analysis from QBO, Planning Center &amp; Ramp through {DATA_THROUGH}. Benchmarks (personnel 45&ndash;55%, facilities 15&ndash;25%, 1&ndash;3 months cash) are general guidelines &mdash; confirm major decisions with your CPA or finance committee.</div>
  </div>
</section>

<section>
  <h2>YTD Giving vs Budget</h2>
  <div class="panel">
    <div class="stat4">
      <div><div class="stat-l">YTD Actual Giving</div><div class="stat-n">{d(ytd_giving)}</div></div>
      <div><div class="stat-l">YTD Budget ({WEEKS_YTD} wks)</div><div class="stat-n">{d(ytd_budget)}</div></div>
      <div><div class="stat-l">Variance</div><div class="stat-n neg">{d(budget_var)}</div></div>
      <div><div class="stat-l">% of YTD Budget</div><div class="stat-n">{budget_pct:.0f}%</div></div>
    </div>
    <div class="bar-wrap">
      <div class="bar-row"><div class="bar-lab">Giving vs Annual</div><div class="bar-track"><div class="bar-fill" style="width:{inc_bar:.1f}%;background:var(--green)"></div><div class="bar-pace" style="left:{pace:.1f}%"></div></div><div class="bar-val">{d(ytd_giving)} &middot; {inc_bar:.0f}%</div></div>
      <div class="bar-row"><div class="bar-lab">Expense vs Annual</div><div class="bar-track"><div class="bar-fill" style="width:{exp_bar:.1f}%;background:var(--chart)"></div><div class="bar-pace" style="left:{pace:.1f}%"></div></div><div class="bar-val">{d(ytd_opexp)} &middot; {exp_bar:.0f}%</div></div>
    </div>
    {section_insights('budget')}
  </div>
</section>

<section>
  <h2>Monthly Giving &mdash; 2026 vs Prior Years</h2>
  <div class="callout">Giving Jan&ndash;{MONTHS12[n_closed-1]} is up ~{giv_yoy:.0f}% vs 2025; {RMONTH} shown partial (through {DATA_THROUGH}).</div>
  <div class="chartbox"><canvas id="givingChart" height="120"></canvas></div>
  {section_insights('monthly')}
</section>

<section>
  <h2>Quarterly Giving &mdash; 2026 vs Prior Years</h2>
  <div class="callout">{q_callout}</div>
  <div class="chartbox"><canvas id="quarterChart" height="110"></canvas></div>
  <table class="cmp" style="margin-top:14px"><thead><tr><th>Year</th><th>Q1</th><th>Q2</th><th>Q3</th><th>Q4</th><th>Total</th></tr></thead>
  <tbody>{q_table()}</tbody></table>
  <div class="cap">Operating income by calendar quarter, the same basis for every year (2022&ndash;2025 from PowerChurch, 2026 from QuickBooks Online) &mdash; prior years are only available at that level, and giving is roughly 97% of it. The 2026 giving (4100) row is shown for reference. &dagger; {_qn} 2026 is partial, through {DATA_THROUGH}; most December giving typically arrives in the last two weeks, so a partial Q4 understates the full quarter.</div>
</section>

<section>
  <h2>Giving Health</h2>
  <div class="grid g5">
    <div class="card"><div class="kpi-l">Committed Households</div><div class="kpi-n">{committed}</div><div class="kpi-s">Gave &gt;$200 to 4100 &middot; trailing 12 mo</div></div>
    <div class="card"><div class="kpi-l">Participation</div><div class="kpi-n">{part_n}</div><div class="kpi-s">{part_s}</div></div>
    <div class="card"><div class="kpi-l">Donors / Attendance</div><div class="kpi-n" style="color:{att_part_col}">{att_part_n}</div><div class="kpi-s">{att_part_s} &middot; goal {PART_GOAL_MIN}&ndash;{PART_GOAL_MAX}%</div></div>
    <div class="card"><div class="kpi-l">New Donors to 4100</div><div class="kpi-n">{new_donors_year}</div><div class="kpi-s">This year</div></div>
    <div class="card"><div class="kpi-l">New Donors This Week</div><div class="kpi-n">{new_donors_week}</div><div class="kpi-s">First-time givers, last 7 days</div></div>
  </div>
  {section_insights('giving_health')}
  <div class="cap">{basis_note}</div>

  <h3 style="margin:22px 0 10px;font-size:14px;color:var(--slate);text-transform:uppercase;letter-spacing:.05em">Giving Participation vs Attendance &mdash; 5-Year Trend</h3>
  <table class="cmp"><thead><tr><th>Year</th><th>Avg Attendance</th><th>Unique Donors</th><th>% of Attendance</th><th>vs {PART_GOAL_MIN}% Floor</th></tr></thead>
  <tbody>{part_table()}</tbody></table>
  <div class="cap">Unique donors as a share of average weekly in-person attendance &mdash; the participation measure published peer research uses, so it is externally benchmarkable (the committed-household figure above is not). Goal band <strong>{PART_GOAL_MIN}&ndash;{PART_GOAL_MAX}%</strong>, recalibrated September 2026 from the former 40&ndash;60%: peer studies put consistent givers near 20&ndash;27% of attenders, and MCC's own 2022&ndash;2024 range was 38&ndash;44%, so 35% recovers recent history while staying above peer median and 45% beats MCC's best year. {part_basis_note} Note this measure counts <em>individual donors giving any amount</em>, which is a different population from the committed-household count above (<em>households</em> giving <em>more than $200</em>) &mdash; the two will never match. Attendance from the MCC Data Warehouse (same series as the vitals dashboard).</div>
</section>

<section>
  <h2>Donor Retention</h2>
  <div class="grid g4">
    <div class="card"><div class="kpi-l">Retained</div><div class="kpi-n" style="color:var(--green)">{retained}</div><div class="kpi-s">Committed households, both 12-mo windows</div></div>
    <div class="card"><div class="kpi-l">Lapsed</div><div class="kpi-n" style="color:var(--red)">{lapsed}</div><div class="kpi-s">Committed prior, not now</div></div>
    <div class="card"><div class="kpi-l">Newly Committed</div><div class="kpi-n">{newly}</div><div class="kpi-s">New committed households this window</div></div>
    <div class="card"><div class="kpi-l">Retention Rate</div><div class="kpi-n" style="color:var(--green)">{retention:.1f}%</div><div class="kpi-s">of {prior_committed} prior committed households</div></div>
  </div>
  {section_insights('retention')}
  <div class="cap">Committed household = a household that gave &gt;$200 cumulatively to Tithe/Offering (trailing 12 mo). Rolling 12 months vs. the prior 12; net committed change {newly-lapsed}. Live from Planning Center Giving.</div>
</section>

<section>
  <h2>Operating Income vs Expense</h2>
  <div class="panel">
    <div class="stat4">
      <div><div class="stat-l">YTD Operating Income</div><div class="stat-n">{d(ytd_opinc)}</div></div>
      <div><div class="stat-l">YTD Operating Expense</div><div class="stat-n">{d(ytd_opexp)}</div></div>
      <div><div class="stat-l">Operating Surplus / (Deficit)</div><div class="stat-n {'neg' if op_net<0 else ''}">{d(op_net)}</div></div>
      <div><div class="stat-l">Expense-to-Income</div><div class="stat-n">{op_ratio:.0f}%</div></div>
    </div>
    <div class="bar-wrap">
      <div class="bar-row"><div class="bar-lab">Income vs Annual</div><div class="bar-track"><div class="bar-fill" style="width:{opinc_bar:.1f}%;background:var(--green)"></div><div class="bar-pace" style="left:{pace:.1f}%"></div></div><div class="bar-val">{d(ytd_opinc)} &middot; {opinc_bar:.0f}%</div></div>
      <div class="bar-row"><div class="bar-lab">Expense vs Annual</div><div class="bar-track"><div class="bar-fill" style="width:{exp_bar:.1f}%;background:var(--chart)"></div><div class="bar-pace" style="left:{pace:.1f}%"></div></div><div class="bar-val">{d(ytd_opexp)} &middot; {exp_bar:.0f}%</div></div>
    </div>
    {section_insights('opex')}
    <div class="cap">Operating income = total operating revenue (4000s); operating expense = total expenditures (5000&ndash;6000s). Excludes designated/restricted funds and loan service. Year pace marker shows {WEEKS_YTD} of 52 weeks elapsed.</div>
  </div>
</section>

<section>
  <h2>Operating Income Comparison</h2>
  <table class="cmp"><thead><tr><th>Year</th>{th_months()}<th>Total</th></tr></thead>
  <tbody>{cmp_table(oi26, inc)}</tbody></table>
  <div class="cap">2022&ndash;2025 from PowerChurch; 2026 from QuickBooks Online. {RMONTH} 2026 is partial (through {DATA_THROUGH}).</div>
</section>

<section>
  <h2>YTD Operating Expense vs Budget</h2>
  <div class="panel">
    <div class="stat4">
      <div><div class="stat-l">YTD Actual Expense</div><div class="stat-n">{d(ytd_opexp)}</div></div>
      <div><div class="stat-l">YTD Budget ({WEEKS_YTD} wks)</div><div class="stat-n">{d(opexp_budget)}</div></div>
      <div><div class="stat-l">Variance</div><div class="stat-n" style="color:{opexp_var_color}">{d(opexp_budget_var)}</div></div>
      <div><div class="stat-l">% of YTD Budget</div><div class="stat-n" style="color:{opexp_var_color}">{opexp_budget_pct:.0f}%</div></div>
    </div>
    <div class="bar-wrap">
      <div class="bar-row"><div class="bar-lab">Expense vs YTD Budget</div><div class="bar-track"><div class="bar-fill" style="width:{opexp_pace_bar:.1f}%;background:{opexp_bar_color}"></div><div class="bar-pace" style="left:100%"></div></div><div class="bar-val">{d(ytd_opexp)} &middot; {opexp_budget_pct:.0f}%</div></div>
      <div class="bar-row"><div class="bar-lab">Expense vs Annual</div><div class="bar-track"><div class="bar-fill" style="width:{exp_bar:.1f}%;background:var(--chart)"></div><div class="bar-pace" style="left:{pace:.1f}%"></div></div><div class="bar-val">{d(ytd_opexp)} &middot; {exp_bar:.0f}%</div></div>
    </div>
    {section_insights('opex_budget')}
    <div class="cap">Spending is running {d(abs(opexp_budget_var))} {opexp_var_word} at week {WEEKS_YTD}. YTD budget prorates the {d(ANNUAL_BUDGET)} annual plan straight-line across {WEEKS_YTD} of 52 weeks; the marker on the first bar is that 100% YTD target. Unlike the giving section, spending <em>below</em> budget is favourable. Straight-line proration assumes an even spend pace &mdash; irregular items (insurance, capital work, seasonal ministry) can shift a month without signalling a trend, and {RMONTH} is partial through {DATA_THROUGH}.</div>
  </div>
</section>

<section>
  <h2>Operating Expense &mdash; 2026 vs Prior Years</h2>
  <div class="callout">Operating expenses Jan&ndash;{MONTHS12[n_closed-1]} are up ~{exp_yoy:.0f}% vs 2025; {RMONTH} shown partial (through {DATA_THROUGH}).</div>
  <div class="chartbox"><canvas id="expenseChart" height="120"></canvas></div>
  {section_insights('expense')}
</section>

<section>
  <h2>Operating Expense Comparison</h2>
  <table class="cmp"><thead><tr><th>Year</th>{th_months()}<th>Total</th></tr></thead>
  <tbody>{cmp_table(oe26, exp)}</tbody></table>
  <div class="cap">2022&ndash;2025 from PowerChurch; 2026 from QuickBooks Online. {RMONTH} 2026 is partial (through {DATA_THROUGH}).</div>
</section>

<section>
  <h2>Bank Balance</h2>
  <div class="grid g4">
    <div class="card"><div class="kpi-l">Total Bank Balance</div><div class="kpi-n">{d(bank)}</div><div class="kpi-s">All accounts &middot; as of {DATA_THROUGH}</div></div>
    <div class="card"><div class="kpi-l">Designated / Restricted</div><div class="kpi-n">{d(restricted_held)}</div><div class="kpi-s">{RESTR_SUB}</div></div>
    <div class="card"><div class="kpi-l">Unrestricted</div><div class="kpi-n">{d(unrestricted)}</div><div class="kpi-s">{UNR_SUB}</div></div>
    <div class="card"><div class="kpi-l">Operating Reserve</div><div class="kpi-n">{months_cash:.1f} mo</div><div class="kpi-s">Unrestricted &divide; {d(MONTHLY_BUDGET)} monthly budget &middot; 3-mo target</div></div>
  </div>
  {section_insights('bank')}
  <div class="cap">{BANK_CAP}</div>
</section>

<section>
  <h2>Campaign Loan &mdash; First State Bank</h2>
  <div class="grid g5">
    <div class="card"><div class="kpi-l">Loan Balance</div><div class="kpi-n">{d(loan_balance)}</div><div class="kpi-s">QBO 2100 First State Loan &middot; as of {DATA_THROUGH}</div></div>
    <div class="card"><div class="kpi-l">Interest Rate</div><div class="kpi-n">{loan_rate}</div><div class="kpi-s">Fixed</div></div>
    <div class="card"><div class="kpi-l">Monthly Payment</div><div class="kpi-n">{dc(loan_pay)}</div><div class="kpi-s">Principal + interest</div></div>
    <div class="card"><div class="kpi-l">Monthly Principal</div><div class="kpi-n">{dc(loan_prin)}</div><div class="kpi-s">Reduces balance</div></div>
    <div class="card"><div class="kpi-l">Monthly Interest</div><div class="kpi-n">{dc(loan_int)}</div><div class="kpi-s">Cost of debt</div></div>
  </div>
  <div class="cap">Balance live from QuickBooks (2100 First State Loan); rate, payment, principal &amp; interest from the ONE Campaign Loan Info sheet. Loan service is a designated/capital obligation, separate from the operating figures above.</div>
</section>

<section>
  <h2>Ramp Activity</h2>
  <div class="grid g4">
    <div class="card"><div class="kpi-l">Card Spend &middot; {RMONTH} MTD</div><div class="kpi-n">{d(card_mtd)}</div><div class="kpi-s">{card_mtd_n} transactions</div></div>
    <div class="card"><div class="kpi-l">Card Spend &middot; Past 7 Days</div><div class="kpi-n">{d(card_7d)}</div><div class="kpi-s">{card_7d_n} transactions</div></div>
    <div class="card"><div class="kpi-l">Bill Pay Paid &middot; {RMONTH} MTD</div><div class="kpi-n">{d(ap_paid_mtd)}</div><div class="kpi-s">{ap_paid_n} bills paid</div></div>
    <div class="card"><div class="kpi-l">Bill Pay Outstanding</div><div class="kpi-n">{d(ap_out)}</div><div class="kpi-s">{ap_open_n} open bills</div></div>
  </div>
  <h2 style="font-size:14px;margin-top:22px;">Card Transactions over $500 &middot; Past 7 Days</h2>
  <table class="ramp"><thead><tr><th>Date</th><th>Merchant</th><th>Cardholder</th><th>Memo</th><th style="text-align:right">Amount</th></tr></thead>
  <tbody>{card_over_rows()}</tbody></table>
  <h2 style="font-size:14px;margin-top:22px;">Bills Paid &middot; Past 7 Days</h2>
  <table class="ramp"><thead><tr><th>Paid</th><th>Vendor</th><th>Description</th><th style="text-align:right">Amount</th></tr></thead>
  <tbody>{bills_rows()}</tbody></table>
  <div class="cap">Live from Ramp &middot; card spend (all cardholders, incl. pending) and Bill Pay / accounts payable. Card spend posts to QBO Ramp Card &amp; expense accounts.</div>
</section>

<footer>
  MCC Finance Team &middot; Prepared {RUN_WEEKDAY}, {RUN_DATE} &middot; <a href="https://metrics.maplecity.church">metrics.maplecity.church</a><br>
  2022&ndash;2025: PowerChurch &middot; 2026: QuickBooks Online &middot; Giving: QBO 4100 &middot; Donors &amp; retention: Planning Center Giving &middot; Card spend &amp; bills: Ramp
</footer>
</div>

<script>
Chart.defaults.font.family="'Lato',system-ui,Arial,sans-serif";
Chart.defaults.color="#6b7280";
const LB={labels};
function mk(id,d2024,d2025,d2026,lab){{
 new Chart(document.getElementById(id),{{
  data:{{labels:LB,datasets:[
   {{type:'line',label:'2024 '+lab,data:d2024,borderColor:'#C8842A',backgroundColor:'#C8842A',borderDash:[6,4],borderWidth:2,pointRadius:0,tension:.3,order:1}},
   {{type:'line',label:'2025 '+lab,data:d2025,borderColor:'#2F8F5B',backgroundColor:'#2F8F5B',borderWidth:2,pointRadius:0,tension:.3,order:2}},
   {{type:'bar',label:'2026 '+lab,data:d2026,backgroundColor:'#343A44',order:3}}
  ]}},
  options:{{responsive:true,maintainAspectRatio:false,interaction:{{mode:'index',intersect:false}},
   plugins:{{legend:{{position:'top',labels:{{usePointStyle:true,boxWidth:8,font:{{size:12,weight:'700'}}}}}},
    tooltip:{{itemSort:(a,b)=>b.datasetIndex-a.datasetIndex,callbacks:{{label:(c)=>c.dataset.label+': '+(c.parsed.y==null?'—':'$'+c.parsed.y.toLocaleString())}}}}}},
   scales:{{y:{{ticks:{{callback:(v)=>'$'+(v/1000)+'k'}},grid:{{color:'#eef0f3'}}}},x:{{grid:{{display:false}}}}}}
  }}
 }});
}}
mk('givingChart',{ds(giving_2024)},{ds(giving_2025)},{ds(giving_2026)},'Giving');
new Chart(document.getElementById('quarterChart'),{{type:'bar',
 data:{{labels:['Q1','Q2','Q3','Q4'],datasets:[
  {{label:'2022',data:{ds(q_hist[2022])},backgroundColor:'#d3d7de'}},
  {{label:'2023',data:{ds(q_hist[2023])},backgroundColor:'#aab1bc'}},
  {{label:'2024',data:{ds(q_hist[2024])},backgroundColor:'#C8842A'}},
  {{label:'2025',data:{ds(q_hist[2025])},backgroundColor:'#2F8F5B'}},
  {{label:'2026',data:{ds(q_26)},backgroundColor:'#343A44'}}
 ]}},
 options:{{responsive:true,maintainAspectRatio:false,interaction:{{mode:'index',intersect:false}},
  plugins:{{legend:{{position:'top',labels:{{usePointStyle:true,boxWidth:8,font:{{size:12,weight:'700'}}}}}},
   tooltip:{{callbacks:{{label:(c)=>c.dataset.label+': '+(c.parsed.y==null?'—':'$'+Math.round(c.parsed.y).toLocaleString())}}}}}},
  scales:{{y:{{ticks:{{callback:(v)=>'$'+(v/1000)+'k'}},grid:{{color:'#eef0f3'}}}},x:{{grid:{{display:false}}}}}}
 }}
}});
mk('expenseChart',{ds(exp_2024)},{ds(exp_2025)},{ds(exp_2026)},'Expense');
</script>
</body>
</html>"""

out = os.path.join(BASE, "finance-team.html")
with open(out, "w") as f:
    f.write(html)
print("wrote", out, len(html), "bytes  | YTD giving", d(ytd_giving), "| bank", d(bank), "| committed", committed)
