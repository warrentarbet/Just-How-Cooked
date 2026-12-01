import csv
import io
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

URL = 'https://flag.dol.gov/sites/default/files/wages/OFLC_Wages_2026-27.zip'
ZIP = 'OFLC_Wages_2026-27.zip'
ANNUAL_HOURS = 2080.0
SRC = 'US Department of Labor, Office of Foreign Labor Certification, prevailing wage data for wage year July 2026 to June 2027 (built on OEWS May 2025)'


def area_code(a):
    a = a.strip()
    return a.zfill(7) if len(a) == 6 else a


def main():
    C.fetch('dol_oflc_wages', URL, timeout=900)
    z = zipfile.ZipFile(C.src_path('dol_oflc_wages', ZIP))
    rows = []
    annual = set()
    with z.open('ALC_Export.csv') as fh:
        for r in csv.DictReader(io.TextIOWrapper(fh, encoding='utf-8-sig', errors='replace', newline='')):
            soc = r['SocCode'].strip()
            l1, l2, l3, l4, av = (C.fnum(r[k]) for k in ('Level1', 'Level2', 'Level3', 'Level4', 'Average'))
            if av is None and l1 is None:
                continue
            label = C.norm_text(r['Label'])
            if label == 'Annual Wage':
                annual.add(soc)
            rows.append({'area': area_code(r['Area']), 'soc': soc, 'geo_level': int(r['GeoLvl']) if r['GeoLvl'].strip().isdigit() else None,
                         'level1': l1, 'level2': l2, 'level3': l3, 'level4': l4, 'average': av, 'label': label})
    for row in rows:
        if row['soc'] in annual:
            for k in ('level1', 'level2', 'level3', 'level4', 'average'):
                if row[k] is not None:
                    row[k] = row[k] / ANNUAL_HOURS
    C.stage_csv('oflc_wage_levels', [
        C.col('area', 'string', desc='BLS area code: five-digit CBSA for metropolitan areas, seven-digit OEWS code for nonmetropolitan areas (DOL drops the leading zero; restored here); the same codes as oews_metro.area', nullable=False),
        C.col('soc', 'string', desc='SOC 2018 detailed occupation code; join occupations.soc directly (DOL repeats the wage of an OEWS aggregate under each member occupation)', nullable=False),
        C.col('geo_level', 'int', unit='1-4', desc='where the estimate comes from: 1 the area itself, 2 the area plus contiguous areas, 3 the state, 4 the nation'),
        C.col('level1', 'float', unit='USD/hour', desc='Level I, entry: mean wage of the lowest-paid third of workers in the occupation and area'),
        C.col('level2', 'float', unit='USD/hour', desc='Level II, qualified: one third of the way from Level I to Level IV'),
        C.col('level3', 'float', unit='USD/hour', desc='Level III, experienced: two thirds of the way'),
        C.col('level4', 'float', unit='USD/hour', desc='Level IV, fully competent: mean wage of the upper two thirds'),
        C.col('average', 'float', unit='USD/hour', desc='mean wage'),
        C.col('label', 'string', desc='High Wage when levels are withheld because the wage is above the OEWS cap (only the average is given); Annual Wage when DOL publishes the occupation per year, converted here to hourly at 2,080 hours; No Leveled Wage when only the average exists'),
    ], rows, ['area', 'soc'], SRC, '2026-07-01',
        'Hourly wage by seniority level for every occupation in every BLS area, with no gaps: where the area has no estimate DOL falls back to neighbours, the state, then the nation and says so', fmt_nd=2,
        notes='The official four-level seniority ladder, derived by DOL from the OEWS wage distribution. Levels II and III are interpolated by rule. Hourly; multiply by 2,080 for annual. Occupations DOL publishes per year (any row labelled Annual Wage: 61 occupations, mostly teachers, and airline pilots) are divided by 2,080 here, including their High Wage rows.')

    areas = {}
    county = []
    with z.open('Geography.csv') as fh:
        for r in csv.DictReader(io.TextIOWrapper(fh, encoding='utf-8-sig', errors='replace', newline='')):
            a = area_code(r['Area'])
            areas.setdefault(a, {'area': a, 'name': C.norm_text(r['AreaName']), 'states': set()})['states'].add(r['StateAb'].strip())
            county.append({'area': a, 'state': r['StateAb'].strip(), 'county': C.norm_text(r['CountyTownName'])})
    C.stage_csv('oflc_areas', [
        C.col('area', 'string', nullable=False), C.col('name', 'string', nullable=False), C.col('states', 'string', desc='space-separated USPS codes the area touches', nullable=False),
    ], [{'area': a['area'], 'name': a['name'], 'states': ' '.join(sorted(a['states']))} for a in areas.values()], ['area'], SRC + ', Geography.csv', '2026-07-01', 'BLS wage areas and the states they cover')
    seen = set()
    out = []
    for r in county:
        k = (r['area'], r['state'], r['county'])
        if k not in seen:
            seen.add(k)
            out.append(r)
    C.stage_csv('oflc_area_county', [
        C.col('area', 'string', nullable=False), C.col('state', 'string', nullable=False),
        C.col('county', 'string', desc='county, or town in New England, as DOL names it', nullable=False),
    ], out, ['area', 'state', 'county'], SRC + ', Geography.csv', '2026-07-01', 'Every county (or New England town) and the BLS wage area it belongs to: resolves a place to oews_metro and oflc_wage_levels')

    C.register_source('dol_oflc_wages', name='DOL OFLC prevailing wage data', url='https://flag.dol.gov/wage-data/wage-data-downloads',
        gives='Four seniority wage levels and the mean for every SOC occupation in every BLS area (about 530 areas), filled by geographic fallback, plus the county-to-area map',
        license='Public domain (US government work)', vintage='wage year July 2026 to June 2027, built on OEWS May 2025; file dated 2026-07-01', cadence='annual, July 1', status='live',
        files=[ZIP], tables=['oflc_wage_levels', 'oflc_areas', 'oflc_area_county'],
        note='This is the wage library behind H-1B prevailing wages, not the LCA disclosure filings (those are in the entities stage). The ACWIA file for universities (EDC_Export.csv) is not staged.')


if __name__ == '__main__':
    main()
