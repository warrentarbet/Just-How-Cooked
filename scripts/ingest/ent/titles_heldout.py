import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import titles_build
import titles_lib
from lib import net, stage

SELF = "scripts/ingest/ent/titles_heldout.py"
SOURCE = "U.S. Census Bureau, public sample of industry and occupation write-ins, American Community Survey 2024; 2018 Census occupation code list"
URL = "https://www.census.gov/topics/employment/industry-occupation/guidance/indexes.html"


def main():
    mapping = titles_build.census_code_map()
    known = set(mapping.values())
    resolver = titles_lib.load_staged()
    rows = []
    total = resolved = 0
    tune = tune_hit = 0
    for title, census in titles_build.census_writeins():
        if census not in known:
            continue
        total += 1
        blind = titles_build.blind_slice(title)
        outcome = resolver.resolve(title)
        predicted = mapping.get(outcome["soc"], "") if outcome["soc"] else ""
        if outcome["soc"]:
            resolved += 1
        if not blind:
            tune += 1
            if predicted and predicted == census:
                tune_hit += 1
        rows.append([title, census, outcome["soc"], predicted, outcome["method"], "blind" if blind else "tune"])
    count = stage.write_csv("titles/heldout_writeins.csv", ["title", "census_code", "reference_soc", "reference_census_code", "reference_method", "slice"], rows)
    stage.register(
        "titles/heldout_writeins", "titles/heldout_writeins.csv", [],
        stage.columns(
            ("title", "string", "", "occupation as the respondent wrote it"),
            ("census_code", "string", "", "2018 Census occupation code assigned by Census staff"),
            ("reference_soc", "string", "", "SOC 2018 code the reference resolver gives the title; empty when it resolves nothing"),
            ("reference_census_code", "string", "", "Census occupation code that holds reference_soc"),
            ("reference_method", "string", "", "exact, suffix, grams or none"),
            ("slice", "string", "", "tune: used to choose parameters, calibrate confidence and set the engine's thresholds; blind: one title in five by a hash of the normalized title, used for nothing but the final measurement"),
        ),
        SOURCE, URL, "2024", count, license_name="U.S. government work, public domain", built_by=SELF,
        coverage={"write_ins": total, "resolved": resolved, "tune_rows": tune, "blind_rows": total - tune, "census_code_match_tune": round(tune_hit / max(1, tune), 4)},
        notes="The held-out benchmark of the title resolver: none of these titles was used to build the resolver tables. A port is right when it gives reference_soc for every row; its accuracy is the share of rows whose answer falls in census_code. The same title can appear under several codes because respondents in different occupations write the same words. Only the tuning slice is scored here; the blind slice is scored by scripts/ingest/ent/measure/measure.mjs --blind, once, after everything else is fixed.",
    )
    pairs = sorted(mapping.items())
    stage.write_csv("titles/soc_census.csv", ["soc", "census_code"], pairs)
    stage.register(
        "titles/soc_census", "titles/soc_census.csv", ["soc"],
        stage.columns(("soc", "string", "", "SOC 2018 detailed occupation"), ("census_code", "string", "", "2018 Census occupation code that holds it, as the resolver evaluation maps it")),
        "U.S. Census Bureau, 2018 Census occupation code list with SOC equivalents", URL, "2018", len(pairs), license_name="U.S. government work, public domain", built_by=SELF,
        coverage={"soc": len(pairs), "census_codes": len(known)},
        notes="Exact SOC matches first, then every detailed code under a Census pattern that ends in X or 0. Used only to score the resolver against the write-ins.",
    )
    sys.stderr.write(f"heldout: {total} write-ins, {resolved} resolved, {tune_hit / max(1, tune):.4f} of the {tune} tuning rows in the Census code; {len(pairs)} SOC codes mapped at {net.now_iso()}\n")


if __name__ == "__main__":
    main()
