#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Pattern, Tuple

import numpy as np
import pandas as pd


# NUTS2 -> regione italiana (Eurostat)
NUTS2_REGION_MAP: Dict[str, str] = {
    "ITC1": "Piemonte",
    "ITC2": "Valle d'Aosta/Valee d'Aoste",
    "ITC3": "Liguria",
    "ITC4": "Lombardia",
    "ITH1": "Provincia Autonoma di Bolzano/Bozen",
    "ITH2": "Provincia Autonoma di Trento",
    "ITH3": "Veneto",
    "ITH4": "Friuli-Venezia Giulia",
    "ITH5": "Emilia-Romagna",
    "ITI1": "Toscana",
    "ITI2": "Umbria",
    "ITI3": "Marche",
    "ITI4": "Lazio",
    "ITF1": "Abruzzo",
    "ITF2": "Molise",
    "ITF3": "Campania",
    "ITF4": "Puglia",
    "ITF5": "Basilicata",
    "ITF6": "Calabria",
    "ITG1": "Sicilia",
    "ITG2": "Sardegna",
}

# =========================================
# BLUE FILTER (allineato a blue_cinea_italia.py)
# Versione English-first con fallback italiano.
# =========================================
CORE_PATTERNS: List[str] = [
    r"\bblue\s+growth\b",
    r"\bblue\s+economy\b",
    r"\bocean\s+economy\b",
    r"\bmarine\s+economy\b",
    r"\beconomia\s+blu\b",
    r"\bcrescita\s+blu\b",
    r"\beconomia\s+del\s+mare\b",
    r"\bfisher\w*\b",
    r"\bfish\w*\b",
    r"\baquaculture\b",
    r"\bmariculture\b",
    r"\bseafood\b",
    r"\bpesca\b",
    r"\bittic\w*\b",
    r"\bacquacoltur\w*\b",
    r"\bmaricoltur\w*\b",
    r"\bport\w*\b",
    r"\bshipping\b",
    r"\bmaritime\b",
    r"\bnaval\b",
    r"\bshipbuild\w*\b",
    r"\bcantieristic\w*\b",
    r"\bnautic\w*\b",
    r"\byacht\w*\b",
    r"\boffshore\s+wind\b",
    r"\bwave\s+energy\b",
    r"\btidal\s+energy\b",
    r"\bmarine\s+renewable\b",
    r"\bblue\s+energy\b",
    r"\bmarine\s+biotech\w*\b",
    r"\bmicroalg\w*\b",
    r"\bmacroalg\w*\b",
    r"\bseaweed\b",
    r"\balga\w*\b",
    r"\bdesalin\w*\b",
    r"\bseawater\s+desalin\w*\b",
]

EXTENDED_PATTERNS: List[str] = [
    r"\bcoast\w*\b",
    r"\bshoreline\b",
    r"\bcoastal\s+erosion\b",
    r"\badapt\w*\b.*\bcoast\w*\b",
    r"\bcostier\w*\b",
    r"\berosion\w*\s+costier\w*\b",
    r"\bdifesa\s+della\s+costa\b",
    r"\bripasciment\w*\b",
    r"\badattament\w*\s+climatic\w*\b.*\bcostier\w*\b",
    r"\bmarine\s+ecolog\w*\b",
    r"\bmarine\s+biodivers\w*\b",
    r"\becosistem\w*\s+marin\w*\b",
    r"\bbiodiversit\w*\s+marin\w*\b",
    r"\bmarine\s+protected\s+area\w*\b",
    r"\bare\w*\s+marin\w*\s+protett\w*\b",
    r"\bposidoni\w*\b",
    r"\bseagrass\b",
    r"\bblue\s+carbon\b",
    r"\bcarbonio\s+blu\b",
    r"\bmicroplastic\w*\b",
    r"\bmarine\s+litter\w*\b",
    r"\bmarine\s+pollution\b",
    r"\binquinament\w*\s+marin\w*\b",
]

NEGATIVE_PATTERNS: List[str] = [
    r"\bdrinking\s+water\b",
    r"\bpotable\s+water\b",
    r"\bwater\s+supply\b",
    r"\bwater\s+distribution\b",
    r"\bidropotabil\w*\b",
    r"\bacqua\s+potabil\w*\b",
    r"\bpotabilizzazion\w*\b",
    r"\badduttric\w*\b",
    r"\bacquedott\w*\b",
    r"\birrig\w*\b",
    r"\bserbato\w*\b",
    r"\binvas\w*\b",
    r"\bdig\w*\b",
]

CORE_RX = re.compile("|".join(f"(?:{p})" for p in CORE_PATTERNS), flags=re.IGNORECASE)
EXT_RX = re.compile("|".join(f"(?:{p})" for p in EXTENDED_PATTERNS), flags=re.IGNORECASE)
NEG_RX = re.compile("|".join(f"(?:{p})" for p in NEGATIVE_PATTERNS), flags=re.IGNORECASE)

BLUE_WATER_CONTEXT = re.compile(
    r"(desalin\w*|seawater|sea\b|ocean\w*|mare\b|marin\w*|costier\w*|coast\w*|litor\w*|"
    r"wastewater|sewage|treatment\s+plant|depur\w*|reflui|fognatur\w*|collettor\w*|"
    r"bathing\s+water|balneazion\w*)",
    flags=re.IGNORECASE,
)


def load_json_as_df(path: Path) -> pd.DataFrame:
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError(f"Formato non supportato in {path}: attesa lista JSON.")
    return pd.DataFrame(data)


def to_numeric(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce").fillna(0.0)


def clean_string(series: pd.Series) -> pd.Series:
    return series.fillna("").astype(str).str.strip()


def first_available_column(df: pd.DataFrame, candidates: Iterable[str]) -> Optional[str]:
    for c in candidates:
        if c in df.columns:
            return c
    return None


def aggregate_join(series: pd.Series, sep: str = " | ") -> str:
    vals = [str(v).strip() for v in series.dropna().astype(str) if str(v).strip()]
    if not vals:
        return ""
    return sep.join(sorted(set(vals)))


def build_topic_agg(topics_df: pd.DataFrame) -> pd.DataFrame:
    expected = {"projectID", "topic", "title"}
    if not expected.issubset(topics_df.columns):
        return pd.DataFrame(columns=["projectID", "topic_codes", "topic_titles"])
    out = (
        topics_df.groupby("projectID", dropna=False)
        .agg(
            topic_codes=("topic", aggregate_join),
            topic_titles=("title", aggregate_join),
        )
        .reset_index()
    )
    return out


def build_legal_basis_agg(legal_df: pd.DataFrame) -> pd.DataFrame:
    expected = {"projectID", "legalBasis", "title"}
    if not expected.issubset(legal_df.columns):
        return pd.DataFrame(columns=["projectID", "legal_basis_codes", "legal_basis_titles"])
    out = (
        legal_df.groupby("projectID", dropna=False)
        .agg(
            legal_basis_codes=("legalBasis", aggregate_join),
            legal_basis_titles=("title", aggregate_join),
        )
        .reset_index()
    )
    return out


def extract_nuts2(nuts_code: Any) -> str:
    if nuts_code is None:
        return ""
    c = str(nuts_code).strip().upper()
    if not c.startswith("IT"):
        return ""
    if len(c) >= 4:
        return c[:4]
    return ""


def compile_terms_regex(terms: Iterable[str]) -> Pattern[str]:
    pats: List[str] = []
    for term in terms:
        t = str(term).strip().lower()
        if not t:
            continue
        if t.endswith("*"):
            stem = re.escape(t[:-1])
            pats.append(rf"\b{stem}\w*\b")
        else:
            esc = re.escape(t).replace(r"\ ", r"\s+")
            if re.fullmatch(r"[a-z0-9_]+", t):
                pats.append(rf"\b{esc}\b")
            else:
                pats.append(esc)
    if not pats:
        return re.compile(r"$a")
    return re.compile("|".join(f"(?:{p})" for p in pats), flags=re.IGNORECASE)


def load_extra_terms(terms_file: Optional[Path]) -> List[str]:
    if terms_file is None:
        return []
    if not terms_file.exists():
        raise FileNotFoundError(f"File termini non trovato: {terms_file}")
    terms: List[str] = []
    for line in terms_file.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        terms.append(s)
    return terms


def blue_score_and_class(text: str, extra_rx: Optional[Pattern[str]] = None) -> Tuple[int, int, int, int, str]:
    """
    Ritorna:
    - score totale
    - hit_core (0/1)
    - hit_extended (0/1)
    - hit_bonus (0..3)
    - blue_class: NON_BLUE / CORE / EXTENDED / MIXED
    """
    t = (text or "").lower()

    if NEG_RX.search(t) and not BLUE_WATER_CONTEXT.search(t):
        return 0, 0, 0, 0, "NON_BLUE"

    hit_core = 1 if CORE_RX.search(t) else 0
    hit_ext = 1 if EXT_RX.search(t) else 0
    if extra_rx is not None and extra_rx.search(t):
        hit_ext = 1

    bonus = 0

    def has(p: str) -> bool:
        return bool(re.search(p, t, flags=re.IGNORECASE))

    if has(r"\bport\w*\b") and has(r"\b(logistic\w*|infrastruttur\w*|terminal|intermodal\w*)\b"):
        bonus += 1
    if has(r"\b(coast\w*|costier\w*)\b") and has(r"\b(erosion\w*|ripasciment\w*|adapt\w*|adattament\w*)\b"):
        bonus += 1
    if has(r"\bmarin\w*\b") and has(r"\b(pollution|litter|microplastic\w*|inquinament\w*|rifiut\w*)\b"):
        bonus += 1

    score = (3 * hit_core) + (1 * hit_ext) + bonus

    if score <= 0:
        blue_class = "NON_BLUE"
    elif hit_core and hit_ext:
        blue_class = "MIXED"
    elif hit_core:
        blue_class = "CORE"
    else:
        blue_class = "EXTENDED"

    return score, hit_core, hit_ext, bonus, blue_class


def build_project_df(
    project_df: pd.DataFrame,
    topics_df: pd.DataFrame,
    legal_df: pd.DataFrame,
) -> pd.DataFrame:
    if "id" not in project_df.columns:
        raise ValueError("project.json non contiene la colonna 'id'.")

    projects = project_df.copy()
    projects = projects.rename(columns={"id": "projectID"})
    projects["projectID"] = to_numeric(projects["projectID"]).astype("int64")

    for c in ["acronym", "title", "objective", "keywords", "topics", "legalBasis", "status", "frameworkProgramme"]:
        if c in projects.columns:
            projects[c] = clean_string(projects[c])
        else:
            projects[c] = ""

    for c in ["ecMaxContribution", "totalCost"]:
        if c in projects.columns:
            projects[c] = to_numeric(projects[c])
        else:
            projects[c] = 0.0

    topic_agg = build_topic_agg(topics_df)
    legal_agg = build_legal_basis_agg(legal_df)

    projects = projects.merge(topic_agg, on="projectID", how="left")
    projects = projects.merge(legal_agg, on="projectID", how="left")
    projects["topic_codes"] = clean_string(projects.get("topic_codes", pd.Series(dtype=str)))
    projects["topic_titles"] = clean_string(projects.get("topic_titles", pd.Series(dtype=str)))
    projects["legal_basis_codes"] = clean_string(projects.get("legal_basis_codes", pd.Series(dtype=str)))
    projects["legal_basis_titles"] = clean_string(projects.get("legal_basis_titles", pd.Series(dtype=str)))

    return projects


def build_italian_partnership_df(org_df: pd.DataFrame) -> pd.DataFrame:
    required = {"projectID", "organisationID", "country"}
    missing = required - set(org_df.columns)
    if missing:
        raise ValueError(f"organization.json non contiene le colonne obbligatorie: {sorted(missing)}")

    org = org_df.copy()

    org["projectID"] = to_numeric(org["projectID"]).astype("int64")
    org["organisationID"] = to_numeric(org["organisationID"]).astype("int64")
    org["country"] = clean_string(org["country"]).str.upper()

    for c in ["role", "city", "name", "shortName", "activityType", "nutsCode", "postCode"]:
        if c in org.columns:
            org[c] = clean_string(org[c])
        else:
            org[c] = ""

    for c in ["ecContribution", "netEcContribution", "totalCost"]:
        if c in org.columns:
            org[c] = to_numeric(org[c])
        else:
            org[c] = 0.0

    if "order" in org.columns:
        org["order"] = to_numeric(org["order"]).astype("int64")
    else:
        org["order"] = -1

    # Deduplica partnership: una riga per ente/progetto/ruolo/ordine.
    dedupe_keys = ["projectID", "organisationID", "order", "role"]
    org = org.drop_duplicates(subset=dedupe_keys, keep="first").copy()

    # Importo da allocare: priorita a ecContribution, fallback netEcContribution.
    org["partner_contribution_eur"] = np.where(
        org["ecContribution"] > 0,
        org["ecContribution"],
        org["netEcContribution"],
    )
    org["partner_contribution_eur"] = to_numeric(org["partner_contribution_eur"])

    it = org[org["country"] == "IT"].copy()
    it["nuts2"] = it["nutsCode"].map(extract_nuts2)
    it["region_name"] = it["nuts2"].map(NUTS2_REGION_MAP).fillna("Regione non determinata")

    return it


def mark_blue_projects(
    projects_df: pd.DataFrame,
    threshold: int = 2,
    extra_terms: Optional[List[str]] = None,
) -> pd.DataFrame:
    proj = projects_df.copy()
    text_fields = ["title", "objective", "keywords", "topic_titles"]
    for c in text_fields:
        if c not in proj.columns:
            proj[c] = ""
    haystack = proj[text_fields].fillna("").astype(str).agg(" ".join, axis=1)

    extra_rx = compile_terms_regex(extra_terms or []) if extra_terms else None
    scores = haystack.apply(lambda t: blue_score_and_class(t, extra_rx=extra_rx))

    proj["_BLUE_SCORE"] = scores.apply(lambda x: x[0]).astype(int)
    proj["_HIT_CORE"] = scores.apply(lambda x: x[1]).astype(int)
    proj["_HIT_EXT"] = scores.apply(lambda x: x[2]).astype(int)
    proj["_HIT_BONUS"] = scores.apply(lambda x: x[3]).astype(int)
    proj["BLUE_CLASS"] = scores.apply(lambda x: x[4])
    proj["_IS_BLUE"] = proj["_BLUE_SCORE"] >= int(threshold)

    return proj


def aggregate_region_metrics(df: pd.DataFrame) -> pd.DataFrame:
    grouped_partnership = (
        df.groupby(["nuts2", "region_name"], dropna=False)
        .agg(
            n_partnerships=("organisationID", "count"),
            n_organizations=("organisationID", pd.Series.nunique),
            funding_total_eur=("partner_contribution_eur", "sum"),
            funding_blue_eur=("partner_contribution_eur", lambda s: float(s[df.loc[s.index, "_IS_BLUE"]].sum())),
        )
        .reset_index()
    )

    # Per conteggi progetto-regione deduplica su (regione, progetto)
    proj_reg = (
        df.sort_values("partner_contribution_eur", ascending=False)
        .drop_duplicates(subset=["nuts2", "region_name", "projectID"], keep="first")
        .copy()
    )
    grouped_proj = (
        proj_reg.groupby(["nuts2", "region_name"], dropna=False)
        .agg(
            n_projects=("projectID", "count"),
            n_projects_blue=("_IS_BLUE", "sum"),
            n_projects_blue_core=("BLUE_CLASS", lambda s: int((s == "CORE").sum())),
            n_projects_blue_extended=("BLUE_CLASS", lambda s: int((s == "EXTENDED").sum())),
            n_projects_blue_mixed=("BLUE_CLASS", lambda s: int((s == "MIXED").sum())),
        )
        .reset_index()
    )

    grouped = grouped_partnership.merge(
        grouped_proj,
        on=["nuts2", "region_name"],
        how="left",
        validate="one_to_one",
    )
    for c in ["n_projects", "n_projects_blue", "n_projects_blue_core", "n_projects_blue_extended", "n_projects_blue_mixed"]:
        grouped[c] = grouped[c].fillna(0).astype(int)

    grouped["share_blue_funding"] = np.where(
        grouped["funding_total_eur"] > 0,
        grouped["funding_blue_eur"] / grouped["funding_total_eur"],
        np.nan,
    )
    grouped["share_blue_projects"] = np.where(
        grouped["n_projects"] > 0,
        grouped["n_projects_blue"] / grouped["n_projects"],
        np.nan,
    )
    return grouped.sort_values("funding_total_eur", ascending=False).reset_index(drop=True)


def build_italy_summary(df: pd.DataFrame) -> Dict[str, Any]:
    proj_it = (
        df.sort_values("partner_contribution_eur", ascending=False)
        .drop_duplicates(subset=["projectID"], keep="first")
        .copy()
    )

    total_projects = int(proj_it["projectID"].nunique())
    total_orgs = int(df["organisationID"].nunique())
    total_partnerships = int(len(df))
    funding_total = float(df["partner_contribution_eur"].sum())

    blue_df = df[df["_IS_BLUE"]].copy()
    blue_projects = int(blue_df["projectID"].nunique())
    blue_partnerships = int(len(blue_df))
    blue_funding = float(blue_df["partner_contribution_eur"].sum())

    blue_proj_it = proj_it[proj_it["_IS_BLUE"]].copy()
    blue_projects_core = int((blue_proj_it["BLUE_CLASS"] == "CORE").sum())
    blue_projects_extended = int((blue_proj_it["BLUE_CLASS"] == "EXTENDED").sum())
    blue_projects_mixed = int((blue_proj_it["BLUE_CLASS"] == "MIXED").sum())

    return {
        "italy_projects_total": total_projects,
        "italy_organizations_total": total_orgs,
        "italy_partnerships_total": total_partnerships,
        "italy_funding_total_eur": funding_total,
        "italy_projects_blue": blue_projects,
        "italy_projects_blue_core": blue_projects_core,
        "italy_projects_blue_extended": blue_projects_extended,
        "italy_projects_blue_mixed": blue_projects_mixed,
        "italy_partnerships_blue": blue_partnerships,
        "italy_funding_blue_eur": blue_funding,
        "italy_share_blue_funding": (blue_funding / funding_total) if funding_total else 0.0,
        "italy_share_blue_projects": (blue_projects / total_projects) if total_projects else 0.0,
    }


def add_specialization_indices(region_df: pd.DataFrame, italy_summary: Dict[str, Any]) -> pd.DataFrame:
    out = region_df.copy()
    it_share_fin = italy_summary.get("italy_share_blue_funding", 0.0)
    it_share_prj = italy_summary.get("italy_share_blue_projects", 0.0)
    out["lq_blue_funding"] = np.where(
        it_share_fin > 0,
        out["share_blue_funding"] / it_share_fin,
        np.nan,
    )
    out["lq_blue_projects"] = np.where(
        it_share_prj > 0,
        out["share_blue_projects"] / it_share_prj,
        np.nan,
    )
    return out


def run_analysis(
    data_dir: Path,
    out_dir: Path,
    threshold: int = 2,
    terms_file: Optional[Path] = None,
    prefix: str = "cordis_italy",
) -> Tuple[pd.DataFrame, pd.DataFrame, Dict[str, Any]]:
    project_path = data_dir / "project.json"
    organization_path = data_dir / "organization.json"
    topics_path = data_dir / "topics.json"
    legal_basis_path = data_dir / "legalBasis.json"

    project_df = load_json_as_df(project_path)
    org_df = load_json_as_df(organization_path)
    topics_df = load_json_as_df(topics_path) if topics_path.exists() else pd.DataFrame()
    legal_df = load_json_as_df(legal_basis_path) if legal_basis_path.exists() else pd.DataFrame()

    projects = build_project_df(project_df, topics_df, legal_df)
    it_partners = build_italian_partnership_df(org_df)

    # Mantieni solo progetti con almeno una partnership italiana.
    it_project_ids = set(it_partners["projectID"].unique().tolist())
    projects_it = projects[projects["projectID"].isin(it_project_ids)].copy()

    extra_terms = load_extra_terms(terms_file)
    projects_it = mark_blue_projects(projects_it, threshold=threshold, extra_terms=extra_terms)

    merged = it_partners.merge(
        projects_it[
            [
                "projectID",
                "acronym",
                "title",
                "objective",
                "keywords",
                "topic_codes",
                "topic_titles",
                "legalBasis",
                "legal_basis_titles",
                "frameworkProgramme",
                "fundingScheme",
                "status",
                "startDate",
                "endDate",
                "ecMaxContribution",
                "totalCost",
                "_BLUE_SCORE",
                "_HIT_CORE",
                "_HIT_EXT",
                "_HIT_BONUS",
                "BLUE_CLASS",
                "_IS_BLUE",
            ]
        ],
        on="projectID",
        how="left",
        validate="many_to_one",
    )
    merged["_BLUE_SCORE"] = merged["_BLUE_SCORE"].fillna(0).astype(int)
    merged["_HIT_CORE"] = merged["_HIT_CORE"].fillna(0).astype(int)
    merged["_HIT_EXT"] = merged["_HIT_EXT"].fillna(0).astype(int)
    merged["_HIT_BONUS"] = merged["_HIT_BONUS"].fillna(0).astype(int)
    merged["BLUE_CLASS"] = merged["BLUE_CLASS"].fillna("NON_BLUE")
    merged["_IS_BLUE"] = merged["_IS_BLUE"].fillna(False)

    region_df = aggregate_region_metrics(merged)
    italy_summary = build_italy_summary(merged)
    region_df = add_specialization_indices(region_df, italy_summary)

    out_dir.mkdir(parents=True, exist_ok=True)
    merged.to_csv(out_dir / f"{prefix}_partnerships.csv", index=False, encoding="utf-8")
    region_df.to_csv(out_dir / f"{prefix}_by_region.csv", index=False, encoding="utf-8")
    with (out_dir / f"{prefix}_summary.json").open("w", encoding="utf-8") as f:
        json.dump(italy_summary, f, ensure_ascii=False, indent=2)

    return merged, region_df, italy_summary


def build_parser() -> argparse.ArgumentParser:
    script_dir = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(
        description="Analisi CORDIS Horizon per Italia/regioni con allocazione fondi per partnership e filtro Blue Growth."
    )
    ap.add_argument(
        "--data-dir",
        type=Path,
        default=script_dir,
        help="Directory con project.json, organization.json, topics.json, legalBasis.json",
    )
    ap.add_argument(
        "--out-dir",
        type=Path,
        default=script_dir / "outputs",
        help="Directory output CSV/JSON",
    )
    ap.add_argument(
        "--threshold",
        type=int,
        default=2,
        help="Soglia Blue score (come blue_cinea_italia.py): 1 inclusivo, 2 bilanciato, 3+ piu stringente",
    )
    ap.add_argument(
        "--terms-file",
        type=Path,
        default=None,
        help="File testo (1 termine per riga) per estendere i pattern Blue oltre il dizionario base",
    )
    ap.add_argument(
        "--prefix",
        type=str,
        default="cordis_italy",
        help="Prefisso file output",
    )
    return ap


def main() -> None:
    args = build_parser().parse_args()
    _, region_df, summary = run_analysis(
        data_dir=args.data_dir,
        out_dir=args.out_dir,
        threshold=args.threshold,
        terms_file=args.terms_file,
        prefix=args.prefix,
    )

    print("\n=== RISULTATI ITALIA ===")
    print(f"Progetti (almeno 1 partner IT): {summary['italy_projects_total']}")
    print(f"Partnership italiane: {summary['italy_partnerships_total']}")
    print(f"Organizzazioni italiane: {summary['italy_organizations_total']}")
    print(f"Finanziamenti Italia (somma quote partner): € {summary['italy_funding_total_eur']:.2f}")
    print(f"Progetti Blue: {summary['italy_projects_blue']}")
    print(
        "  - CORE: {core} | EXTENDED: {ext} | MIXED: {mix}".format(
            core=summary["italy_projects_blue_core"],
            ext=summary["italy_projects_blue_extended"],
            mix=summary["italy_projects_blue_mixed"],
        )
    )
    print(f"Finanziamenti Blue: € {summary['italy_funding_blue_eur']:.2f}")
    print(f"Quota Blue su finanziamenti: {summary['italy_share_blue_funding']:.4%}")
    print(f"Quota Blue su progetti: {summary['italy_share_blue_projects']:.4%}")

    print("\n=== TOP 10 REGIONI PER FINANZIAMENTO ===")
    cols = [
        "nuts2",
        "region_name",
        "n_projects",
        "n_organizations",
        "funding_total_eur",
        "n_projects_blue",
        "funding_blue_eur",
        "lq_blue_funding",
    ]
    print(region_df[cols].head(10).to_string(index=False))


if __name__ == "__main__":
    main()
