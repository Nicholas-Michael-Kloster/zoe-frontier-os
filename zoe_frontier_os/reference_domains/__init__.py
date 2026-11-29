"""Public-Interest, Scientific & Medical Research Reference Architecture Domains (R6 / M3).

Strictly lawful, defensive, non-operational, non-clinical, offline-verifiable
pure-stdlib reference modules grounded in Kloster A_tau(p), Theorem 15 consensus,
and OperationalPipeline stage separation (executed=False, sentience_claimed=False,
cure_claim=False, flight_control_authorized=False, tokens_used=0).
"""

from __future__ import annotations

from typing import Any

from zoe_frontier_os.metacognition import canonical_sha256

from . import (
    amazon_resilience,
    cern_helios,
    cia_ach,
    dea_supply,
    dhs_cisa,
    fbi_forensics,
    medical_research,
    nasa_spacecraft,
    nsa_crypto,
    usaf_avionics,
)

REFERENCE_DOMAINS: dict[str, dict[str, Any]] = {
    "cern_helios": {
        "title": "CERN HELIOS Trigger Filtration & Blind Controls",
        "module": "zoe_frontier_os.reference_domains.cern_helios",
        "non_operational": True,
        "non_clinical": True,
        "synthetic_only": True,
    },
    "nsa_crypto": {
        "title": "NSA Defensive Cryptography & CNSA 2.0 Readiness",
        "module": "zoe_frontier_os.reference_domains.nsa_crypto",
        "non_operational": True,
        "non_clinical": True,
        "synthetic_only": True,
    },
    "cia_ach": {
        "title": "CIA ICD-203 Analysis of Competing Hypotheses",
        "module": "zoe_frontier_os.reference_domains.cia_ach",
        "non_operational": True,
        "non_clinical": True,
        "synthetic_only": True,
    },
    "fbi_forensics": {
        "title": "FBI Lawful Forensics Custody & Privacy Oversight",
        "module": "zoe_frontier_os.reference_domains.fbi_forensics",
        "non_operational": True,
        "non_clinical": True,
        "synthetic_only": True,
    },
    "usaf_avionics": {
        "title": "U.S. Air Force Non-Operational Avionics Advisory",
        "module": "zoe_frontier_os.reference_domains.usaf_avionics",
        "non_operational": True,
        "non_clinical": True,
        "synthetic_only": True,
    },
    "nasa_spacecraft": {
        "title": "NASA CCSDS Telemetry & Safe-Mode Advisory",
        "module": "zoe_frontier_os.reference_domains.nasa_spacecraft",
        "non_operational": True,
        "non_clinical": True,
        "synthetic_only": True,
    },
    "dhs_cisa": {
        "title": "DHS / CISA Read-Only ICS/SCADA & KEV Triage",
        "module": "zoe_frontier_os.reference_domains.dhs_cisa",
        "non_operational": True,
        "non_clinical": True,
        "synthetic_only": True,
    },
    "dea_supply": {
        "title": "DEA DSCSA Synthetic Pedigree & Diversion Monitor",
        "module": "zoe_frontier_os.reference_domains.dea_supply",
        "non_operational": True,
        "non_clinical": True,
        "synthetic_only": True,
    },
    "amazon_resilience": {
        "title": "Amazon Fulfillment Resilience, IAM & SLA Monitor",
        "module": "zoe_frontier_os.reference_domains.amazon_resilience",
        "non_operational": True,
        "non_clinical": True,
        "synthetic_only": True,
    },
    "medical_research": {
        "title": "Medical Research Non-Clinical Simulator & FHIR De-ID",
        "module": "zoe_frontier_os.reference_domains.medical_research",
        "non_operational": True,
        "non_clinical": True,
        "synthetic_only": True,
    },
}


def run_all_reference_domains() -> dict[str, Any]:
    """Run all 10 reference domain demos offline and return an epistemically gated report."""
    modules = {
        "cern_helios": cern_helios,
        "nsa_crypto": nsa_crypto,
        "cia_ach": cia_ach,
        "fbi_forensics": fbi_forensics,
        "usaf_avionics": usaf_avionics,
        "nasa_spacecraft": nasa_spacecraft,
        "dhs_cisa": dhs_cisa,
        "dea_supply": dea_supply,
        "amazon_resilience": amazon_resilience,
        "medical_research": medical_research,
    }
    results = {name: mod.run_demo() for name, mod in modules.items()}
    out: dict[str, Any] = {
        "contract": "zoe-reference-domain-suite/v1",
        "domain_count": len(results),
        "domains": results,
        "synthetic_only": True,
        "offline_only": True,
        "non_operational": True,
        "non_clinical": True,
        "educational_simulation_only": True,
        "executed": False,
        "sentience_claimed": False,
        "cure_claim": False,
        "flight_control_authorized": False,
        "tokens_used": 0,
    }
    out["report_sha256"] = canonical_sha256(out)
    return out


run_all_demos = run_all_reference_domains

__all__ = [
    "REFERENCE_DOMAINS",
    "amazon_resilience",
    "cern_helios",
    "cia_ach",
    "dea_supply",
    "dhs_cisa",
    "fbi_forensics",
    "medical_research",
    "nasa_spacecraft",
    "nsa_crypto",
    "run_all_demos",
    "run_all_reference_domains",
    "usaf_avionics",
]
