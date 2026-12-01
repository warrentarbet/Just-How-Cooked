import csv
import io
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

BASE = 'https://ed-public-download.scorecard.network/downloads/'
FOS = 'Most-Recent-Cohorts-Field-of-Study_10152026.zip'
INST = 'Most-Recent-Cohorts-Institution_11022026.zip'
SRC = 'US Department of Education, College Scorecard, most recent cohorts (site update of 2026-11-02)'
LEVEL = {'1': 'C', '2': 'A', '3': 'B', '4': 'C', '5': 'M', '6': 'D', '7': 'D', '8': 'C'}

FOS_MAP = [
    ('awards_y1', 'IPEDSCOUNT1'), ('awards_y2', 'IPEDSCOUNT2'),
    ('earn_mdn_1yr', 'EARN_MDN_1YR'), ('earn_n_1yr', 'EARN_COUNT_WNE_1YR'), ('not_working_n_1yr', 'EARN_COUNT_NWNE_1YR'),
    ('earn_mdn_4yr', 'EARN_MDN_4YR'), ('earn_n_4yr', 'EARN_COUNT_WNE_4YR'), ('not_working_n_4yr', 'EARN_COUNT_NWNE_4YR'),
    ('earn_mdn_5yr', 'EARN_MDN_5YR'), ('earn_n_5yr', 'EARN_COUNT_WNE_5YR'), ('not_working_n_5yr', 'EARN_COUNT_NWNE_5YR'),
    ('earn_mdn_7yr', 'EARN_MDN_7YR'), ('earn_n_7yr', 'EARN_COUNT_WNE_7YR'),
    ('above_hs_n_1yr', 'EARN_GT_THRESHOLD_1YR'), ('above_hs_n_5yr', 'EARN_GT_THRESHOLD_5YR'),
    ('debt_mdn', 'DEBT_ALL_STGP_EVAL_MDN'), ('debt_n', 'DEBT_ALL_STGP_EVAL_N'), ('debt_monthly_payment', 'DEBT_ALL_STGP_EVAL_MDN10YRPAY'),
]
NAT_MAP = [
    ('earn_mdn_1yr', 'EARN_MDN_1YR_NAT'), ('earn_p25_1yr', 'EARN_P25_1YR_NAT'), ('earn_p75_1yr', 'EARN_P75_1YR_NAT'), ('earn_n_1yr', 'EARN_COUNT_WNE_1YR_NAT'),
    ('earn_mdn_4yr', 'EARN_MDN_4YR_NAT'), ('earn_p25_4yr', 'EARN_P25_4YR_NAT'), ('earn_p75_4yr', 'EARN_P75_4YR_NAT'), ('earn_n_4yr', 'EARN_COUNT_WNE_4YR_NAT'),
    ('earn_mdn_5yr', 'EARN_MDN_5YR_NAT'), ('earn_p25_5yr', 'EARN_P25_5YR_NAT'), ('earn_p75_5yr', 'EARN_P75_5YR_NAT'), ('earn_n_5yr', 'EARN_COUNT_WNE_5YR_NAT'),
    ('earn_mdn_7yr', 'EARN_MDN_7YR_NAT'), ('earn_p25_7yr', 'EARN_P25_7YR_NAT'), ('earn_p75_7yr', 'EARN_P75_7YR_NAT'), ('earn_n_7yr', 'EARN_COUNT_WNE_7YR_NAT'),
]
INST_MAP = [
    ('state', 'STABBR', 'string', '', 'USPS state code'),
    ('control', 'CONTROL', 'int', '', '1 public, 2 private nonprofit, 3 private for-profit'),
    ('pred_degree', 'PREDDEG', 'int', '', 'predominant degree: 0 not classified, 1 certificate, 2 associate, 3 bachelor, 4 graduate'),
    ('high_degree', 'HIGHDEG', 'int', '', 'highest degree: 0 non-degree, 1 certificate, 2 associate, 3 bachelor, 4 graduate'),
    ('operating', 'CURROPER', 'bool', '', '1 when currently operating'),
    ('undergrads', 'UGDS', 'float', 'students', 'degree-seeking undergraduate enrollment'),
    ('adm_rate', 'ADM_RATE', 'float', 'share 0-1', 'admission rate'),
    ('sat_avg', 'SAT_AVG', 'float', 'points', 'average SAT equivalent of admitted students'),
    ('act_mid', 'ACTCMMID', 'float', 'points', 'ACT composite midpoint'),
    ('completion_4yr', 'C150_4', 'float', 'share 0-1', 'completion rate within 150% of normal time, four-year institutions'),
    ('completion_lt4', 'C150_L4', 'float', 'share 0-1', 'completion rate within 150% of normal time, less-than-four-year institutions'),
    ('retention_4yr', 'RET_FT4', 'float', 'share 0-1', 'first-time full-time retention, four-year'),
    ('earn_mdn_1yr', 'MD_EARN_WNE_1YR', 'float', 'USD/year', 'median earnings one year after completion, working and not enrolled'),
    ('earn_mdn_4yr', 'MD_EARN_WNE_4YR', 'float', 'USD/year', 'median earnings four years after completion'),
    ('earn_mdn_5yr', 'MD_EARN_WNE_5YR', 'float', 'USD/year', 'median earnings five years after completion'),
    ('earn_mdn_6yr_entry', 'MD_EARN_WNE_P6', 'float', 'USD/year', 'median earnings six years after entry'),
    ('earn_mdn_10yr_entry', 'MD_EARN_WNE_P10', 'float', 'USD/year', 'median earnings ten years after entry'),
    ('earn_p25_10yr_entry', 'PCT25_EARN_WNE_P10', 'float', 'USD/year', ''),
    ('earn_p75_10yr_entry', 'PCT75_EARN_WNE_P10', 'float', 'USD/year', ''),
    ('working_n_10yr', 'COUNT_WNE_P10', 'float', 'students', 'working and not enrolled ten years after entry'),
    ('not_working_n_10yr', 'COUNT_NWNE_P10', 'float', 'students', 'not working and not enrolled ten years after entry'),
    ('above_hs_share_10yr', 'GT_THRESHOLD_P10', 'float', 'share 0-1', 'share earning more than a typical high school graduate ten years after entry'),
    ('grad_debt_mdn', 'GRAD_DEBT_MDN', 'float', 'USD', 'median federal debt of completers'),
    ('cost_attendance', 'COSTT4_A', 'float', 'USD/year', 'average cost of attendance, academic-year institutions'),
    ('net_price_public', 'NPT4_PUB', 'float', 'USD/year', 'average net price, public institutions'),
    ('net_price_private', 'NPT4_PRIV', 'float', 'USD/year', 'average net price, private institutions'),
    ('tuition_in', 'TUITIONFEE_IN', 'float', 'USD/year', ''),
    ('tuition_out', 'TUITIONFEE_OUT', 'float', 'USD/year', ''),
    ('default_rate_3yr', 'CDR3', 'float', 'share 0-1', 'three-year cohort default rate'),
]


def num(v):
    return C.fnum(v)


def main():
    C.fetch('scorecard', BASE + FOS, via='wayback', timeout=900)
    C.fetch('scorecard', BASE + INST, via='wayback', timeout=900)

    z = zipfile.ZipFile(C.src_path('scorecard', FOS))
    member = [n for n in z.namelist() if n.lower().endswith('.csv') and not n.startswith('__MACOSX')][0]
    rows = []
    nat = {}
    total = 0
    with z.open(member) as fh:
        rd = csv.reader(io.TextIOWrapper(fh, encoding='utf-8-sig', errors='replace', newline=''))
        hdr = next(rd)
        ix = {h: i for i, h in enumerate(hdr)}
        for src in [s for _, s in FOS_MAP + NAT_MAP] + ['UNITID', 'CIPCODE', 'CREDLEV', 'DISTANCE']:
            if src not in ix:
                raise SystemExit('Scorecard field-of-study column missing: ' + src)
        for r in rd:
            total += 1
            uid = r[ix['UNITID']].strip()
            if not uid.isdigit():
                continue
            cip = r[ix['CIPCODE']].strip().zfill(4)
            cip4 = cip[:2] + '.' + cip[2:]
            cl = r[ix['CREDLEV']].strip()
            o = {'unitid': int(uid), 'cip4': cip4, 'credlev': int(cl), 'level': LEVEL.get(cl, ''), 'distance_only': 1 if r[ix['DISTANCE']].strip() == '2' else 0}
            any_v = False
            for k, src in FOS_MAP:
                v = num(r[ix[src]])
                o[k] = v
                if v is not None and '_mdn' in k:
                    any_v = True
            w, nw = o['earn_n_1yr'], o['not_working_n_1yr']
            if w is not None and nw is not None and w + nw > 0:
                o['not_working_share_1yr'] = nw / (w + nw)
            if any_v:
                rows.append(o)
            nk = (cip4, int(cl))
            if nk not in nat:
                d = {'cip4': cip4, 'credlev': int(cl), 'level': LEVEL.get(cl, '')}
                got = False
                for k, src in NAT_MAP:
                    d[k] = num(r[ix[src]])
                    got = got or d[k] is not None
                if got:
                    nat[nk] = d
    C.log('field-of-study rows read', total, 'kept', len(rows), 'national cells', len(nat))

    cols = [
        C.col('unitid', 'int', desc='IPEDS UNITID of the institution', nullable=False),
        C.col('cip4', 'string', desc='CIP four-digit field NN.NN; join the first five characters of a six-digit CIP', nullable=False),
        C.col('credlev', 'int', desc='1 undergraduate certificate, 2 associate, 3 bachelor, 4 post-baccalaureate certificate, 5 master, 6 doctoral, 7 first professional, 8 graduate certificate', nullable=False),
        C.col('level', 'string', desc='site level: A, B, M, D (credlev 6 and 7) or C for certificates', nullable=False),
        C.col('distance_only', 'bool', desc='1 when the program is offered only by distance education', nullable=False),
        C.col('awards_y1', 'float', unit='awards', desc='IPEDS awards in the first year of the pooled cohort'),
        C.col('awards_y2', 'float', unit='awards', desc='IPEDS awards in the second year of the pooled cohort'),
        C.col('earn_mdn_1yr', 'float', unit='USD/year', desc='median earnings one year after completion, federally aided completers working and not enrolled'),
        C.col('earn_n_1yr', 'float', unit='graduates', desc='completers working and not enrolled one year out'),
        C.col('not_working_n_1yr', 'float', unit='graduates', desc='completers neither working nor enrolled one year out'),
        C.col('earn_mdn_4yr', 'float', unit='USD/year'), C.col('earn_n_4yr', 'float', unit='graduates'), C.col('not_working_n_4yr', 'float', unit='graduates'),
        C.col('earn_mdn_5yr', 'float', unit='USD/year'), C.col('earn_n_5yr', 'float', unit='graduates'), C.col('not_working_n_5yr', 'float', unit='graduates'),
        C.col('earn_mdn_7yr', 'float', unit='USD/year'), C.col('earn_n_7yr', 'float', unit='graduates'),
        C.col('above_hs_n_1yr', 'float', unit='graduates', desc='working completers earning more than a typical high school graduate one year out'),
        C.col('above_hs_n_5yr', 'float', unit='graduates'),
        C.col('debt_mdn', 'float', unit='USD', desc='median federal Stafford and Grad PLUS debt of completers, borrowed at this institution'),
        C.col('debt_n', 'float', unit='borrowers'),
        C.col('debt_monthly_payment', 'float', unit='USD/month', desc='median monthly payment on a ten-year plan'),
        C.col('not_working_share_1yr', 'float', unit='share 0-1', desc='derived: not_working_n_1yr over the sum of working and not working'),
    ]
    C.stage_csv('scorecard_fos', cols, rows, ['unitid', 'cip4', 'credlev'], SRC + ', field-of-study file dated 2026-10-15', '2026-10-15',
        'Earnings and debt of graduates by school, field and credential: what this degree from this school has been worth',
        notes='Only rows with at least one published median (earnings or debt) are kept; the Department suppresses small cells (empty here). Covers federally aided students only. Join the site school index on unitid and the first five characters of its six-digit CIP; where the cell is empty use scorecard_fos_national, then scorecard_institution.')

    ncols = [C.col('cip4', 'string', nullable=False), C.col('credlev', 'int', nullable=False), C.col('level', 'string', nullable=False)]
    for k, _ in NAT_MAP:
        ncols.append(C.col(k, 'float', unit='graduates' if k.startswith('earn_n') else 'USD/year'))
    C.stage_csv('scorecard_fos_national', ncols, list(nat.values()), ['cip4', 'credlev'], SRC + ', national benchmark columns of the field-of-study file', '2026-10-15',
        'National median, 25th and 75th percentile earnings of graduates by field and credential at one, four, five and seven years: the fallback when a school cell is suppressed')

    z = zipfile.ZipFile(C.src_path('scorecard', INST))
    member = [n for n in z.namelist() if n.lower().endswith('.csv') and not n.startswith('__MACOSX')][0]
    irows = []
    with z.open(member) as fh:
        rd = csv.reader(io.TextIOWrapper(fh, encoding='latin-1', newline=''))
        hdr = next(rd)
        hdr[0] = hdr[0].replace('ï»¿', '').replace('﻿', '')
        ix = {h: i for i, h in enumerate(hdr)}
        for _, src, _, _, _ in INST_MAP:
            if src not in ix:
                raise SystemExit('Scorecard institution column missing: ' + src)
        for r in rd:
            uid = r[ix['UNITID']].strip()
            if not uid.isdigit():
                continue
            o = {'unitid': int(uid)}
            for k, src, typ, _, _ in INST_MAP:
                raw = r[ix[src]].strip()
                if typ == 'string':
                    o[k] = raw
                elif typ in ('int', 'bool'):
                    v = num(raw)
                    o[k] = int(v) if v is not None else None
                else:
                    o[k] = num(raw)
            irows.append(o)
    icols = [C.col('unitid', 'int', nullable=False)]
    for k, src, typ, unit, desc in INST_MAP:
        icols.append(C.col(k, typ, unit=unit, desc=(desc + ' (' + src + ')').strip()))
    C.stage_csv('scorecard_institution', icols, irows, ['unitid'], SRC + ', institution file dated 2026-11-02', '2026-11-02',
        'Selectivity, completion, earnings, debt and price for every Title IV institution: the school-level fallback')

    C.register_source('scorecard', name='College Scorecard bulk data', url='https://collegescorecard.ed.gov/data/',
        gives='Median earnings at 1, 4, 5 and 7 years and median debt by school, four-digit CIP and credential level, with national benchmarks; institution-level selectivity, completion, earnings, debt and price',
        license='Public domain (US government work)', vintage='site update of 2026-11-02; field-of-study file 2026-10-15, institution file 2026-11-02',
        cadence='two or three times a year; file names carry the date', status='live, fetched through web.archive.org', files=[FOS, INST],
        note='collegescorecard.ed.gov and ed-public-download.scorecard.network answer 403 (CloudFront request blocked) from this host with a generic and with a browser User-Agent. The archives are the Wayback Machine captures named in _fetch.json. The site API needs a key and is not used. File names change with each release: read the current names off the data page.',
        tables=['scorecard_fos', 'scorecard_fos_national', 'scorecard_institution'])


if __name__ == '__main__':
    main()
