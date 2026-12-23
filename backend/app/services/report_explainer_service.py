import logging
import os
import re
from typing import Dict, List, Optional

import httpx

from app.core.config import settings

logger = logging.getLogger("medicare_ai.report_explainer")

REPORT_DISCLAIMER = (
    "Educational Summary Only: This AI report explainer translates common medical terms into plain language "
    "to help you prepare for your doctor's consultation. It does not diagnose medical conditions, "
    "replace laboratory reference ranges, or provide treatment advice."
)

CLINICAL_KNOWLEDGE_BASE = [
    {
        "patterns": [r"\bhemoglobin\b", r"\bhb\b", r"\bhgb\b"],
        "term": "Hemoglobin (Hb)",
        "meaning": "A protein in red blood cells that carries oxygen throughout your body.",
        "question": "Is my hemoglobin level within the expected reference range for my age and sex?",
    },
    {
        "patterns": [r"\bwbc\b", r"\bwhite blood cell", r"\bleukocyte"],
        "term": "White Blood Cells (WBC)",
        "meaning": "Immune system cells that help protect the body against infection and inflammation.",
        "question": "Do my WBC and differential counts suggest anything that needs follow-up?",
    },
    {
        "patterns": [r"\bplatelet", r"\bplt\b"],
        "term": "Platelets (PLT)",
        "meaning": "Tiny blood cell fragments that help your blood clot normally to stop bleeding.",
        "question": "Are my platelet counts stable or do they need repeat monitoring?",
    },
    {
        "patterns": [r"\bhba1c\b", r"\ba1c\b", r"\bglucose\b", r"\bfasting blood sugar\b", r"\bfbs\b"],
        "term": "Blood Glucose / HbA1c",
        "meaning": "Measures blood sugar levels; HbA1c reflects average blood sugar over the past 2-3 months.",
        "question": "What target glucose or HbA1c range should I aim for with diet and lifestyle?",
    },
    {
        "patterns": [r"\bcholesterol\b", r"\bldl\b", r"\bhdl\b", r"\btriglyceride", r"\blipid"],
        "term": "Lipid Profile (Cholesterol / LDL / HDL / Triglycerides)",
        "meaning": "Measures different types of fats in the blood linked to heart and blood vessel health.",
        "question": "How should we interpret my LDL, HDL, and triglyceride balance together?",
    },
    {
        "patterns": [r"\btsh\b", r"\bthyroid\b", r"\bt3\b", r"\bt4\b"],
        "term": "Thyroid Panel (TSH / T3 / T4)",
        "meaning": "Hormones that regulate metabolism, energy levels, body temperature, and heart rate.",
        "question": "Is my thyroid function balanced, or should we recheck TSH in a few months?",
    },
    {
        "patterns": [r"\bcreatinine\b", r"\begfr\b", r"\bbun\b", r"\burea\b", r"\bkidney\b"],
        "term": "Kidney Function (Creatinine / eGFR / BUN)",
        "meaning": "Indicators of how effectively your kidneys are filtering waste from the bloodstream.",
        "question": "Are my kidney filtration markers normal for my hydration and age?",
    },
    {
        "patterns": [r"\balt\b", r"\bast\b", r"\bsgpt\b", r"\bsgot\b", r"\bbilirubin\b", r"\bliver\b"],
        "term": "Liver Enzymes & Bilirubin (ALT / AST / LFT)",
        "meaning": "Enzymes and pigments evaluated to check liver cell health and bile processing.",
        "question": "Are any liver enzyme variations mild/temporary or worth re-testing?",
    },
    {
        "patterns": [r"\bvitamin d\b", r"\b25-oh\b", r"\bvitamin b12\b", r"\bb12\b"],
        "term": "Vitamins (Vitamin D / Vitamin B12)",
        "meaning": "Essential nutrients supporting bone strength, nerve function, and energy metabolism.",
        "question": "Do I need dietary adjustments or clinician-guided supplementation for these vitamins?",
    },
    {
        "patterns": [r"\bcrp\b", r"\besr\b"],
        "term": "Inflammation Markers (CRP / ESR)",
        "meaning": "Non-specific indicators that rise when there is inflammation somewhere in the body.",
        "question": "What could explain an elevated or normal inflammation marker in my context?",
    },
]

URGENT_REPORT_FLAGS = [
    "critical",
    "panic value",
    "urgent",
    "troponin",
    "st elevation",
    "acute hemorrhage",
    "pneumothorax",
]


def extract_text_from_stored_document(stored_path: str, mime_type: str) -> str:
    if not stored_path or not os.path.exists(stored_path):
        return ""
    if mime_type == "text/plain" or stored_path.lower().endswith(".txt"):
        with open(stored_path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read(12000)
    # Try basic PDF text extraction if plain ASCII strings exist
    if mime_type == "application/pdf" or stored_path.lower().endswith(".pdf"):
        try:
            with open(stored_path, "rb") as f:
                raw = f.read(300000)
            chunks = re.findall(rb"[A-Za-z0-9.,:%/\-\s]{6,}", raw)
            text = " ".join(c.decode("latin-1", errors="ignore") for c in chunks)
            return text[:8000]
        except Exception:
            return ""
    return ""


async def _call_llm_explainer(report_text: str) -> Optional[str]:
    prompt = (
        "Explain this medical/lab report in clear, calm, plain English for a patient. "
        "Do NOT diagnose diseases and do NOT prescribe treatment. Highlight key markers mentioned "
        "and suggest 3 practical questions for their doctor.\n\nReport:\n"
        + report_text[:4000]
    )
    pref = settings.AI_PROVIDER.lower().strip()
    if pref == "openai_compatible" and settings.AI_API_KEY:
        try:
            url = settings.AI_API_BASE_URL.rstrip("/") + "/chat/completions"
            async with httpx.AsyncClient(timeout=12.0) as client:
                r = await client.post(
                    url,
                    headers={"Authorization": f"Bearer {settings.AI_API_KEY}"},
                    json={
                        "model": settings.AI_MODEL,
                        "messages": [{"role": "user", "content": prompt}],
                        "temperature": 0.2,
                        "max_tokens": 450,
                    },
                )
                if r.status_code == 200:
                    return r.json()["choices"][0]["message"]["content"].strip()
        except Exception as exc:
            logger.warning("LLM report explainer fallback: %s", exc)
    elif pref == "ollama":
        try:
            url = settings.OLLAMA_BASE_URL.rstrip("/") + "/api/generate"
            async with httpx.AsyncClient(timeout=10.0) as client:
                r = await client.post(
                    url,
                    json={"model": settings.OLLAMA_MODEL, "prompt": prompt, "stream": False},
                )
                if r.status_code == 200:
                    return (r.json().get("response") or "").strip() or None
        except Exception as exc:
            logger.info("Ollama report explainer unavailable: %s", exc)
    return None


async def explain_medical_report(report_text: str) -> dict:
    clean_text = (report_text or "").strip()
    lower = clean_text.lower()

    is_urgent = any(flag in lower for flag in URGENT_REPORT_FLAGS)

    key_terms: List[Dict[str, str]] = []
    questions: List[str] = []
    for entry in CLINICAL_KNOWLEDGE_BASE:
        if any(re.search(pat, lower) for pat in entry["patterns"]):
            key_terms.append({"term": entry["term"], "meaning": entry["meaning"]})
            questions.append(entry["question"])

    # Also detect explicit numeric flags like "High", "Low", "Elevated", "Normal"
    flagged_lines = []
    for line in clean_text.splitlines():
        l_low = line.lower()
        if any(k in l_low for k in ("high", "low", "elevated", "abnormal", "borderline")):
            stripped = line.strip()
            if stripped:
                flagged_lines.append(stripped[:140])

    llm_summary = await _call_llm_explainer(clean_text)
    if llm_summary:
        provider_used = settings.AI_PROVIDER.lower().strip()
        summary = llm_summary
    else:
        provider_used = "rule_based"
        if key_terms:
            names = ", ".join(k["term"] for k in key_terms[:5])
            summary = (
                f"I identified {len(key_terms)} common clinical marker(s) in your report ({names}). "
                "Below is a plain-language breakdown of what each marker measures so you can discuss your exact reference ranges with your doctor."
            )
            if flagged_lines:
                summary += f"\n\nLines marked for review in your text: {'; '.join(flagged_lines[:3])}."
        else:
            summary = (
                "I reviewed your report text. While no standard lab abbreviations (such as Hb, WBC, HbA1c, TSH, Cholesterol, or Creatinine) "
                "were directly matched, please share the full report with your consulting doctor so they can interpret it alongside your clinical history."
            )

    if is_urgent:
        summary = (
            "URGENT NOTE: Your report text contains terms often associated with urgent/critical lab alerts. "
            "Please contact your ordering doctor or visit the nearest Emergency Department promptly.\n\n"
            + summary
        )

    if not questions:
        questions = [
            "Which values in this report are most important for my current symptoms?",
            "Do any results require a repeat test or specialist referral?",
            "Are there lifestyle or dietary steps recommended before my next follow-up?",
        ]

    return {
        "summary": summary,
        "key_terms": key_terms,
        "questions_for_doctor": questions[:5],
        "is_urgent_notice": is_urgent,
        "provider_used": provider_used,
        "disclaimer": REPORT_DISCLAIMER,
    }
