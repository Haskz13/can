"""CanadaBuys award notices: real contract values + supplier + end date.

Training contracts that expire in the next ~2-18 months are re-compete leads: the buyer will
have to run a new procurement, and the incumbent, value and contact are already public.
"""
from __future__ import annotations

import csv
import io
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

from ..models import Opportunity
from .canadabuys import BASE, _codes, _date, _get

csv.field_size_limit(10**9)


def _fy_files(today: date, years: int) -> list[str]:
    start = today.year if today.month >= 4 else today.year - 1
    return [f"{y}-{y + 1}-awardNotice-avisAttribution.csv" for y in range(start, start - years, -1)]


def download(cache_dir: Path, years: int, today: date | None = None) -> list[Path]:
    today = today or date.today()
    cache_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, name in enumerate(_fy_files(today, years)):
        dest = cache_dir / name
        if i == 0 or not dest.exists():  # past fiscal years rarely change; refresh the current one
            req = urllib.request.Request(BASE + name, headers={"User-Agent": "leadgen/0.1"})
            try:
                with urllib.request.urlopen(req, timeout=180) as r:
                    dest.write_bytes(r.read())
            except urllib.error.HTTPError:
                continue
        paths.append(dest)
    return paths


def _num(s: str) -> float:
    try:
        return float((s or "0").replace(",", "").replace("$", ""))
    except ValueError:
        return 0.0


def parse(paths: list[Path], today: date | None = None, min_days: int = 0, max_days: int = 10_000) -> list[Opportunity]:
    """Latest amendment per award, still active, ending inside [min_days, max_days]."""
    today = today or date.today()
    latest: dict[str, dict] = {}
    for path in paths:
        for row in csv.DictReader(io.StringIO(path.read_text(encoding="utf-8-sig", errors="replace"))):
            ref = row.get("referenceNumber-numeroReference", "").strip()
            end = _date(row.get("contractEndDate-dateFinContrat", ""))
            if not ref or not end or not (min_days <= (end - today).days <= max_days):
                continue
            if row.get("awardStatus-attributionStatut-eng", "").strip().lower() not in ("active", ""):
                continue
            if ref not in latest or row.get("amendmentNumber-numeroModification", "") >= latest[ref].get("amendmentNumber-numeroModification", ""):
                latest[ref] = row
    out = []
    for ref, r in latest.items():
        amount = max(_num(r.get("totalContractValue-valeurTotaleContrat", "")), _num(r.get("contractAmount-montantContrat", "")))
        title = r.get("title-titre-eng", "").strip() or r.get("title-titre-fra", "").strip()
        out.append(Opportunity(
            source="CanadaBuys award", ref=ref, title=title,
            description=r.get("awardDescription-descriptionAttribution-eng", "").strip(),
            buyer=r.get("contractingEntityName-nomEntitContractante-eng", "").strip(),
            city=r.get("contractingEntityAddressCity-entiteContractanteAdresseVille-eng", "").strip(),
            province=r.get("contractingEntityAddressProvince-entiteContractanteAdresseProvince-eng", "").strip(),
            notice_type="Expiring contract", procurement_method=r.get("procurementMethod-methodeApprovisionnement-eng", "").strip(),
            status="Awarded", published=_date(r.get("publicationDate-datePublication", "")), closing=None,
            contract_start=_date(r.get("contractStartDate-contratDateDebut", "")),
            contract_end=_date(r.get("contractEndDate-dateFinContrat", "")),
            unspsc=_codes(r.get("unspsc", "")), gsin=_codes(r.get("gsin-nibs", "")),
            unspsc_desc=r.get("unspscDescription-eng", "").replace("\n", "; ").replace("*", ""), regions="",
            contact_name=r.get("contactInfoName-informationsContactNom", "").strip(),
            contact_email=r.get("contactInfoEmail-informationsContactCourriel", "").strip(),
            contact_phone=r.get("contactInfoPhone-contactInfoTelephone", "").strip(),
            url=f"https://canadabuys.canada.ca/en/tender-opportunities/award-notice/{ref}",
            amount=amount or None, incumbent=r.get("supplierLegalName-nomLegalFournisseur-eng", "").strip(), kind="recompete",
        ))
    return out


def fetch(cache_dir: Path, years: int, min_days: int, max_days: int, offline: bool = False) -> list[Opportunity]:
    paths = sorted(cache_dir.glob("*-awardNotice-avisAttribution.csv"), reverse=True)[:years] if offline else download(cache_dir, years)
    return parse(paths, min_days=min_days, max_days=max_days)
