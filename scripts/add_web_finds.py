#!/usr/bin/env python3
"""Add graduate programmes found by the daily run's web search (not the scripted boards).

Each entry was read on its own page or found in search results on the day given. Nothing
here applies or opens a form. Openness is recorded separately with scripts/openness.py.

    python3 scripts/add_web_finds.py [--day 2026-12-15]
"""
import argparse
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from find_jobs import record_filename  # noqa: E402

# Found 15 Dec 2026. (company, programme, area, closes or "", note, link, why)
FINDS = {
    "2026-12-15": [
        ("Citi", "Institutional Credit Management, Full Time Analyst, London 2027", "credit", "",
         "Posted 4 Dec 2026, rolling. Leveraged finance underwriting (CLFU). Start month not stated.",
         "https://jobs.citi.com/job/london/client-citi-institutional-credit-management-full-time-analyst-london-uk-2027/287/104173339504",
         "Credit underwriting analyst scheme, London, posted this month."),
        ("MHA", "Corporate Finance Analyst ACA (Graduate Scheme) - September 2027 Start", "corporate_finance", "2027-01-11",
         "September 2027 start, London. Closing date 11 Jan 2027 per search listing; page not readable from here.",
         "https://www.mha.co.uk/careers/vacancies/corporate-finance-analyst-aca-graduate-scheme-september-2027-start-london-3052",
         "Corporate finance graduate scheme, London, Sept 2027 start."),
        ("DC Advisory", "Graduate Analyst 2027 Programme - Capital Advisory Group (Debt Advisory & Restructuring)", "advisory", "",
         "Listing found; no dates shown and the page could not be read from here.",
         "https://apptrkr.io/dc-advisory/dc-advisory-intern-and-graduate-programmes-2027/graduate-analyst-2027-programme-capital-advisory-group-debt-advisory-restructuring",
         "Debt advisory and restructuring graduate analyst, London."),
    ],
    # Found 16 Dec 2026 (search results only; employer pages could not be opened from here).
    "2026-12-16": [
        ("BNY", "2027 BNY Analyst Program - Credit & Lending (London)", "credit", "",
         "24-month rotational analyst programme in credit analysis and underwriting. For Summer 2027 "
         "graduates, 2:1 or above. Gradcracker shows the deadline as ongoing, Bright Network as rolling. "
         "Start month not stated.",
         "https://www.gradcracker.com/hub/1489/bny/graduate-job/83559/2027-bny-analyst-program-credit-and-lending",
         "Credit and lending analyst programme, London, rolling deadline."),
        ("Grant Thornton", "Debt Capital Advisory Graduate Programme (Autumn 2027) - London", "advisory", "",
         "Official listing TRN27_190 shows Apply now in search results; no closing date shown. "
         "One guide says GT London advisory listings have closed, so not confirmed open.",
         "https://www.grantthornton.co.uk/careers/early-careers-job-search/debt-capital-advisory-graduate-programme-autumn-2027---london_trn27_190/",
         "Debt advisory graduate scheme, London, autumn 2027 start."),
    ],
    # Found 17 Dec 2026 (13:12 London run). Both read on Citi's own page: posted 19 Oct 2026,
    # rolling, "There is no deadline for applications", Apply button live.
    "2026-12-17": [
        ("Citi", "Banking, Investment Banking, Real Estate, Summer Analyst, London 2027", "real_estate", "",
         "10-week summer analyst programme starting June 2027. Citi's page: rolling basis, no deadline. "
         "For penultimate or final year students, 2:1 expected.",
         "https://jobs.citi.com/job/london/banking-investment-banking-real-estate-summer-analyst-london-united-kingdom-2027/287/102161060528",
         "Real estate investment banking internship, London, rolling, no deadline.", "Internship"),
        ("Citi", "Banking, Financing, Summer Analyst, London 2027", "banking", "",
         "10-week summer analyst programme starting June 2027, Canary Wharf. Financing works with corporate "
         "and government clients. Citi's page: rolling basis, no deadline. Penultimate or final year, 2:1 expected.",
         "https://jobs.citi.com/job/london/banking-financing-summer-analyst-london-united-kingdom-2027/287/102161051408",
         "Financing internship at Citi, London, rolling, no deadline.", "Internship"),
        # 19:11 London extra search. Read on Citi's own page: posted 19 Oct 2026, rolling,
        # "There is no deadline for applications", Apply button live (Workday req 26998415).
        ("Citi", "Banking, Investment Banking - Financial Institution Group (FIG), Summer Analyst, London 2027", "banking", "",
         "10-week summer analyst programme starting June 2027, one week of training then the UK, Europe & MEA FIG team. "
         "Citi's page: rolling basis, no deadline. Penultimate or final year, 2:1 expected.",
         "https://jobs.citi.com/job/london/banking-investment-banking-financial-institution-group-fig-summer-analyst-london-united-kingdom-2027/287/102161060416",
         "FIG IB internship at Citi; asks for a 2nd language (you list English only).", "Internship"),
        # 19:12 London run. Read on Citi's own page: posted 27 Oct 2026, rolling,
        # "There is no deadline for applications", Apply button live (req 261003080).
        ("Citi", "Investment Banking - Healthcare, Placement Analyst, London 2027", "banking", "",
         "3-6 month placement in the IB Healthcare team, London (25 Canada Square), starting February 2027. "
         "Open to students whose degree allows a 3-6 month placement, or graduates; 2:1 expected. "
         "Citi's page: rolling basis, no deadline.",
         "https://jobs.citi.com/job/london/banking-investment-banking-healthcare-placement-analyst-london-united-kingdom-2027/287/102509266800",
         "IB placement at Citi from Feb 2027, open to graduates, rolling.", "Internship"),
    ],
    # Found 18 Dec 2026 (07:12 London run). Both read through the employer's own Greenhouse
    # job board API on 18 Dec 2026 (live listing); the job page host itself is not reachable
    # from this session, so the link is the board's own address for the job.
    "2026-12-18": [
        ("KBRA (Kroll Bond Rating Agency)", "2027 Intern - CMBS (London)", "real_estate", "",
         "6-month internship in the CMBS ratings group, London, June 2027 - December 2027. Cash flow "
         "analysis of commercial real estate, monitoring CRE loans, transaction reports. Must have the "
         "right to work in the UK without sponsorship. Posted 11 Dec 2026; no closing date shown.",
         "https://job-boards.greenhouse.io/krollbondratingagency/jobs/8971637002",
         "CRE credit ratings internship, London, Jun-Dec 2027. Posted 11 Dec.", "Internship"),
        ("Point72", "Macro Data Analyst Internship (London)", "investing", "",
         "10-week summer internship in the Market Intelligence (proprietary research) team, London. "
         "Master's in economics or related expected between spring 2027 and spring 2028 qualifies. "
         "Asks for strong time series data analysis. Posted 14 Dec 2026; no closing date shown.",
         "https://boards.greenhouse.io/point72/jobs/8985097002",
         "Macro research internship, London; asks for time series analysis.", "Internship"),
        # 19:12 London run. Read through each employer's own job board API on 18 Dec 2026
        # (Greenhouse for KKR and Battery, Workable for Burford): all three live listings.
        ("KKR", "2027 Off-Cycle Intern - Private Equity (London)", "investing", "",
         "Off-cycle private equity internship in KKR's London office, starting September 2027, "
         "minimum 3 months, on-site five days a week. Open to penultimate or final year undergraduate "
         "or master's students, or 2026 graduates. Sourcing, due diligence, modelling, decision papers. "
         "First posted 7 Oct 2026, updated 10 Dec 2026; no closing date shown.",
         "https://job-boards.greenhouse.io/private_board/jobs/6219166004",
         "PE internship at KKR London from Sept 2027; final-year master's qualifies.", "Internship"),
        ("Battery Ventures", "2027 Private Equity Internship - London", "investing", "",
         "Full-time investment internship, minimum 4-6 months, in the London software buyout or "
         "industrial tech and life science tools PE teams, with a chance to return as an analyst. "
         "For students or recent graduates; PE or IB experience preferred, not required. "
         "Posted 15 Dec 2026; start month and closing date not shown.",
         "https://job-boards.greenhouse.io/batteryventures/jobs/5505717008",
         "PE internship, London, tech buyouts; students or recent grads. Posted 15 Dec.", "Internship"),
        ("Burford Capital", "2027 Summer Analyst (London)", "investing", "",
         "Summer analyst in the Strategy and Quantitative Analytics team, London, on-site. Works on "
         "Burford's litigation finance investment modelling platform and term sheet pricing. For those "
         "pursuing or recently finishing a bachelor's or master's in finance, economics or STEM; "
         "Excel required, Python desirable. Posted 16 Dec 2026; no closing date shown.",
         "https://apply.workable.com/burford-capital/j/23CB1335AC/",
         "Litigation finance modelling internship, London; open to master's students.", "Internship"),
        # Read on Rothschild & Co's own careers page on 18 Dec 2026 (evening, after Francois allowed
        # the site): "Applications Open: 18 December 2026", APPLY NOW button live (opens their
        # tal.net form, opp 1063, which this session cannot open).
        ("Rothschild & Co", "2027 UK Global Advisory Off-Cycle Internship (London)", "banking", "",
         "5-month M&A internship in Global Advisory, London, starting September 2027. For graduates or "
         "students eligible for a 5-month internship. On track for a 2:1. Could lead to the Graduate "
         "Programme. Applications opened 18 Dec 2026; no closing date shown.",
         "https://www.rothschildandco.com/en/careers/students-and-graduates/opportunities/2027-uk-global-advisory-off-cycle-internship/",
         "M&A internship at Rothschild from Sept 2027; graduates can apply. Opened today.", "Internship"),
    ],
    # Found 19 Dec 2026 (13:12 London run). Both read through the employer's own Greenhouse
    # board API on 19 Dec 2026: live listings, no closing date shown.
    "2026-12-19": [
        ("Verition Fund Management", "2027 Investment Internship (London)", "investing", "",
         "10-week summer internship on an investment team alongside a portfolio manager at a "
         "multi-strategy hedge fund (fixed income and macro, event and multi-asset relative value, "
         "equity long/short, quant). For those pursuing a bachelor's, master's or PhD in finance, "
         "economics, statistics or a related field; asks for interest in hedge funds and familiarity "
         "with machine learning and AI. First posted 7 Oct 2026, updated 17 Nov 2026; no closing date shown.",
         "https://job-boards.greenhouse.io/veritiongroupllcinternships/jobs/5260610007",
         "Hedge fund investment internship, London, summer 2027; master's students qualify.", "Internship"),
        ("Graham Capital Management", "2027 Graham Capital Summer Internship (London)", "investing", "",
         "Paid in-person summer internship in Graham's London office (macro hedge fund). Areas include "
         "discretionary portfolio management and risk management. For bachelor's, master's or PhD "
         "candidates interested in markets and investment management; asks for a minimum cumulative "
         "GPA of 3.5 (US scale). First posted 14 Sep 2026, updated 30 Nov 2026; no closing date shown.",
         "https://job-boards.greenhouse.io/grahamcapitalmanagement/jobs/4733835005",
         "Macro hedge fund internship, London, summer 2027; master's students qualify.", "Internship"),
        # 19:12 London run. Read through DV Trading's own Greenhouse board API on 19 Dec 2026:
        # live listing, first published 12 Aug 2026, no closing date shown.
        ("DV Commodities (DV Trading)", "Trading Intern - Summer 2027 (London)", "investing", "",
         "Summer 2027 trading internship in London at a proprietary commodities trading firm (oil products, "
         "European gas and power, metals, agriculture); rotation across at least 2 desks, building analytics "
         "and back-testing ideas. For students graduating by Summer 2027 or Summer 2028 in maths, statistics, "
         "economics, computer science, engineering or a related field. Asks for a high level of proficiency "
         "with Python and Excel, and 5 days a week in the London office. Strong interns considered for "
         "full-time roles on graduation. First published 12 Aug 2026; no closing date shown.",
         "https://job-boards.greenhouse.io/dvtrading/jobs/4719135005",
         "Commodities trading internship; asks for strong Python (yours is working level).", "Internship"),
    ],
    # Found 20 Dec 2026 (07:12 London run). Read through Tudor's own Greenhouse board API on
    # 20 Dec 2026: live listing (updated 10 Dec 2026), no closing date shown.
    "2026-12-20": [
        ("Tudor Group", "Summer Internship 2027 (London)", "investing", "",
         "Summer 2027 internship at a global macro investment manager; offices listed are New York, "
         "Stamford, London and Singapore. Minimum 10 weeks. Revenue (investment) and infrastructure "
         "roles. Open to bachelor's, master's and PhD students; technical and quantitative majors are "
         "required for revenue roles; minimum cumulative GPA of 3.5 (US scale); Excel. "
         "First published 27 Oct 2026; no closing date shown.",
         "https://job-boards.greenhouse.io/tudorgroup/jobs/8103095",
         "Macro hedge fund internship; revenue roles want a quantitative major.", "Internship"),
        # 13:12 London run. Read on Partners Group's own SmartRecruiters board today: active,
        # posted 10 Dec 2026. Held back on 15 Dec as outside his areas; credit research is in
        # them since 17 Dec ("more finance roles").
        ("Partners Group", "Intern - Liquid Credit Research (6-12 months) (London)", "credit", "",
         "6 to 12 month internship in the London Liquid Credit team (European leveraged loans, "
         "high-yield bonds, CLOs): company and sector research, financial modelling and downside "
         "analysis, investment committee papers, portfolio monitoring. For someone completing or "
         "recently finished a bachelor's or master's; internship experience in banking, leveraged "
         "finance, restructuring or credit preferred. Posted 10 Dec 2026; start date and closing "
         "date not stated.",
         "https://jobs.smartrecruiters.com/PartnersGroupAG/744000166413869-intern-liquid-credit-research-6-12-months-",
         "Credit research internship, London; 6-12 months, start date not stated.", "Internship"),
    ],
    # Found 22 Dec 2026 (07:12 London run). L&G read through its own SmartRecruiters board and
    # Capula through its own Workable board today: both live. LaSalle's own application page
    # (apptrkr.io, Kernel ATS) cannot be opened from this session; its text and closing date
    # come from search results of that page.
    "2026-12-22": [
        ("Legal & General", "Graduate - Responsible Investment Programme - London - 2027", "investing", "2026-12-23",
         "Closes Wednesday 23 December 2026, and L&G says it may close earlier. Starts September 2027, "
         "permanent, London (One Coleman Street), in L&G's asset management business. Rotations across "
         "Responsible Investment and Stewardship and ESG Research: company research, due diligence, "
         "engagement and voting. Achieved or on track for a 2:1 in any subject; GCSE Maths and English "
         "grade 5; Excel and Python or SQL desirable. Funded professional qualification. Posted 16 Dec 2026.",
         "https://jobs.smartrecruiters.com/LegalAndGeneral/744000167462219-graduate-responsible-investment-programme-london-2027",
         "Asset management graduate scheme, Sept 2027. Closes 23 Dec: apply first."),
        # Read on the Bank's own page today: "Applications have reopened", closes midday 8 Jan 2027.
        ("Bank of England", "2027 Graduate Development Programme - Postgraduate stream (London)", "banking", "2027-01-08",
         "Two-year programme starting September 2027, London or Leeds; London salary 37,250 pounds. The Postgraduate "
         "stream (International, Prudential Policy) needs a 2:1 in any subject and a master's in economics "
         "or finance, predicted or recent. Other streams include Economics (Markets, Prudential Policy) and "
         "Risk. Central bank policy and analysis rather than deals. Applications close at midday on Friday "
         "8 January 2027.",
         "https://www.bankofengland.co.uk/careers/future-talent/graduate-programme",
         "Postgraduate stream takes economics or finance master's. Closes midday 8 Jan."),
        ("LaSalle Investment Management", "Debt Investments Summer Internship Programme 2027 (London)", "real_estate", "2027-01-17",
         "Two interns for the Debt Investments team, summer 2027: screening, modelling and underwriting "
         "European real estate debt (mezzanine, whole loans, development and senior debt), investment "
         "memoranda and due diligence. Suitable for final or penultimate year students. Applications close "
         "11:59pm GMT, 17 January 2027. Both read in search results of LaSalle's application page; the "
         "page could not be opened from here, so the link still needs checking.",
         "https://apptrkr.io/lasalle-investment-management/2027-summer-internship-programme/debt-investments-summer-internship-programme-2027",
         "Real estate debt internship, London. Closes 17 Jan. Close to your record.", "Internship"),
        ("Capula Investment Management", "2027 Trading and Research Summer Internship (London)", "investing", "",
         "10 weeks, June to August 2027, at a fixed income and macro hedge fund. For students graduating in "
         "2027 or 2028 with a bachelor's, master's or PhD in economics, finance or a quantitative subject. "
         "Asks for outstanding quantitative skills and experience with Python and Excel; the process starts "
         "with a Python coding challenge. Rolling; no closing date shown.",
         "https://apply.workable.com/capula-investment-management-ltd/j/A15A62A8BE/",
         "Fixed income hedge fund internship; first step is a Python test, a stretch.", "Internship"),
        # 13:12 London run. William Blair (Greenhouse), FRP (SmartRecruiters) and Onyx (Workable) read
        # through each employer's own job board today: live. The William Blair link is the board's own
        # application page, because williamblair.com cannot be opened from this session. Schroders and
        # Vitol come from search results of the employers' own pages, which cannot be opened from here.
        ("William Blair", "2027 Investment Banking Summer Analyst - Debt Advisory (London)", "credit", "2027-01-15",
         "Nine weeks, 21 June to 20 August 2027, in the European Debt Advisory team: financing acquisitions, "
         "refinancing, covenant headroom models, lender presentations, comparing lender proposals. For "
         "bachelor's or master's students in any subject graduating between November 2027 and June 2028. "
         "LSE holds the graduation ceremony for 12-month master's degrees in December, which would fall in "
         "that window; confirm the award date before applying. No visa sponsorship. Assessed for full-time "
         "analyst places. Posted 21 Dec 2026; apply by Friday 15 January 2027.",
         "https://job-boards.greenhouse.io/embed/job_app?for=williamblair&token=5331089007",
         "Debt advisory at an investment bank, close to your lending work. By 15 Jan.", "Internship"),
        ("FRP Advisory", "Graduate / Trainee Insolvency Administrator - Restructuring Advisory (London)", "advisory", "",
         "Target start September 2027, Cannon Street, London, in the Formal Restructuring Advisory team: "
         "insolvency cases, reports to creditors, statutory work, moving on to running cases. Expected or "
         "obtained 1st or 2:1; GCSE English and Maths grade 5. Case administration more than deal work. "
         "Posted 7 Dec 2026; no closing date shown.",
         "https://jobs.smartrecruiters.com/FRPAdvisory/744000165734182-graduate-trainee-insolvency-administrator",
         "Restructuring graduate job, London, Sept 2027 start."),
        ("Onyx Capital Group", "Graduate Trader (London)", "investing", "",
         "Oil derivatives market making. Paid training in London (50,000 pounds base in the four-week "
         "bootcamp), then a place in London, New York, Houston, Zug, Singapore or Dubai, so London is not "
         "guaranteed. No trading experience needed; selection is on timed number tests and trading games, "
         "and about 8 people a year have made it through. Several intakes a year: ask for one after August "
         "2027. Needs the right to work in the UK for training. No closing date on the job page.",
         "https://apply.workable.com/onyx-capital-group/j/0AD579CC5A/",
         "Oil trading, several intakes a year; pick one after August 2027. A long shot."),
        ("Schroders", "2027 Banking, Lending & Trading (within Wealth Management) Graduate Programme (London)", "credit", "",
         "Starts Thursday 16 September 2027, City of London, salary 45,000 pounds. For people finishing their "
         "studies in 2027 or recently finished, any degree, finance and economics welcome. Posted 15 Dec 2026. "
         "All read in search results of Schroders' own careers page, which could not be opened from here; no "
         "closing date seen, and one tracker says it closed on 15 Dec, so open the page to check.",
         "https://ekbq.fa.em2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/Schroders-Careers/job/2669",
         "Lending and banking graduate scheme, Sept 2027. Check it is still open."),
        ("Vitol", "Early Careers 2027 - Commercial Analyst (London)", "investing", "2027-01-03",
         "Analyst on an energy trading desk: daily positions, profit reports, month-end valuation. For final "
         "year students or recent graduates, bachelor's or master's. Closes 23:59 on 3 January 2027. Read in "
         "search results of Vitol's own page, which could not be opened from here; start date not stated.",
         "https://www.vitol.com/vitol-early-careers/",
         "Commodity trading desk analyst. Closes 3 Jan. Start date not stated."),
        # 22 Dec, 19:12 London run. The first three were read live on the employer's own board; the last
        # three only on TargetJobs, because the employers' own sites cannot be opened from the cloud.
        ("Vortexa", "Graduate Energy Market Analyst - September 2027 Start (London)", "investing", "2027-01-15",
         "September 2027 start, London, hybrid. 12-month graduate analyst scheme in oil, gas and freight market "
         "analysis: research, data sets, client support, SQL training. Any degree subject. An energy data firm, "
         "so market research rather than investing or deals. Applicants must have the right to work in the UK. "
         "Deadline 15 January 2027.",
         "https://apply.workable.com/vortexa/j/DD82EA2D3B/",
         "Energy market research graduate, London, Sept 2027. Closes 15 Jan."),
        ("Maven Securities", "London Trader Summer Internship 2027", "investing", "",
         "Options market making, 21 June to 20 August 2027, London, so it overlaps the dissertation. For "
         "penultimate-year undergraduates or master's students; no prior options knowledge expected, strong "
         "numeracy and probability needed. Can lead to the graduate trader programme the year after. One Maven "
         "application per cycle. Still live on Maven's own board with no closing date there, but Bright Network "
         "gave a 21 October 2026 deadline.",
         "https://job-boards.greenhouse.io/mavensecuritiesholdingltd/jobs/7806970",
         "Trading internship, June to August; takes master's students. A long shot.", "Internship"),
        ("OakNorth", "Early Careers Waitlist 2027 (London)", "credit", "",
         "A waitlist, not a job yet: a short form and a CV, and OakNorth tells people on it when its early "
         "careers roles open, with an update by the end of January. For students graduating in 2026 or 2027. "
         "OakNorth is a business lending bank. The roles, teams and start dates are not stated, and joining "
         "does not guarantee an interview.",
         "https://jobs.ashbyhq.com/oaknorth/d95162d7-2977-4918-9b31-59f292bcc7c7",
         "Waitlist at a business lending bank. Short form; update by end of January."),
        ("BNY", "BNY Analyst Program 2027 - Credit & Lending (London), relisted 18 Dec", "credit", "2027-01-31",
         "24-month rotational analyst programme: company financials, credit materials, portfolio reviews, deal "
         "structures. BNY put it back on TargetJobs on 18 December, apply by 31 January 2027, after an earlier "
         "listing was taken down. Asks for a 2:1, graduation in summer 2027 and enrolment in an undergraduate "
         "degree, so check it takes master's students. Start date not stated. BNY's own site could not be "
         "opened from here.",
         "https://targetjobs.co.uk/jobs/2027-bny-analyst-program-credit-lending-london-265931",
         "Credit analyst scheme close to your lending work. By 31 Jan; check MSc is OK."),
        ("BNY", "BNY Analyst Program 2027 - Investments (London)", "investing", "2027-01-31",
         "24-month rotational analyst programme in BNY Investments: research, analysis and client work across "
         "asset classes. On TargetJobs since 18 December, apply by 31 January 2027. Start date not stated. "
         "BNY's own site could not be opened from here.",
         "https://targetjobs.co.uk/jobs/2027-bny-analyst-program-investments-london-265933",
         "Asset management analyst scheme, London. Closes 31 Jan."),
        ("Vanguard", "Investment Management Internship 2027 (London)", "investing", "2027-01-10",
         "10 weeks from 29 June 2027 in the investment management team, London, so it overlaps the dissertation. "
         "Can lead to permanent roles in 2028. Asks for 'penultimate year undergraduate or graduate students', "
         "which seems to include an MSc but is worth checking. Closes 10 January 2027. Read on TargetJobs; "
         "Vanguard's own site was not checked.",
         "https://targetjobs.co.uk/jobs/investment-management-internship-265117",
         "Investment internship from 29 June. Closes 10 Jan; check MSc is OK.", "Internship"),
    ],
    # Found 23 Dec 2026 (07:12 London run). FRP read through its own SmartRecruiters board: live. The
    # other three come from search results of the employers' own careers pages, which cannot be opened
    # from the cloud.
    "2026-12-23": [
        ("FRP Advisory", "Graduate Trainee - Forensic Services (London)", "advisory", "",
         "Target start September 2027, Cannon Street, London. Forensic accounting on disputes and "
         "investigations, training for the ACA. Working towards or recently finished a degree, 1st or 2:1; "
         "strong A-levels, including Maths if it is not shown at degree level; Excel. Accountancy training "
         "rather than deal work. A separate job from the FRP insolvency role he has already applied to. "
         "Posted 25 Nov 2026; no closing date shown.",
         "https://jobs.smartrecruiters.com/FRPAdvisory/744000163747979-graduate-trainee-forensic-services",
         "Forensic accounting graduate, Sept 2027. You already applied to FRP once."),
        ("Houlihan Lokey", "Financial Analyst, Portfolio Valuation - Structured Products, 2027 Graduate (London)", "credit", "",
         "Values structured credit: mortgage portfolios, CLOs, ABS and capital relief trades. Curzon Street, "
         "London. A job site's copy asks for people graduating October 2026 to October 2027. Listed on Houlihan "
         "Lokey's own campus careers page in search results, posted about 19 Dec 2026. Start date and closing "
         "date not seen. The link is their campus jobs page, not the job itself: look for this title there.",
         "https://hl.wd1.myworkdayjobs.com/Campus",
         "Valuing mortgage and credit portfolios. New 19 Dec; start date not seen."),
        ("SmartestEnergy", "Graduate Trading Scheme - September 2027 (London)", "investing", "2027-01-31",
         "Two-year rotational scheme in energy trading from September 2027, Canary Wharf, hybrid, 35,000 pounds. "
         "Closes 31 January 2027. Read in search results of SmartestEnergy's own careers page, which could "
         "not be opened from here. Degree requirement not seen.",
         "https://smartestenergy.teamtailor.com/jobs/8793442-graduate-trading-scheme",
         "Energy trading graduate scheme, London, Sept 2027. Closes 31 Jan."),
        ("Petroineos", "Commercial Graduate Programme 2027 (London)", "investing", "2027-01-04",
         "24-month fixed-term programme at an oil trading firm, with possible rotations in trading operations, "
         "trading analysis and strategy. Closes 4 January 2027 and may close early. Asks for a CV of up to two "
         "pages and a one-page cover letter. Read in search results of Petroineos's own careers page, which "
         "could not be opened from here. Start month not stated.",
         "https://careers.petroineos.com/postings/03419193-1f0f-4070-b649-e80ce5e9eae5",
         "Oil trading graduate programme. Closes 4 Jan. Start month not stated."),
        # 23 Dec, 13:12 London run. Ardian is on Ardian's own openings page, read today. The other two sites
        # cannot be opened from the cloud.
        ("Ardian", "Secondaries & Primaries Intern - March 2027 (London)", "investing", "",
         "5.5-month internship from March 2027 in Ardian's London office, so it overlaps the LSE spring and "
         "summer terms. Helps the deal team monitor the portfolio and price new secondary deals (buying stakes "
         "in private equity funds). A job site's copy asks for a degree finished or about to finish, 2:1 or "
         "better; a past internship helps but is not a must. Listed on Ardian's own openings page on 23 Dec "
         "2026; no closing date seen there.",
         "https://ardian.wd103.myworkdayjobs.com/ArdianCareers/job/London/Secondaries---Primaries-Intern---March-2027---London_JR1002365",
         "Private equity internship from March 2027. Overlaps LSE terms.", "Internship"),
        ("RSM UK", "Private Equity Coverage Graduate - New Business (London), September 2027", "corporate_finance", "",
         "September 2027 start, London. One job tracker shows it opened 9 Dec 2026 and still open when checked "
         "on 23 Dec. RSM's own site cannot be opened from here, so the duties, entry rules and closing date "
         "were not seen. The title suggests winning work from private equity firms rather than investing. The "
         "link is RSM's graduate page, not the job itself: look for this title there.",
         "https://careers.rsmuk.com/uk/en/graduates",
         "Private equity client role, Sept 2027. Seen on one tracker only; check it."),
        ("Allianz Global Investors", "Intern - Infrastructure Direct (London), 2027", "investing", "",
         "5-month internship in the infrastructure investing team, London, ideally from January 2027, so it "
         "falls in LSE term time and starts very soon. For recent graduates, 2:1 or equivalent, strong Excel; "
         "finance experience helps. Read in search results of Allianz's own careers page, about a month old, "
         "which could not be opened from here; no closing date seen.",
         "https://careers.allianz.com/global/en/job/111348/Intern-Infrastructure-Direct",
         "Infrastructure investing internship, ideally from January. In term time.", "Internship"),
        # 23 Dec, 19:12 London run. Neither employer's site can be opened from the cloud; both were read in
        # search results only.
        ("United Trust Bank", "Graduate Programme 2027 - Corporate Functions (London)", "credit", "2027-01-01",
         "24-month programme from September 2027 at a London specialist bank, rotating through finance, treasury, "
         "credit, risk, and compliance and financial crime. For people graduating 2024 to 2027, any degree; "
         "assessment centre 23 February 2027. Closes 1 January 2027 per Bright Network, and may close early. "
         "UTB's own vacancy page lists it (reference GR-01-27) in search results but could not be opened from here. "
         "The link is that vacancy page: look for the reference there.",
         "https://www.utbank.co.uk/?p=1087",
         "Bank graduate scheme with a credit rotation, Sept 2027. Closes 1 Jan."),
        ("LGT Capital Partners", "Private Equity Off-Cycle Internship - Capital Solutions (London), March 2027", "investing", "",
         "3 to 4 month internship, ideally from March 2027, in London or near Zurich, so it overlaps the LSE spring "
         "and summer terms. Secondary deals, valuation and due diligence. For bachelor's or master's students "
         "graduating in summer 2027 or 2028, ideally penultimate year; past finance experience preferred. "
         "Bright Network says rolling review, may close early. Read in search results of LGT's own job page, which "
         "could not be opened from here; no closing date seen.",
         "https://lgtcp.wd502.myworkdayjobs.com/en-US/lgtcpcurrentvacancies/job/Private-Equity-Off-Cycle-Internship---Investment-Team--Capital-Solutions-_JR2004",
         "Private equity internship from March 2027. Overlaps LSE terms.", "Internship"),
    ],
    # Found 24 Dec 2026 (07:12 London run). Neither site can be opened from the cloud; both were read in
    # search results only.
    "2026-12-24": [
        ("PAI Partners", "Investment Group Internship - London, H1 2027 (6 months)", "investing", "",
         "6-month private equity internship in London, first half of 2027, so it overlaps the LSE terms; exact "
         "start date not seen. Analysing deals, supporting live transactions and following portfolio companies "
         "with the London team. The ideal candidate has already done an internship in M&A, strategy consulting or "
         "private equity. Listed on PAI's own careers page in search results, which could not be opened from "
         "here; Bright Network shows a rolling deadline.",
         "https://careers.paipartners.com/o/london-investment-group-internship-6-months-h1-27",
         "Private equity internship, early 2027. Overlaps LSE terms.", "Internship"),
        ("CityGrad", "Graduate Private Equity Analyst - London, September 2027", "investing", "",
         "September 2027 start in London, for 2027 graduates. CityGrad is a recruiter hiring for an unnamed "
         "private equity placement and advisory group: fundraising documents, research on fund managers and "
         "investors, and analysis for deal teams. Closing date not seen for this version; a separate "
         "German-speaking version closes 27 December 2026, so it is worth checking soon. Read in search results "
         "of a job site's copy, which is what the link goes to; CityGrad's own page was not found.",
         "https://ergongrid.com/experiences/43278",
         "Private equity fundraising analyst, Sept 2027. Via a recruiter; check soon."),
        # 13:12 London run. Employers' sites are blocked from the cloud: read in search results and on
        # the-inroad.com, a jobs tracker, which is where the link goes unless it is the employer's own.
        ("Astorg", "Private Equity Internship - MidCap Healthcare (London), start January to March 2027", "investing", "",
         "4 to 6 months in London with the MidCap Healthcare team, starting between January and March 2027, so it "
         "overlaps the LSE terms. Deal sourcing, execution and portfolio monitoring. Previous internship experience in "
         "M&A, consulting or private equity is highly preferred. Astorg's own posting appears in search results "
         "but could not be opened from here; a tracker lists it as open since 7 December 2026, but this morning's run saw a listing "
         "of an Astorg internship closing 15 December, so check it is still open.",
         "https://astorg.pinpointhq.com/postings/e23bcbfa-f5a8-463a-b414-9cc9d5f729be",
         "Private equity internship, early 2027. Overlaps LSE terms.", "Internship"),
        ("Allianz Global Investors", "Intern - Infrastructure Debt, Investment Team (London), 2027", "credit", "",
         "About 5.5 months in London on direct lending to infrastructure and renewable projects: due diligence, "
         "credit analysis and financial modelling. Listings disagree on a January or February 2027 start; both "
         "overlap the LSE terms. Opened 4 December 2026 per a tracker. No closing date seen. Allianz's own page was not found.",
         "https://www.the-inroad.com/companies/allianz",
         "Infrastructure lending internship, early 2027. Overlaps LSE terms.", "Internship"),
        ("UBS", "2027 Off-Cycle Internship - Global Banking PFG (London)", "banking", "",
         "Off-cycle internship in UBS Global Banking's PFG team in London. A tracker shows it opened 23 December 2026. "
         "Start month, length and closing date not seen. UBS's London off-cycle listings ask for penultimate or final "
         "year students, or graduates within the past 6 months. UBS's own page was not found.",
         "https://www.the-inroad.com/companies/ubs",
         "Investment banking off-cycle at UBS, opened 23 Dec.", "Internship"),
        ("Evercore", "Off-Cycle Internship - Private Capital Advisory, Capital Formation (London)", "advisory", "",
         "Off-cycle internship in the Private Capital Advisory group at Evercore, an investment bank. A tracker shows it opened 21 December 2026 "
         "and was still open when it checked on 24 December. Start month, length and closing date not seen. "
         "Evercore's own page was not found.",
         "https://www.the-inroad.com/companies/evercore",
         "Private capital advisory off-cycle at Evercore, opened 21 Dec.", "Internship"),
        ("Raymond James", "M&A Off-Cycle Internship, March 2027 - June 2027 (London)", "banking", "",
         "M&A internship in London, March to June 2027, so it overlaps the LSE terms. A tracker shows it opened "
         "7 December 2026; another listing calls it a register-your-interest form. No closing date seen. "
         "Raymond James's own page was not found.",
         "https://www.the-inroad.com/companies/raymond-james",
         "M&A internship, March to June 2027. Overlaps LSE terms.", "Internship"),
        ("Eurazeo", "Internship - Planetary Boundaries Fund, Private Equity (London)", "investing", "",
         "Private equity internship in London. A tracker shows it opened 22 December 2026 and was still open when it "
         "checked on 24 December. Start date, length and closing date not seen. Last year's listing covered deal "
         "review, due diligence, structuring and financing. Eurazeo's own page was not found.",
         "https://www.the-inroad.com/companies/eurazeo",
         "Private equity internship at Eurazeo, opened 22 Dec.", "Internship"),
        # 19:12 London run. Manpower, ING and CVC sites are blocked from the cloud: read in search results and
        # on the-inroad.com, a jobs tracker.
        ("ING", "Banking Graduate Programme 2027 (London)", "banking", "",
         "New: trackers show it opened 22 to 24 December 2026, with rolling closing. ING is hiring through Manpower. "
         "Manpower's advert for a sister ING programme gives a 6 September 2027 start, 12 months, at ING's Moorgate "
         "office, 40,000 pounds; the same is likely here but was not seen on this one. Which banking teams, and the "
         "degree needed, were not seen. The link is Manpower's job search, not the job itself: search for ING there.",
         "https://www.manpower.co.uk/en-gb/search",
         "Bank graduate scheme, just opened. Via Manpower; rolling close."),
        ("ING", "Research Graduate Programme 2027 (London)", "investing", "",
         "New: trackers show it opened 22 to 24 December 2026, with rolling closing. Economic, financial markets and "
         "sector research at ING, hired through Manpower: 12 months, 40,000 pounds. Manpower's advert for a sister "
         "ING programme gives a 6 September 2027 start in Moorgate; the date was not seen on this one. Degree "
         "needed not seen. The link is Manpower's job search, not the job itself: search for ING there.",
         "https://www.manpower.co.uk/en-gb/search",
         "Economic and markets research, just opened. Via Manpower; rolling close."),
        ("CVC", "Liquid Credit Off-Cycle Internship - H2 2027 (London)", "credit", "2027-03-26",
         "Off-cycle internship in CVC's liquid credit team in London, second half of 2027. One tracker lists it with "
         "a closing date of 26 March 2027; no other source seen confirms this round, so check it. The 2026 "
         "second-half round ran from the end of June to mid December, which would overlap the end of the LSE year. "
         "CVC's own posting was not found.",
         "https://www.the-inroad.com/companies/cvc",
         "Credit internship, second half of 2027. Seen on one tracker only.", "Internship"),
    ],
    # Found 25 Dec 2026 (07:12 London run). Search results and one tracker only; no employer page opens from here.
    "2026-12-25": [
        ("Societe Generale", "Trainee - Real Estate Loan Syndication, fixed-term (London)", "real_estate", "",
         "Commercial real estate loans across Europe: origination, structuring and syndication. Societe Generale's own "
         "page (reference 26000NW1), as shown in search: posted 19 November 2026, degree in finance, economics or real "
         "estate. An earlier check here found a 1 February 2027 start, so it runs during the LSE terms. Length not "
         "seen. A tracker still lists it on 25 December.",
         "https://careers.societegenerale.com/en/job-offers/trainee-real-estate-loan-syndication-fixed-term-26000NW1-en",
         "Real estate lending, his exact field. Starts Feb 2027, during LSE.", "Internship"),
        ("Houlihan Lokey", "6 Month Off-Cycle Intern, Real Estate Capital Solutions (London)", "real_estate", "",
         "Six months from February 2027, five days a week in the London office, so it runs during the LSE terms. Real "
         "estate cash flow models and capital raising. A tracker still lists it on 25 December, but it first opened in "
         "May 2026 and one job site's copy carried an 8 October 2026 end date, so it may have closed. The link is the "
         "tracker's page for the firm; Houlihan Lokey's own posting was not found.",
         "https://www.the-inroad.com/companies/houlihan-lokey",
         "Real estate capital raising. Feb 2027, full time. May have closed.", "Internship"),
        ("Mubadala Capital", "Private Equity Off-Cycle Internship - London (July 2027)", "investing", "",
         "Starts July 2027, before the LSE year ends on 31 August. Some earlier experience in banking, consulting or "
         "private equity is expected. Search results show it opened 2 December 2026 with no closing date. Length not "
         "seen. The link is a job site's copy; Mubadala's own posting was not found.",
         "https://www.jobleads.com/gb/job/private-equity-off-cycle-internship-london-july-2027--greater-london--eb75d425e3d63974e25466ccb34769e66",
         "Private equity internship from July 2027. No closing date seen.", "Internship"),
        ("LaSalle Investment Management", "Value-Add Investments Summer Internship Programme 2027 (London)", "real_estate", "2027-01-04",
         "Summer 2027 real estate investment internship. One tracker shows it open, closing 4 January 2027; no other "
         "source confirms that date. It would overlap the last months of the LSE year. Who can apply was not seen. "
         "Separate from LaSalle's debt internship, already on the page. The link is the tracker's page for the firm.",
         "https://www.the-inroad.com/companies/lasalle-investment-management",
         "Real estate investing, summer 2027. Closes 4 Jan per one tracker.", "Internship"),
        ("Evercore", "Off-Cycle Internship - Strategic, Defense and Shareholder Advisory (London)", "advisory", "",
         "Advises companies on takeover defence and shareholders. Trackers show it opened 10 November 2026 and still "
         "list it on 25 December; one gives the start as flexible. Start month, length and who can apply were not seen. "
         "The link is a tracker's page for the firm.",
         "https://www.the-inroad.com/companies/evercore",
         "M&A defence advisory internship. Start month not seen.", "Internship"),
        # Added 25 Dec 2026 (13:12 London run).
        ("S&P Global", "Summer Intern - Equity Research, EMEA Dividend Forecasting (London)", "investing", "",
         "New: a tracker shows it opened 24 December 2026. Equity research, modelling and a forecasting project with the "
         "team that forecasts company dividends; no past dividend forecasting needed. One job site's copy runs to 23 "
         "January 2027, which may not be the real deadline. Dates and who can apply were not seen. The link is S&P's "
         "job search, not the job itself: search for dividend forecasting there.",
         "https://spgi.wd5.myworkdayjobs.com/SPGI_Careers",
         "Equity research internship, just opened. Check who can apply.", "Internship"),
        ("Societe Generale", "Trainee - Infrastructure, Digital, and Telecoms Finance (London)", "credit", "2026-12-27",
         "Closes 27 December 2026 per one job site. Lending to infrastructure, digital and telecoms projects. Opened "
         "27 November and a tracker still lists it on 25 December. The start date was not seen; an analyst job in the "
         "same team starts 4 January 2027, so it may well run during the LSE terms. The bank's own page for it was not "
         "found. The link is a job site's copy.",
         "https://corporatejob.uk/job?id=51787",
         "Infrastructure lending. Closes 27 Dec per one site. Start date not seen.", "Internship"),
        ("Societe Generale", "Trainee - Corporate Coverage (London)", "banking", "",
         "Corporate banking team looking after large company clients. A tracker shows it opened 7 December 2026 and still "
         "lists it on 25 December. Start date, length and closing date were not seen, so it may run during the LSE "
         "terms. The bank's own page for this round was not found; the only copy seen is from February 2026, an earlier "
         "round. The link is the tracker's page for the bank.",
         "https://www.the-inroad.com/companies/societe-generale",
         "Corporate banking traineeship, opened 7 Dec. Start date not seen.", "Internship"),
        # Added 25 Dec 2026 (19:12 London run). Manpower, Morgan Stanley, BII and Cambridge Associates sites are
        # blocked from the cloud: read in search results and on the-inroad.com, a jobs tracker.
        ("ING", "Global Markets Graduate Programme 2027 (London)", "investing", "",
         "Starts 6 September 2027 for 12 months at ING's Moorgate office, hired through Manpower, whose advert shows "
         "in search results. Trackers show it opened 22 December 2026, with rolling closing. The degree needed and the "
         "pay were not seen for this programme. The link is Manpower's job search, not the job itself: search for ING there.",
         "https://www.manpower.co.uk/en-gb/search",
         "Markets graduate scheme, starts 6 Sept 2027. Via Manpower; rolling close."),
        ("ING", "Trading Risk Management Graduate Programme 2027 (London)", "credit", "",
         "Risk graduate programme on the trading side of the bank, hired through Manpower. A tracker shows it opened 22 "
         "December 2026, with no closing date. Manpower's other ING adverts give a 6 September 2027 start for 12 months; "
         "the date was not confirmed on this one. The 2026 round asked for a 2:1 or postgraduate study in finance, "
         "economics or similar. The link is Manpower's advert, which could not be opened from here.",
         "https://www.manpower.co.uk/en-gb/job/financial-services-and-banking/trading-risk-management-graduate-programme/451895",
         "Trading risk graduate scheme at ING, just opened. Via Manpower."),
        ("Morgan Stanley", "2027 Equity Research Off-Cycle Internship (London)", "investing", "",
         "Six months in London for recent graduates, per Morgan Stanley's own page as shown in search. Trackers show it "
         "opened 23 December 2026 with no closing date. The page gives a 2027 start but no month; one tracker files it "
         "under the first quarter, which would fall during the LSE terms. Check the start month before applying.",
         "https://morganstanley.tal.net/vx/lang-en-GB/mobile-0/brand-2/candidate/so/pm/1/pl/1/opp/21517-2027-Equity-Research-Off-Cycle-Internship-London/en-GB",
         "Equity research, 6 months, for graduates. Check the start month.", "Internship"),
        ("British International Investment", "Experienced Summer Internship - Climate and Sustainable Finance (London)", "investing", "",
         "For MBA, MSc or equivalent students. A tracker shows it opened 22 December 2026 with no closing date. BII's "
         "other summer internships this season run 8 or 10 weeks, allow one application only, need a cover letter, and "
         "ask for relevant work experience; this one's own terms were not seen. Summer dates would overlap the end of the "
         "LSE year. The link is BII's job search, not the job itself.",
         "https://isw.changeworknow.co.uk/bii/vms/i/careers/search/new",
         "UK development investor; for MSc students. Just opened. One application only.", "Internship"),
        ("Cambridge Associates", "Summer Intern 2027 (London)", "investing", "",
         "Investment adviser to institutions. Ten weeks, usually July to September, for final-year undergraduate or "
         "master's students. A tracker shows it opened 3 December 2026 with no closing date. Copies disagree on the "
         "graduation year: one says 2027 (he fits), another says 2028 (he does not), so check that first. The link is a "
         "job site's copy; the firm's own page was not found.",
         "https://builtinlondon.uk/job/summer-intern-2027/11806374",
         "Investment internship, summer 2027. Check the graduation year asked for.", "Internship"),
    ],
    # Added 26 Dec 2026 (07:12 London run). HSBC's and Tikehau's own career sites are blocked from the cloud:
    # read in search results and on the-inroad.com, a jobs tracker.
    "2026-12-26": [
        ("HSBC Innovation Banking", "Graduate - Strategic Fund Solutions (London), September 2027", "credit", "",
         "18-month graduate programme in London (hybrid), starting Monday 6 September 2027. Three rotations "
         "within the private equity and venture capital funds team, which banks and lends to UK funds. For people who graduated in 2026 "
         "or are due to graduate in 2027. Opened 6 November 2026 per a tracker; no closing date seen, but one job site's "
         "copy expires 6 January 2027. HSBC's own page was not found. The link is a job site's copy.",
         "https://huntukvisasponsors.com/job/graduate-strategic-fund-solutions-at-hsbc-innovation-banking-ubwtmvlbz24i",
         "Banking and lending to private equity funds. Starts 6 Sept 2027."),
        ("HSBC Innovation Banking", "Graduate - Relationship Banking (London), September 2027", "banking", "",
         "18-month graduate programme in London (hybrid), starting Monday 6 September 2027. Rotations with technology "
         "and life sciences clients. For people who graduated in 2026 or are due to graduate in 2027. Opened 6 November "
         "2026 per a tracker; no closing date seen. HSBC's own page was not found. The link is a job site's copy.",
         "https://www.stunited.org/job/graduate-relationship-banking-job-opportunity-in-london/",
         "Corporate banking graduate scheme. Starts 6 Sept 2027."),
        ("Tikehau Capital", "Internship - Private Debt - January 2027 (London)", "credit", "",
         "Private debt internship in London. The title says January 2027, so it would run during the LSE terms and January "
         "exams. Opened 16 November 2026; a tracker still showed it open on 26 December. Length and closing date were not "
         "seen (earlier London rounds asked for at least 6 months). Tikehau's own page could not be opened. The link is "
         "the tracker's page for the firm.",
         "https://www.the-inroad.com/companies/tikehau-capital",
         "Private debt, London. Starts January, during LSE terms.", "Internship"),
        # Added in the 13:12 London run, 26 Dec. The employers' own sites are blocked from the cloud:
        # read in search results and on the-inroad.com.
        ("Fiduciam", "Real Estate Finance Analyst - Internship to Full Time (London)", "real_estate", "",
         "Property lender in central London: bridging and development loans. The work is handling new loan enquiries "
         "and helping with underwriting through to completion. Opened 9 December 2026; a tracker still showed it open on "
         "26 December. Start date, length and who can apply were not seen. The title says it leads to a full-time job, so ask how "
         "that fits with the MSc, which ends in August 2027. An earlier round closed within a week. The link is a job site's copy.",
         "https://huntukvisasponsors.com/job/real-estate-finance-analyst-percente2percent80percent93-internship-to-full-time-at-fiduciam-yxubzwurn9qr",
         "Bridging and development lending. Ask about the start date.", "Internship"),
        ("Redevco", "Graduate Traineeship 2027 - Real Estate Investment Management", "real_estate", "",
         "Two-year rotational graduate programme for 2027 in real estate investment management, 3 to 4 rotations across European offices. "
         "Some past trainees started in London, but London is not guaranteed. Trackers show it opened 18 December "
         "2026, rolling, no closing date. An older copy of Redevco's own page said it was not recruiting. Start month not "
         "seen; an earlier group started in September. The link is the programme page.",
         "https://www.redevco.com/redevco-graduate-programme/",
         "Real estate investment, two years. Check London and the start date."),
        ("Mediobanca", "Markets Strategy Internship - European Rates (London)", "banking", "",
         "A sales and trading internship: research on European government bonds and interest rates, working with the rates sales and trading desk. For people doing or "
         "holding a master's in finance, economics or similar. Posted mid-November 2026; one listing says it "
         "starts early 2027, so it would run during the LSE terms. One job site's copy expires 15 January 2027. Length not seen. "
         "The link is Mediobanca's own posting, which could not be opened from here.",
         "https://mediobanca.intervieweb.it/jobs/markets-strategy-internship-european-rates-london-office-2347/en/",
         "Rates research, for master's students. Starts early 2027, in term.", "Internship"),
        # 19:12 London run. Employer pages could not be opened from here; read in search results
        # and on a tracker page.
        ("S&P Global Ratings", "CREDit Program Analyst (London), September 2027", "credit", "",
         "Two-year training programme for credit ratings analysts in London; the next group starts in September 2027. Wants a bachelor's degree "
         "by August 2027 and says a master's is highly valued. One copy asks for an indefinite right to work in the UK. You study for a "
         "qualification alongside the job. S&P's own posting came up in search, but it could not be opened from here and no closing "
         "date was seen. Earlier copies on job sites had expired, so check it is still live first.",
         "https://careers.spglobal.com/jobs/331837?lang=en-us",
         "Credit ratings, two years, starts Sept 2027. Check it is still live."),
        ("HSBC Innovation Banking", "Graduate - Treasury & Trade Solutions (London), September 2027", "banking", "",
         "18-month graduate programme in London (hybrid), starting Monday 6 September 2027, in the team selling payments, liquidity and trade finance "
         "to companies. For people who graduated in 2026 or are due to graduate in 2027. Opened 11 November 2026. Closing dates disagree: "
         "copies say 12 December, 19 December and 10 January 2027, so it may have closed. "
         "HSBC's own page was not found. The link is a job site's copy.",
         "https://jobs.accaglobal.com/job/14282689/graduate-treasury-and-trade-solutions/",
         "Starts 6 Sept 2027. May have closed: check first."),
    ],
    # Found 27 Dec 2026 (07:12 London run). Employer pages could not be opened from here; read in
    # search results and on a tracker page (the-inroad.com).
    "2026-12-27": [
        # Two Societe Generale traineeships (power and infrastructure M&A; energy project finance) were
        # found too; the finder holds them back (no start date seen, likely to clash with the MSc).
        ("Houlihan Lokey", "Off-Cycle Intern - Financial and Valuation Advisory (London)", "advisory", "",
         "Six-month internship in the London team that values companies and advises on deals. Posted 14 December 2026. It asks for at least one completed "
         "internship in investment banking, which your CV does not show, so treat it as a stretch. The start month and closing date were not seen. "
         "The link is the firm's own student jobs list, which came up in search but could not be opened from here.",
         "https://hl.wd1.myworkdayjobs.com/Campus",
         "Six months, posted 14 Dec. A stretch: wants a past banking internship.", "Internship"),
        # Added in the 13:12 London run, 27 Dec. The employers' own sites are blocked from the cloud:
        # read in search results and on the-inroad.com, a jobs tracker.
        ("KR8 Advisory", "Real Estate Graduate (London)", "real_estate", "",
         "24-month graduate role in a property advisory team: valuing property held as security for loans, and advising lenders, administrators and "
         "receivers on distressed property. Listings ask for a RICS-accredited property degree and give the salary as 28,000 pounds, with support "
         "towards MRICS. A tracker shows it opened 12 October 2026 and still lists it on 27 December. Start date and closing date were not seen: "
         "check it can start after 31 August 2027. It is part of K3 Advisory Group. The link is the tracker's page for the firm, not the job itself.",
         "https://www.the-inroad.com/companies/kr8-advisory",
         "Property valuation for lenders. Opened 12 Oct. Start date not seen."),
        ("TP ICAP", "Global Broking Summer Internship 2027 (London)", "investing", "",
         "Global markets and trading internship at an interdealer broker: six weeks on the London trading floors, late June into July or August 2027, then considered for a permanent broking desk job. It asks for "
         "final-year students graduating by August 2027 at the latest; your MSc runs to 31 August 2027, so check that counts. It also falls in the "
         "MSc dissertation period. TP ICAP's own advert, seen in search, gives no closing date and says hiring is rolling. Trackers disagree: one says "
         "it closed 18 November, another still lists it as open on 27 December.",
         "https://tp.wd107.myworkdayjobs.com/en-US/TP-ICAP/job/Global-Broking-Summer-Internship-2027--London_R5893",
         "Six weeks from late June; can lead to a job. One tracker says closed.", "Internship"),
        ("Tikehau Capital", "Internship - Private Equity - January 2027 (London)", "investing", "",
         "Private equity internship in London: deal checks, market and company analysis, financial models and investment papers. The title says January "
         "2027, so it would run during the LSE terms. Past private equity or consulting experience is preferred, not required. No visa sponsorship; you have "
         "the right to work. Opened early October 2026; a tracker still lists it on 27 December. Length and closing date were not seen. Tikehau's own "
         "page could not be opened. The link is the tracker's page for the firm.",
         "https://www.the-inroad.com/companies/tikehau-capital",
         "Private equity, London. Starts January, during LSE terms.", "Internship"),
        # Added in the 19:12 London run, 27 Dec. Zable was read on its own Ashby board; Canaccord only on a tracker.
        ("Zable (formerly Lendable)", "Graduate Analyst (London)", "credit", "",
         "Graduate credit analyst role at a UK consumer lender: predicting loan default rates, deciding who to lend to and how much, and loan pricing. "
         "50,000 pounds plus share options. It asks for a degree and strong numbers; no subject is named. Live on Zable's own job board on 27 December, "
         "first posted 28 August 2026. The advert gives no start date or closing date: ask whether you can start after 31 August 2027 before you spend "
         "time on it. The process has an online test, a take-home task and case studies.",
         "https://jobs.ashbyhq.com/Zable/a0ed2d2c-1c24-4d53-8ab4-af7e7ac06e20",
         "Lending decisions at a consumer lender. Ask if a Sept 2027 start works."),
        ("Canaccord Genuity", "IB Advisory Off-Cycle Internship 2027 - Healthcare (London)", "banking", "",
         "Investment banking internship in the healthcare advisory team. A tracker shows it opened 23 December 2026 and still lists it on 27 December; it asks for "
         "a cover letter. The start month, length and closing date were not seen; past rounds were six months in London and open to people who had finished "
         "their studies. The firm's general 2027 off-cycle advert came down on 25 November. The link is the firm's careers page, which could not be opened "
         "from here, so find the healthcare advert there first.",
         "https://www.canaccordgenuity.com/cgcareers/",
         "Healthcare deals team. Opened 23 Dec. Start month not seen.", "Internship"),
    ],
    # Found 28 Dec 2026 (07:12 London run). Search results and a tracker only; Network Rail's site cannot be opened from here.
    "2026-12-28": [
        ("Network Rail", "Property Management Graduate Scheme (London), September 2027", "real_estate", "",
         "Three-year property graduate scheme starting September 2027, with six-month placements and work towards full RICS membership. "
         "32,000 pounds plus a 2,000 pound welcome bonus. It asks for at least a 2:2 in a commercial real estate or planning and development degree "
         "accredited for the RICS commercial property route; your first degree is in finance, so check that the LSE MSc counts. A tracker still lists "
         "the London scheme on 28 December (opened 2 November). Closing dates disagree: Gradcracker says ongoing, one site says 30 November, and "
         "another says 5 January. Network Rail's own page could not be opened from here.",
         "https://www.earlycareers.networkrail.co.uk/programme/property-management-graduate/",
         "Property scheme with RICS training. Check your MSc counts and it's open."),
        ("Teneo", "Financial Advisory Internship 2027 (London)", "advisory", "2027-01-04",
         "Restructuring and financial advisory internship in London. Bright Network and a tracker both show it closing on 4 January 2027 "
         "(opened 19 December), and the tracker says places are filled as applications arrive. The process is an online application, a "
         "blended assessment with a video interview, then an assessment centre (from last year's listing). Which graduation year it wants "
         "for 2027 was not readable from here: check that first. Teneo's own site could not be opened from here, and the role is not on the "
         "part of its job board that could be read. Find it under Teneo's open positions.",
         "https://www.teneo.com/careers/open-positions/",
         "Restructuring internship, closes 4 January. Check the graduation year.", "Internship"),
        ("EY", "Capital & Debt Advisory Graduate Programme (London), September 2027", "credit", "",
         "Two-year programme starting September 2027, working with advisers, bankers and lawyers on raising debt for companies. Honours degree in "
         "any subject. Bright Network shows a rolling deadline with no fixed date, and a guide that checked EY's page on 16 December says 2027 "
         "applications are open but some roles have filled. EY takes one programme application every six months. EY's own site could not be "
         "opened from here, so check the role is still there. Search 'Capital & Debt Advisory' on EY's student site.",
         "https://ukstudents.ey.com/",
         "Debt advisory graduate scheme, September 2027. Check it hasn't filled."),
        ("Aluna Partners", "Summer Internship 2027 - Asset-Backed Finance (London)", "credit", "",
         "Four to eight weeks between June and September 2027 in Mayfair, two places, in asset-backed finance: structured finance, securitisation, "
         "receivables, portfolio management and origination. Asks for a finance, economics, business or numerate background. One job site says it "
         "opened on 28 July; no closing date found. A part-time structured finance off-cycle internship at the same firm is also listed on "
         "Adzuna, with no dates. The firm's own site could not be opened from here.",
         "https://apgcapitalmarkets.com/",
         "Small lending-focused firm, asset-backed finance. No closing date found.", "Internship"),
        # Added in the 19:12 London run, 28 Dec. Seen on a tracker only; both employers' sites are blocked from here.
        ("Societe Generale", "Trainee - Cross-Asset Derivative Strategy (London)", "banking", "",
         "Traineeship in Global Markets in London, working with traders, analysts and sales staff on trading ideas and hedging across asset classes. "
         "A tracker shows it opened on 3 December 2026 and lists it with no closing date on its page on 28 December. The start date and length for this round were not seen: "
         "the last round's advert, published in April 2026, started on 27 July 2026. That advert has the reference 26000B0C, so make sure you open the "
         "newer one. The bank's own site could not be opened from here. The link is the tracker's page for the firm.",
         "https://www.the-inroad.com/companies/societe-generale",
         "Markets strategy trainee, opened 3 Dec. Start date not seen, check it.", "Internship"),
        ("AURELIUS", "Investment Intern (London)", "investing", "",
         "Internship with the investment team at a firm that does private equity, private debt and real estate. A tracker shows the London role opened on "
         "23 September 2026 and still lists it on 28 December, with no closing date. The London advert itself was not found in search, so check it is still "
         "there. The firm's careers page says to apply at least six months ahead, recommends at least three months, prefers undergraduates but "
         "accepts graduates, and ideally wants two or three relevant internships. Start date not seen. The firm's own site could not be opened from here.",
         "https://career.aurelius-group.com/department/interns/",
         "Private equity firm that also does property. Wants past internships.", "Internship"),
    ],
    # Found 29 Dec 2026 (07:12 London run). Read on Higherin's listing; EY's own student site is blocked from here
    # (search results show the programme on it).
    "2026-12-29": [
        ("EY", "Valuation Graduate Programme (London), September 2027", "advisory", "",
         "Three-year programme starting September 2027 in London or Manchester, valuing businesses and key assets for investments, transactions "
         "and reporting, with the ICAEW or ICAS qualification. Higherin's page, read on 29 December, gives the deadline as ongoing and says "
         "applications may close early. EY's own site could not be opened from here, so check the London role is still there. EY takes one "
         "programme application every six months, so choose between this and its Capital & Debt Advisory programme.",
         "https://ukstudents.ey.com/",
         "Business valuation, Sept 2027. EY allows one application: this or debt."),
        # 13:12 London run. Read in search results only; both firms' own sites are blocked from here.
        ("TAM Asset Management", "Summer Investment Analyst Programme 2027 (London)", "investing", "2027-01-15",
         "Paid six-week placement in the City of London, 21 June to 30 July 2027, with one place: a live fund research project, "
         "meetings with fund managers and a recommendation to the investment team. For university students; no finance experience needed. "
         "TAM's own page, seen in search results on 29 December, gives a deadline of Friday 15 January 2027 and says it may close early. "
         "The dates fall before the LSE year ends on 31 August. TAM's site could not be opened from here, so check it is still open.",
         "https://tamassetmanagement.com/careers/summer-investment-analyst-programme/",
         "Six-week paid fund research placement. One place, apply by 15 Jan.", "Internship"),
        ("Broadstone", "Graduate Investment Associate (London), September 2027", "investing", "",
         "Graduate role starting September 2027 near Moorgate, London, at 34,000 pounds a year. Broadstone is a consultancy in pensions, "
         "investments and employee benefits, so this is likely to be advice to pension schemes more than deal work. Seen on Milkround's "
         "listing pages in search results on 29 December. No closing date, duties or entry requirements seen, and Broadstone's own advert was not found.",
         "https://www.milkround.com/jobs/investment-analyst/in-london",
         "Investment role at a pensions consultancy, Sept 2027. No deadline seen."),
        # 19:12 London run. Read on TargetJobs' live page on 29 Dec ("Verified", Apply button, "1 day to apply").
        ("Azets", "Forensic Accounting Graduate, London, September 2027", "advisory", "2026-12-30",
         "Graduate role starting 1 September 2027 at an accountancy firm: business and asset valuations, financial disputes and "
         "fraud investigations, studying for the ACA. Minimum 2:2 degree and the right to work in the UK. A full UK driving licence is "
         "desirable. TargetJobs, read on 29 December, says apply by 30 December 2026 and that it may close early. Azets' own careers "
         "site could not be opened from here, so the link is the TargetJobs page.",
         "https://targetjobs.co.uk/jobs/forensic-accounting-graduate-london-september-2027-262055",
         "Business valuations and disputes with the ACA, Sept 2027. Closes 30 Dec."),
    ],
    # Found 30 Dec 2026 (07:12 London run). Seen on trackers only; Evercore's own site is blocked from here.
    "2026-12-30": [
        ("Evercore", "Off-Cycle Internship - Financial Sponsors Group (London), 2026/27 start", "banking", "",
         "Investment banking internship in the team that covers private equity firms, in London. Trackers show it opened on 2 or 3 October 2026 "
         "and one still lists it on 30 December, with no closing date. One listing says it lasts five and a half months, can start in 2026 or 2027, "
         "asks for a CV only and does not lead straight to a permanent job. The exact start date was not seen, so check it does not fall "
         "in the LSE year. Evercore's own site could not be opened from here.",
         "https://www.evercore.com/careers/students-graduates/students-graduates-europe-asia/",
         "Covers private equity firms, 5.5 months. Check it is open and the start date.", "Internship"),
        # 13:12 London run. Both employers' own Workday postings were read in search results only; the sites are blocked from here.
        ("Capstone", "Summer Policy & Investment Internship - PATHWAY (London), 2027", "investing", "",
         "Nine-week summer internship at a firm that advises investors on how regulation affects their investments: research, client work and "
         "outreach. Capstone's own posting (JR100050), seen in search results, gives 7 June to 6 August 2027 in the London office, Monday to Thursday, "
         "with Fridays optionally remote. A tracker shows it still open on 30 December, opened 6 November, with no closing date. The entry "
         "requirements for London were not seen; the Washington version takes undergraduates and graduate students. The dates overlap with "
         "the end of the LSE year. Not the same firm as Capstone Investment Advisors.",
         "https://capstonedc.wd501.myworkdayjobs.com/en-US/Capstone/job/XMLNAME-2026-Summer-Policy---Investment-Internship---PATHWAY-London_JR100050",
         "Research for investors, 7 June to 6 Aug 2027. Check who can apply.", "Internship"),
        ("Compass Lexecon", "Analyst, Financial Economics (London)", "advisory", "",
         "Analyst in the International Arbitration practice, London or Madrid: valuation, damages and building valuation models in Excel. The firm's own "
         "posting (JR261532), seen in search results, usually wants a master's in finance or economics after an economics degree (his is "
         "finance) and prefers French or Spanish. A job site listed it on 24 November 2026. No closing date or start date was seen and an older "
         "copy says start as soon as possible, so ask for autumn 2027. The firm's separate London competition analyst role takes autumn "
         "2027 starters and closes 29 January 2027.",
         "https://fticonsulting.wd108.myworkdayjobs.com/en-US/CompassLexeconCareers/job/Analyst---Financial-Economics---London---Madrid_JR261532",
         "Valuation and disputes work. Check it can start in September 2027."),
        ("Capital D", "Growth Private Equity Internship (London), January 2027", "investing", "2026-12-31",
         "Six months with the investment team from January 2027 at Somerset House, London: market research, modelling, investment committee "
         "papers and tracking portfolio companies. A CV and cover letter are asked for. One job site gives 31 December 2026 as the deadline; a tracker says 1 January. "
         "It takes only people available full time, so it clashes with the LSE year. Wants top grades and ideally a past finance or "
         "consulting internship. The firm's own advert was not found and its site could not be opened from here.",
         "https://www.capitald.com/",
         "Closes 31 Dec. Full time from January, so it clashes with LSE.", "Internship"),
        # 19:12 London run. All three seen on trackers or in search results only; the employers' own sites are blocked from here.
        ("Forvis Mazars", "Monitoring Trustees Graduate Trainee (London), September 2027", "advisory", "",
         "Graduate role starting September 2027 in the team that checks companies keep the promises they made to competition authorities when a "
         "merger was approved: reports for the UK and EU authorities and work around large M&A deals, not deal-making itself. A tracker shows it "
         "opened on 22 December 2026; no closing date was seen (last year's round ran to spring 2026). Last year's advert asked for an honours "
         "degree and called finance, business, accountancy, economics and law especially relevant. This year's advert could not be opened from here.",
         "https://careers-uk.forvismazars.com/",
         "Work around big M&A deals, Sept 2027. Opened 22 Dec."),
        ("Evercore", "Off-Cycle Internship - Private Capital Advisory, LP Advisory (London), January to June 2027", "banking", "",
         "Five and a half months from January to June 2027 in the team that advises investors selling stakes in private equity funds: fund "
         "analysis, pricing and running sales. A tracker shows it opened on 18 November 2026 and still listed on 29 December, with no closing date. "
         "It runs through the LSE year, so it clashes. Evercore's own site could not be opened from here.",
         "https://www.evercore.com/careers/students-graduates/students-graduates-europe-asia/",
         "Private equity fund stakes, Jan to June 2027. Clashes with LSE.", "Internship"),
        ("Societe Generale", "Trainee - Fixed Income & Currencies Trading, fixed-term (London)", "banking", "",
         "Fixed-term traineeship on the bank's bond and currency trading side in London. A tracker shows it opened on 16 November 2026, with "
         "no closing date. The start date, length and entry requirements were not seen, so check they do not fall in the LSE year. The bank's "
         "own page could not be opened from here.",
         "https://www.the-inroad.com/companies/societe-generale",
         "Bond and currency trading. Check the start date and that it is open.", "Internship"),
    ],
    # Found 31 Dec 2026 (07:12 London run). Seen in search results and on a tracker; both employers' own sites are blocked from here.
    "2026-12-31": [
        ("OMERS", "Intern, Infrastructure Investments, Summer 2027 (London)", "investing", "2027-01-06",
         "About ten weeks in summer 2027 with the infrastructure team of a Canadian pension fund, in London: researching companies and "
         "industries for investment ideas, due diligence questions and reports. The employer's own posting (JR-8593), seen in search results on "
         "31 December, gives a deadline of 6 January 2027, with four rounds of interviews starting in January. It asks for relevant experience "
         "such as investment banking, investing or strategy consulting. Which degree years can apply was not seen. The dates may overlap with "
         "the end of the LSE year. The page could not be opened from here, so check it is still open.",
         "https://omers.wd3.myworkdayjobs.com/en-US/OMERS_External/job/Intern--Infrastructure-Investments-Summer-2027_JR-8593",
         "Infrastructure investing at a pension fund, 10 weeks. Closes 6 Jan.", "Internship"),
        ("Vanguard", "Economics & Markets Internship, Investment Strategy Group, 12 months (London)", "investing", "2027-01-11",
         "Twelve-month contract internship in London in the team that researches the economy and markets. A tracker shows it opened on "
         "30 December 2026 and closes on 11 January 2027. The advert itself was not found, so the start date, pay and entry requirements were not "
         "seen: check it does not start before the LSE year ends on 31 August. It is separate from Vanguard's ten-week investment management "
         "internship already on this page. Vanguard's site could not be opened from here, so the link is its student careers page.",
         "https://www.vanguardjobs.com/students-and-recent-graduates/",
         "12 months of market research. Closes 11 Jan. Check the start date.", "Internship"),
        # Found 31 Dec 2026 (13:12 London run). Goldman's own page was read; the other two employers' sites are blocked from here.
        ("PAI Partners", "Investment Group Internship - London, H2 2027 (6 months)", "investing", "",
         "Six-month private equity internship in London in the second half of 2027; the exact start month was not seen, so check it falls after "
         "the LSE year ends on 31 August. Analysing deals, supporting live transactions and following portfolio companies. The ideal candidate "
         "has already done six months in M&A, strategy consulting or private equity. Seen on job trackers, one of which shows it opened on "
         "24 December 2026; no closing date seen. PAI's site could not be opened from here, so the link is its careers page: look for the "
         "London H2-27 advert. It is separate from the first-half 2027 internship already on this page.",
         "https://careers.paipartners.com/",
         "Private equity, second half of 2027. Check the start month.", "Internship"),
        ("Access Capital Partners", "Internship - Buy-out Fund of Funds (Paris or London)", "investing", "",
         "Six months with the team that invests in European buy-out funds and buys stakes in existing ones: due diligence, investment "
         "recommendations and financial modelling. A full-time job may follow. Past private equity, investment banking or transaction services "
         "experience is preferred. The advert is on the firm's own site in search results, which could not be opened from here; a tracker shows "
         "it reopened on 12 December 2026. No start or closing date was seen, so check the start fits the LSE year.",
         "https://www.access-capital-partners.com/en/news/internship-buy-out-fund-of-funds-primaries-secondaries",
         "Private equity funds, 6 months, may lead to a job. Check the start date.", "Internship"),
        ("Goldman Sachs", "2027 Off-Cycle Internship - FICC & Equities, Structuring (London)", "banking", "",
         "Off-cycle internship in London on the team that designs financial products for clients. Goldman's own page is up, with an Apply link "
         "and no closing date, and a tracker shows it opened on 25 November 2026. The page does not give start dates and describes the programme "
         "as for undergraduate students, so check a master's student can apply. Goldman allows up to four applications a year.",
         "https://higher.gs.com/roles/189736",
         "Structuring in markets. Check master's students can apply.", "Internship"),
        # Found 31 Dec 2026 (19:12 London run). Avison Young's graduate page was read; its job search and the bank's site are blocked.
        ("Avison Young", "London Commercial Graduate Surveyor, 2027", "real_estate", "",
         "Graduate scheme in London towards becoming a chartered surveyor (RICS). Copies of the advert on job sites say London joiners can move "
         "between teams such as investment, agency and valuation. A tracker shows it opened on 6 October 2026 and still lists it on "
         "31 December, with no closing date; one job site's copy carries an expiry date of 5 January 2027, so check it soon. A visa guide says a "
         "RICS-accredited real estate degree is needed. The start month was not seen. Avison Young's own graduate page was read: a two-year "
         "scheme that pays the RICS assessment fees, with an Apply button that goes to its job search. That job search could not be opened from here, "
         "so the link is the graduate page, not the job itself.",
         "https://www.avisonyoung.co.uk/graduates-and-apprenticeships",
         "Property investment, agency, valuation. May close 5 Jan. Check it is open."),
        ("Societe Generale", "Trainee - Sustainable Finance & Impact Advisory, fixed-term (London)", "banking", "",
         "Fixed-term traineeship in the team that advises companies, financial institutions and private equity firms on sustainable finance: "
         "pitches, live mandates, research and market updates. The bank's own advert appears in search results and asks for a real interest in "
         "sustainability and sustainable finance. A tracker shows it opened on 17 November 2026 and still lists it on 31 December; one job site's "
         "copy expires on 14 February 2027. The start date, length and degree needed were not seen, so check it does not fall in the LSE year. "
         "The page could not be opened from here.",
         "https://careers.societegenerale.com/en/job-offers/trainee-sustainable-finance-impact-advisory-fixed-term-26000L9X-en",
         "Sustainable finance deals at a bank. Check the start date.", "Internship"),
    ],
    # Found 1 Jan 2027 (07:12 London run). Both employers' own postings seen in search results; their sites are blocked from here.
    "2027-01-01": [
        ("Susquehanna (SIG)", "Equity Research Internship - Summer 2027 (London)", "investing", "",
         "Ten weeks from late June to late August 2027 with a trading desk in London, following a group of stocks for the traders who use the "
         "analysis. SIG's own posting (job 11085), seen in search results on 1 January 2027, says it is open to people graduating in 2027 or "
         "2028, and that interns can be invited onto its equity research graduate programme in January or August 2028. Applicants are reviewed as "
         "they come in. One tracker says applications closed on 29 November 2026, so check it is still open. The dates fall inside the LSE "
         "year. The posting could not be opened from here.",
         "https://careers.sig.com/jobs/11085?lang=en-us",
         "Takes 2027 graduates and can lead to a graduate job. Check it is open.", "Internship"),
        ("Morgan Stanley", "2027 Investment Management Off-Cycle Internship - Emerging Markets Debt (London)", "investing", "",
         "Twelve months with the team that invests in emerging market bonds, in London, for recent graduates who have done an internship. "
         "Copies of the advert say January 2027 or the first quarter of 2027 for the start, so it clashes with the LSE year. They ask for a "
         "degree with strong grades, prefer a master's, and list Python. Morgan Stanley's own posting (22340) is in search results, with no "
         "clear closing date. The page could not be opened from here, so check it is still open.",
         "https://morganstanley.tal.net/vx/lang-en-GB/mobile-0/brand-2/candidate/so/pm/1/pl/1/opp/22340-2027-Investment-Management-Off-cycle-Internship-Emerging-Markets-Debt-London/en-GB",
         "Bond investing, 12 months from early 2027. Clashes with LSE.", "Internship"),
        # 13:12 London run: BGF's own Breezy posting seen in search results; its site is blocked from here.
        ("BGF", "Summer Internship 2027 - Private Equity (UK)", "investing", "",
         "Summer internship at BGF, a private equity investor that puts growth capital into small and mid-sized UK and Irish companies. BGF's own posting, seen in search results on "
         "1 January 2027, is open to students in their final or penultimate year, from any degree, with no grade or work experience needed. A tracker "
         "shows it opened on 23 December 2026 with applications read as they come in and no closing date. The posting gives only the United Kingdom "
         "as the place, so check there is a London seat. The dates were not seen, and a summer internship would likely fall inside the LSE year. "
         "The posting could not be opened from here.",
         "https://bgf.breezy.hr/p/f73778c7640701-summer-internship-2027",
         "Growth investing. Takes final-year students. Check it is in London.", "Internship", None),
        # 19:12 London run: both seen only in search results of the firms' own pages; the sites are blocked from here.
        ("RBC Capital Markets", "2027 Summer Analyst - Real Estate Capital Partners (London)", "real_estate", "",
         "Summer internship in London with RBC's real estate team, about nine weeks per one guide. RBC's own programmes page, seen in search "
         "results on 1 January 2027, lists it under 'Open for Application' for penultimate or final year students. But one tracker says it "
         "closed on 18 November 2026, so check it is still open. RBC lets you apply for only one programme per intake year. It would fall "
         "inside the LSE year. The page could not be opened from here; the link is RBC's programmes page, so look for the role there.",
         "https://www.rbccm.com/en/careers/programs",
         "Real estate team, takes final-year students. Check it is still open.", "Internship"),
        ("Baird", "Off-Cycle Intern Analyst Programme - M&A (London), July to December", "banking", "",
         "Six-month paid investment banking internship in London. Baird's own Europe internships page, seen in search results on 1 January "
         "2027, offers January to June or July to December, for penultimate and final year bachelor's or master's students, and says "
         "applications open in winter 2027. No live posting for July to December 2027 was found, so it may not have opened yet. July and "
         "August overlap the end of the LSE year. The page could not be opened from here.",
         "https://www.bairdcareers.com/internships/global-investment-banking-intern-programme-europe/",
         "M&A, six months from July. Takes master's students. May not be open yet.", "Internship"),
    ],
}
AREA_SCORE = {"real_estate": 6.4, "credit": 6.2, "investing": 5.8, "banking": 5.8,
              "advisory": 5.2, "corporate_finance": 5.0}


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", default=date.today().isoformat())
    args = ap.parse_args()
    folder = ROOT / "jobs" / "postings" / args.day
    folder.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows = FINDS.get(args.day, [])
    for row in rows:
        company, role, area, closes, note, link, why = row[:7]
        emp_type = row[7] if len(row) > 7 else "Graduate programme"
        city = row[8] if len(row) > 8 else "London"  # None when the posting names no city
        sid = slug(company) + ":" + slug(role)
        rec = {
            "source": "web_search", "source_id": sid, "title": role, "company": company, "url": link,
            "description": f"{company} - {role}. Found by the daily web search on {args.day}. {note}",
            "city": city, "region": None, "country": "United Kingdom", "posted": None,
            "closes": closes or None, "employment_type": emp_type, "workplace": None,
            "fetched_at": now, "query": None, "extra": {"from": f"daily web search, {args.day}"},
            "assessment": {
                "score": AREA_SCORE[area], "signals": [area], "evidence": [], "blockers": [],
                "target": "off-cycle-internship" if emp_type == "Internship" else "graduate-2027", "cv_track": "lending", "notes": [note],
                "verdict": "shortlist", "flag_reason": "", "starts_now": False,
            },
            "why": why[:80],
        }
        (folder / (record_filename(f"web_search:{sid}") + ".json")).write_text(json.dumps(rec, indent=1) + "\n")
    print(f"Added {len(rows)} web finds to {folder}.")


if __name__ == "__main__":
    main()
