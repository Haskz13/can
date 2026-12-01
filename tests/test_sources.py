import json
from datetime import date
from pathlib import Path

from leadgen.config import Config
from leadgen.scoring import rank
from leadgen.sources import csv_import, seao

FIX = Path(__file__).parent / "fixtures"


def test_csv_import_maps_columns():
    opps = csv_import.parse(FIX / "export.csv")
    assert len(opps) == 2 and opps[0].buyer == "City of Ottawa" and opps[0].closing.day == 20
    leads = rank(opps, Config(), date(2026, 9, 29))
    assert [l.opp.title for l in leads] == ["Leadership Development Program for Managers"]


def _rel(tag, status="active", title="Formation en leadership", date_="2026-09-25T10:00:00-04:00"):
    return {"ocid": "o1", "date": date_, "tag": [tag], "buyer": {"name": "CSS"}, "parties": [],
            "tender": {"title": title, "status": status, "procurementMethodDetails": "Avis",
                       "tenderPeriod": {"startDate": "2026-09-25T10:00:00-04:00", "endDate": "2026-10-20T11:00:00-04:00"},
                       "items": [{"description": "Formation", "classification": {"scheme": "UNSPSC", "id": "86101700", "description": "Formation"}}],
                       "documents": [{"url": "https://seao.example/1"}]}}


def test_seao_keeps_active_drops_awarded(tmp_path):
    f = tmp_path / "hebdo_1.json"
    f.write_text(json.dumps({"releases": [_rel("tender")]}))
    assert [o.title for o in seao.parse([f])] == ["Formation en leadership"]
    f.write_text(json.dumps({"releases": [_rel("tender"), _rel("contract", status="complete", date_="2026-09-28T10:00:00-04:00")]}))
    assert seao.parse([f]) == []


def test_awards_recompete_window_and_scoring(tmp_path):
    from leadgen.sources import awards
    hdr = ["referenceNumber-numeroReference", "amendmentNumber-numeroModification", "title-titre-eng", "contractEndDate-dateFinContrat",
           "contractAmount-montantContrat", "totalContractValue-valeurTotaleContrat", "awardStatus-attributionStatut-eng",
           "supplierLegalName-nomLegalFournisseur-eng", "contractingEntityName-nomEntitContractante-eng"]
    rows = [["A1", "000", "First aid training", "2027-03-31", "100000", "0", "Active", "Acme Training", "CSC"],
            ["A1", "001", "First aid training", "2027-03-31", "250000", "0", "Active", "Acme Training", "CSC"],
            ["B1", "000", "Snow removal", "2027-03-31", "90000", "0", "Active", "X", "CSC"],
            ["C1", "000", "Leadership training", "2026-10-01", "90000", "0", "Active", "Y", "CSC"]]
    f = tmp_path / "2026-2027-awardNotice-avisAttribution.csv"
    import csv
    with f.open("w", newline="") as fh:
        w = csv.writer(fh); w.writerow(hdr); w.writerows(rows)
    today = date(2026, 12, 1)
    opps = awards.parse([f], today=today, min_days=60, max_days=540)
    assert sorted(o.ref for o in opps) == ["A1", "B1"] and next(o for o in opps if o.ref == "A1").amount == 250000
    leads = rank(opps, Config(), today)
    assert [l.opp.ref for l in leads] == ["A1"] and leads[0].stage == "re-compete" and "Acme Training" in " ".join(leads[0].reasons)
