#!/usr/bin/env python3
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import archive, net, paths

ONET_VERSION = "31_0"
ONET_ZIP = f"https://www.onetcenter.org/dl_files/database/db_{ONET_VERSION}_text.zip"
ONET_MEMBERS = ["Job Titles.txt", "Alternate Titles.txt", "Sample of Reported Titles.txt", "Occupation Data.txt", "Job Zones.txt", "Related Occupations.txt", "Read Me.txt"]
ONET_FILES = {
    "2019_to_SOC_Crosswalk.csv": "https://www.onetcenter.org/taxonomy/2019/soc/2019_to_SOC_Crosswalk.csv?fmt=csv",
    "2010_to_2019_Crosswalk.csv": "https://www.onetcenter.org/taxonomy/2019/walk/2010_to_2019_Crosswalk.csv?fmt=csv",
    "Education_CIP_to_ONET_SOC.xlsx": "https://www.onetcenter.org/crosswalks/cip/Education_CIP_to_ONET_SOC.xlsx",
}
BLS_SOC_FILES = {
    "soc_2018_direct_match_title_file.xlsx": "https://www.bls.gov/soc/2018/soc_2018_direct_match_title_file.xlsx",
    "soc_structure_2018.xlsx": "https://www.bls.gov/soc/2018/soc_structure_2018.xlsx",
    "soc_2010_to_2018_crosswalk.xlsx": "https://www.bls.gov/soc/2018/soc_2010_to_2018_crosswalk.xlsx",
}


def main():
    onet = paths.source_dir("onet_titles")
    archive_path = os.path.join(onet, f"db_{ONET_VERSION}_text.zip")
    net.fetch(ONET_ZIP, archive_path, max_age_days=80)
    with zipfile.ZipFile(archive_path) as bundle:
        for info in bundle.infolist():
            base = os.path.basename(info.filename)
            if base in ONET_MEMBERS:
                target = os.path.join(onet, base)
                with bundle.open(info) as source, open(target + ".tmp", "wb") as sink:
                    while True:
                        chunk = source.read(1 << 20)
                        if not chunk:
                            break
                        sink.write(chunk)
                os.replace(target + ".tmp", target)
    for name, url in ONET_FILES.items():
        net.fetch(url, os.path.join(onet, name), max_age_days=80)
    soc = paths.source_dir("bls_soc")
    for name, url in BLS_SOC_FILES.items():
        archive.fetch_official_or_capture(url, os.path.join(soc, name))


if __name__ == "__main__":
    main()
