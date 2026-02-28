#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
OpenAlex - Analisi collaborazioni Puglia (IN/OUT) + partner ITA/estero + funders - Le query vengono fatte in automatico su openalex,
 usando i filtri per cercare i lavori con almeno un'autorship pugliese (in qualsiasi posizione) e poi classificandoli in IN/OUT a seconda 
 se la posizione è solo middle (IN) o include first/last (OUT).
- OUT: almeno un'autorship pugliese in posizione first o last
- IN:  autorship pugliesi solo middle
"""

import argparse
import json
import os
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Set, Tuple


import requests


PUGLIA_INSTITUTIONS_INCLUDE = [
    "i68618741", "i142910587", "i106296451", "i5561750", "i4210108634",
    "i4210166808", "i4210144761", "i4210099368", "i4210148743",
    "i4210131270", "i4210117053", "i4210122493",
]
PUGLIA_INSTITUTIONS_EXCLUDE = ["i4210155236"]  # CNR (da escludere)

# Query testuale (presa dalla tua URL, ma in forma non-url-encoded)
SEARCH_QUERY = (
    '"blue economy" OR "blue growth" OR "ocean economy" OR "marine economy" OR '
    '"economia blu" OR "crescita blu" OR "crescita del blu" OR '
    'fisheries OR fishing OR aquaculture OR mariculture OR "fish farming" OR seafood OR '
    '"marine biotechnology" OR microalgae OR macroalgae OR seaweed OR algae OR '
    '"offshore wind" OR "marine renewable energy" OR "wave energy" OR "tidal energy" OR '
    '"blue energy" OR desalination OR "seawater desalination" OR "marine spatial planning" OR '
    '"blue carbon" OR seagrass OR posidonia OR benthic OR "marine ecology" OR '
    '"marine biodiversity" OR "maritime transport" OR shipping OR "port infrastructure" OR '
    'shipbuilding OR "ship repair" OR "naval architecture" OR boatbuilding OR yacht* OR '
    '"coastal management" OR "coastal erosion" OR shoreline OR "coastal zone" OR '
    '"coastal tourism" OR "marine tourism" OR "nautical tourism" OR "cruise tourism" OR '
    'microplastic* OR "marine littering" OR "marine pollution" OR "port"'
)

def partner_institution_map(
    authorships: List[dict],
    puglia_set: Set[str],
    exclude_set: Set[str],
) -> Dict[str, Tuple[str, str]]:
    """
    Istituti partner deduplicati per work:
    - Esclude istituti pugliesi (match su id o lineage)
    - Esclude istituti in exclude_set (match su id o lineage)
    Ritorna dict: {inst_id_short: (display_name, country_code)}
    """
    out: Dict[str, Tuple[str, str]] = {}

    for a in authorships or []:
        for inst in (a.get("institutions") or []):
            if is_excluded_inst(inst, exclude_set):
                continue
            if is_puglia_inst(inst, puglia_set):
                continue

            iid = normalize_openalex_id(inst.get("id"))
            if not iid:
                continue

            name = inst.get("display_name") or iid
            cc = (inst.get("country_code") or "").upper()

            # dedup per work: se lo vediamo già, non serve riscrivere
            out.setdefault(iid, (name, cc))

    return out

def partner_country_set(authorships: List[dict], puglia_set: Set[str], exclude_set: Set[str]) -> Set[str]:
    """
    Paesi partner deduplicati per work, estratti da institutions.country_code.
    - Include "IT" solo se esiste almeno un'istituzione IT non-pugliese (inter-regionale).
    - Include paesi esteri (cc != IT) se presenti.
    """
    partner_cc: Set[str] = set()

    for a in authorships or []:
        for inst in (a.get("institutions") or []):
            if is_excluded_inst(inst, exclude_set):
                continue
            cc = (inst.get("country_code") or "").upper()
            if not cc:
                continue

            if cc == "IT":
                # IT conta solo se NON è Puglia
                if not is_puglia_inst(inst, puglia_set):
                    partner_cc.add("IT")
            else:
                partner_cc.add(cc)

    return partner_cc
def normalize_openalex_id(x: Optional[str]) -> Optional[str]:
    """Normalize OpenAlex IDs to short lowercase form (e.g., i68618741, f123...)."""
    if not x:
        return None
    x = x.strip()
    if "/" in x:
        x = x.rstrip("/").split("/")[-1]
    return x.lower()


def to_path_id(short_id: str) -> str:
    """Convert short id (i686...) to path id (I686...) for /institutions/<id>."""
    short_id = normalize_openalex_id(short_id) or ""
    if not short_id:
        return short_id
    return short_id[0].upper() + short_id[1:]


def polite_sleep(attempt: int) -> None:
    time.sleep(min(8, 0.7 * (2 ** attempt)))


def openalex_get(session: requests.Session, url: str, params: dict, max_retries: int = 6) -> dict:
    for attempt in range(max_retries):
        try:
            # prepara la request per vedere la query string finale
            req = requests.Request("GET", url, params=params)
            prepped = session.prepare_request(req)
            print(f"[DEBUG] GET {prepped.url}", file=sys.stderr)

            r = session.send(prepped, timeout=60)

            if r.status_code in (429, 500, 502, 503, 504):
                polite_sleep(attempt)
                continue
            r.raise_for_status()
            return r.json()
        except requests.RequestException as e:
            if attempt == max_retries - 1:
                raise
            polite_sleep(attempt)
    raise RuntimeError("openalex_get: retries exhausted")


def build_filter(from_year: int, to_year: int) -> str:
    include_lineage = "|".join(PUGLIA_INSTITUTIONS_INCLUDE)
    exclude_lineage = "|".join(PUGLIA_INSTITUTIONS_EXCLUDE)
    parts = [
        f"title_and_abstract.search:{SEARCH_QUERY}",
        "authorships.countries:IT",
        f"publication_year:{from_year}-{to_year}",
        f"authorships.institutions.lineage:{include_lineage}",
    ]
    # escludi CNR (lineage)
    if exclude_lineage:
        parts.append(f"authorships.institutions.lineage:!{exclude_lineage}")
    return ",".join(parts)


@dataclass
class InstCounts:
    in_total: int = 0
    out_total: int = 0
    in_vs_italy_other: int = 0
    out_vs_italy_other: int = 0
    in_vs_foreign: int = 0
    out_vs_foreign: int = 0

    def total(self) -> int:
        return self.in_total + self.out_total


def is_puglia_inst(inst_obj: dict, puglia_set: Set[str]) -> bool:
    iid = normalize_openalex_id(inst_obj.get("id"))
    lineage = inst_obj.get("lineage") or []
    lineage_norm = [normalize_openalex_id(x) for x in lineage]
    candidates = [iid] + lineage_norm
    return any(c in puglia_set for c in candidates if c)


def is_excluded_inst(inst_obj: dict, exclude_set: Set[str]) -> bool:
    iid = normalize_openalex_id(inst_obj.get("id"))
    lineage = inst_obj.get("lineage") or []
    lineage_norm = [normalize_openalex_id(x) for x in lineage]
    candidates = [iid] + lineage_norm
    return any(c in exclude_set for c in candidates if c)


def classify_work_in_out(authorships: List[dict], puglia_set: Set[str], exclude_set: Set[str]) -> Tuple[str, Dict[str, Set[str]]]:
    """
    Returns:
      - work_class in {"IN","OUT"}
      - puglia_positions_by_inst: {puglia_inst_id: {"first"/"middle"/"last"}}
    """
    puglia_positions_by_inst: Dict[str, Set[str]] = defaultdict(set)

    for a in authorships or []:
        pos = a.get("author_position")
        insts = a.get("institutions") or []
        for inst in insts:
            if is_excluded_inst(inst, exclude_set):
                continue
            if is_puglia_inst(inst, puglia_set):
                # scegli l'ID "leader" puglia: preferisci il lineage che matcha, altrimenti l'id
                iid = normalize_openalex_id(inst.get("id"))
                lineage = [normalize_openalex_id(x) for x in (inst.get("lineage") or [])]
                puglia_match = next((x for x in lineage if x in puglia_set), None)
                key = puglia_match or iid
                if key:
                    if pos in ("first", "middle", "last"):
                        puglia_positions_by_inst[key].add(pos)

    # regola IN/OUT a livello work
    any_first_last = any(("first" in ps or "last" in ps) for ps in puglia_positions_by_inst.values())
    work_class = "OUT" if any_first_last else "IN"
    return work_class, puglia_positions_by_inst


def partner_flags_and_countries(authorships: List[dict], puglia_set: Set[str], exclude_set: Set[str]) -> Tuple[bool, Set[str]]:
    """
    partner_italy_other: esiste almeno un'istituzione IT che NON è puglia
    foreign_countries: set di country_code != IT presenti nelle istituzioni (o fallback authorship.countries)
    """
    partner_italy_other = False
    foreign_countries: Set[str] = set()

    # 1) usa institutions se presenti
    saw_any_institution = False
    for a in authorships or []:
        insts = a.get("institutions") or []
        if insts:
            saw_any_institution = True
        for inst in insts:
            if is_excluded_inst(inst, exclude_set):
                continue
            cc = (inst.get("country_code") or "").upper()
            if not cc:
                continue
            if cc == "IT":
                if not is_puglia_inst(inst, puglia_set):
                    partner_italy_other = True
            else:
                foreign_countries.add(cc)

    # 2) fallback: authorship.countries (utile se institutions vuote)
    if not saw_any_institution:
        for a in authorships or []:
            for cc in (a.get("countries") or []):
                cc = (cc or "").upper()
                if not cc:
                    continue
                if cc != "IT":
                    foreign_countries.add(cc)

    return partner_italy_other, foreign_countries


def fetch_institution_names(session: requests.Session, base_url: str, ids: Iterable[str], mailto: Optional[str], api_key: Optional[str]) -> Dict[str, str]:
    out = {}
    for sid in ids:
        sid_norm = normalize_openalex_id(sid)
        if not sid_norm:
            continue
        url = f"{base_url}/institutions/{to_path_id(sid_norm)}"
        params = {}
        if mailto:
            params["mailto"] = mailto
        if api_key:
            params["api_key"] = api_key
        params["select"] = "id,display_name"
        try:
            j = openalex_get(session, url, params)
            out[sid_norm] = j.get("display_name") or sid_norm
        except Exception:
            out[sid_norm] = sid_norm
    return out


def format_table(headers: List[str], rows: List[List[str]]) -> str:
    widths = [len(h) for h in headers]
    for r in rows:
        for i, cell in enumerate(r):
            widths[i] = max(widths[i], len(str(cell)))
    sep = " | "
    line = "-+-".join("-" * w for w in widths)
    out = []
    out.append(sep.join(h.ljust(widths[i]) for i, h in enumerate(headers)))
    out.append(line)
    for r in rows:
        out.append(sep.join(str(r[i]).ljust(widths[i]) for i in range(len(headers))))
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-year", type=int, default=2014)
    ap.add_argument("--to-year", type=int, default=2024)
    ap.add_argument("--per-page", type=int, default=200)
    ap.add_argument("--mailto", type=str, default=os.getenv("OPENALEX_MAILTO"))
    ap.add_argument("--api-key", type=str, default=os.getenv("OPENALEX_API_KEY"))
    ap.add_argument("--base-url", type=str, default="https://api.openalex.org")
    ap.add_argument("--output-json", type=str, default="openalex_full_results.json")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    puglia_set = set(normalize_openalex_id(x) for x in PUGLIA_INSTITUTIONS_INCLUDE)
    exclude_set = set(normalize_openalex_id(x) for x in PUGLIA_INSTITUTIONS_EXCLUDE)

    filt = build_filter(args.from_year, args.to_year)

    session = requests.Session()
    session.headers.update({
        "User-Agent": "openalex-puglia-collab/1.0 (+https://api.openalex.org)"
    })

    # Nomi istituti pugliesi
    inst_names = fetch_institution_names(session, args.base_url, puglia_set, args.mailto, args.api_key)

    # Aggregati globali
    total_works = 0
    total_in = 0
    total_out = 0
    all_results: List[dict] = []

    works_with_italy_other = Counter({"IN": 0, "OUT": 0})
    works_with_foreign = Counter({"IN": 0, "OUT": 0})
    works_mixed = Counter({"IN": 0, "OUT": 0})
    works_only_puglia = Counter({"IN": 0, "OUT": 0})

    # Per istituto puglia
    inst_counts: Dict[str, InstCounts] = defaultdict(InstCounts)

    # Funders
    funded_works = Counter({"IN": 0, "OUT": 0})
    funder_counts = Counter()                 # totale
    funder_counts_by_class = {"IN": Counter(), "OUT": Counter()}


    inst_partner_total = Counter()                    # works per istituto partner
    inst_partner_by_class = {"IN": Counter(), "OUT": Counter()}  # separati IN/OUT
    inst_partner_meta = {}  # inst_id -> (display_name, country_code)

    #countries
    country_counts_total = Counter()                 # works per paese partner
    country_counts_by_class = {"IN": Counter(), "OUT": Counter()}  # works per paese partner, separati IN/OUT
    # Cursor paging
    cursor = "*"
    works_url = f"{args.base_url}/works"
    select_fields = "id,title,authorships,funders,publication_year"

    while True:
        params = {
            "filter": filt,
            "select": select_fields,
            "per-page": min(max(args.per_page, 1), 200),
            "cursor": cursor,
        }
        if args.mailto:
            params["mailto"] = args.mailto
        if args.api_key:
            params["api_key"] = args.api_key

        j = openalex_get(session, works_url, params)

        results = j.get("results") or []
        if not results:
            break
        all_results.extend(results)

        for w in results:
            total_works += 1
            authorships = w.get("authorships") or []

            work_class, puglia_positions_by_inst = classify_work_in_out(authorships, puglia_set, exclude_set)
            if work_class == "OUT":
                total_out += 1
            else:
                total_in += 1
    
            partner_countries = partner_country_set(authorships, puglia_set, exclude_set)
            for cc in partner_countries:
                country_counts_total[cc] += 1
                country_counts_by_class[work_class][cc] += 1
    
            partner_institutions = partner_institution_map(authorships, puglia_set, exclude_set)
            for inst_id, (name, country_code) in partner_institutions.items():
                inst_partner_total[inst_id] += 1
                inst_partner_by_class[work_class][inst_id] += 1
                inst_partner_meta.setdefault(inst_id, (name, country_code))
                # if inst_id not in inst_partner_meta:
                #     inst_partner_meta[inst_id] = (name, country_code)
                                          
            partner_ita_other, foreign_countries = partner_flags_and_countries(authorships, puglia_set, exclude_set)
            has_foreign = len(foreign_countries) > 0

            if partner_ita_other:
                works_with_italy_other[work_class] += 1
            if has_foreign:
                works_with_foreign[work_class] += 1
            if partner_ita_other and has_foreign:
                works_mixed[work_class] += 1
            if (not partner_ita_other) and (not has_foreign):
                works_only_puglia[work_class] += 1

            # aggiorna per istituto puglia (un work può contare per più istituti puglia)
            for puglia_inst_id in puglia_positions_by_inst.keys():
                ic = inst_counts[puglia_inst_id]
                if work_class == "OUT":
                    ic.out_total += 1
                    if partner_ita_other:
                        ic.out_vs_italy_other += 1
                    if has_foreign:
                        ic.out_vs_foreign += 1
                else:
                    ic.in_total += 1
                    if partner_ita_other:
                        ic.in_vs_italy_other += 1
                    if has_foreign:
                        ic.in_vs_foreign += 1

            # Funders (Work.funders è lista di dehydrated funder objects)
            funders = w.get("funders") or []
            if funders:
                funded_works[work_class] += 1
                # conteggio "works per funder" (dedup per work)
                seen = set()
                for f in funders:
                    fid = normalize_openalex_id(f.get("id"))
                    if not fid:
                        continue
                    if fid in seen:
                        continue
                    seen.add(fid)
                    name = f.get("display_name") or fid
                    key = f"{name} ({fid})"
                    funder_counts[key] += 1
                    funder_counts_by_class[work_class][key] += 1

        cursor = (j.get("meta") or {}).get("next_cursor")
        if args.verbose:
            print(f"Fetched {total_works} works... next_cursor={'OK' if cursor else 'NONE'}", file=sys.stderr)
        if not cursor:
            break

    # Salva una risposta OpenAlex-like unica, senza paginazione
    combined_openalex = {
        "meta": {
            "count": len(all_results),
            "page": 1,
            "per_page": len(all_results),
            "next_cursor": None,
        },
        "results": all_results,
    }
    with open(args.output_json, "w", encoding="utf-8") as f:
        json.dump(combined_openalex, f, ensure_ascii=False, indent=2)
    if args.verbose:
        print(f"Saved merged OpenAlex JSON to {args.output_json}", file=sys.stderr)

    # ===== STAMPA RISULTATI =====
    print("\n=== OpenAlex | Puglia collaborations (IN/OUT) ===")
    print(f"Totale articoli (works): {total_works}")
    print(f"OUT (Puglia leader: first/last): {total_out}")
    print(f"IN  (Puglia middle):            {total_in}")

    print("\n--- Partner type (work-level) ---")
    print(f"Con partner Italia (esclusa Puglia): IN={works_with_italy_other['IN']} OUT={works_with_italy_other['OUT']}")
    print(f"Con partner esteri (esclusa Italia): IN={works_with_foreign['IN']} OUT={works_with_foreign['OUT']}")
    print(f"Misti (Italia+estero):               IN={works_mixed['IN']} OUT={works_mixed['OUT']}")
    print(f"Solo Puglia (nessun partner esterno): IN={works_only_puglia['IN']} OUT={works_only_puglia['OUT']}")


    print("\n--- Paesi partner (da institutions.country_code), works deduplicati per work-paese ---")
    if country_counts_total:
        top = country_counts_total.most_common(50)  # cambia 50 se vuoi
        rows = []
        for cc, tot in top:
            rows.append([cc, str(tot), str(country_counts_by_class["OUT"][cc]), str(country_counts_by_class["IN"][cc])])
        print(format_table(["Paese", "Works", "OUT", "IN"], rows))
    else:
        print("Nessun paese partner rilevato (controlla coverage institutions.country_code).")

    
    # Classifica istituti
    rows = []
    for inst_id, c in inst_counts.items():
        name = inst_names.get(inst_id, inst_id)
        rows.append([
            name,
            inst_id,
            str(c.total()),
            str(c.out_total),
            str(c.in_total),
            str(c.out_vs_italy_other),
            str(c.in_vs_italy_other),
            str(c.out_vs_foreign),
            str(c.in_vs_foreign),
        ])

    rows.sort(key=lambda r: int(r[2]), reverse=True)

    print("\n--- Classifica istituti pugliesi (conteggi per istituto) ---")
    headers = [
        "Istituto", "OpenAlexID",
        "Tot", "OUT", "IN",
        "OUT_vs_IT(no Puglia)", "IN_vs_IT(no Puglia)",
        "OUT_vs_Estero", "IN_vs_Estero",
    ]
    if rows:
        print(format_table(headers, rows))
    else:
        print("Nessun risultato per gli istituti indicati (controlla filtri/query).")

    # Funders
    print("\n--- Finanziatori (da Work.funders) ---")
    print(f"Works con almeno 1 funder: IN={funded_works['IN']} OUT={funded_works['OUT']} (tot={funded_works['IN']+funded_works['OUT']})")
    if funder_counts:
        top = funder_counts.most_common(15)
        frows = []
        for k, v in top:
            frows.append([k, str(v), str(funder_counts_by_class["OUT"][k]), str(funder_counts_by_class["IN"][k])])
        print(format_table(["Funder", "Works", "OUT", "IN"], frows))
    else:
        print("Nessun funder trovato nei works estratti (copertura funding può variare per anno/campo).")
    print("\n--- Istituti partner (non Puglia), works deduplicati per work-istituto ---")
    if inst_partner_total:
        top = inst_partner_total.most_common(50)  # cambia 50 se vuoi
        rows = []
        for inst_id, tot in top:
            name, cc = inst_partner_meta.get(inst_id, (inst_id, ""))
            rows.append([
                name,
                inst_id,
                cc,
                str(tot),
                str(inst_partner_by_class["OUT"][inst_id]),
                str(inst_partner_by_class["IN"][inst_id]),
            ])
        print(format_table(["Istituto", "OpenAlexID", "Paese", "Works", "OUT", "IN"], rows))
    else:
        print("Nessun istituto partner rilevato.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
