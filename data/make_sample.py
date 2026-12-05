"""Generate the SYNTHETIC clinical corpus (PDF / DOCX / FHIR JSON). No real PHI.
Run: python data/make_sample.py   -> data/sample/<tenant>/*"""
import json
from pathlib import Path

OUT = Path(__file__).parent / "sample"

DOCS = {
    "demo-hospital": {
        "DDI_CYP450_Guideline.pdf": """# CYP450 Drug Interaction Guideline
## Enzyme Inhibition
Fluconazole strongly inhibits CYP2C9.
Clarithromycin strongly inhibits CYP3A4.
Amiodarone inhibits CYP2C9 and CYP3A4.
Omeprazole inhibits CYP2C19.
## Substrate Metabolism
Warfarin is metabolized by CYP2C9.
Simvastatin is metabolized by CYP3A4.
Clopidogrel is metabolized by CYP2C19.
Apixaban is metabolized by CYP3A4.
## Clinically Significant Interactions
Fluconazole interacts with Warfarin. Co-prescription raises INR and bleeding risk; reduce warfarin dose and monitor INR.
Clarithromycin interacts with Simvastatin. Co-prescription raises rhabdomyolysis risk; withhold simvastatin during clarithromycin therapy.
Amiodarone interacts with Warfarin.
Omeprazole interacts with Clopidogrel. Reduced antiplatelet activation is documented.
Coumadin interacts with Diflucan. This brand-name labelling maps to the same generic interaction record.
""",
        "Anticoagulant_Formulary.docx": """# Anticoagulant Formulary 2026
## Indications
Warfarin is indicated for Atrial fibrillation.
Apixaban is indicated for Atrial fibrillation.
Rivaroxaban is indicated for Atrial fibrillation.
Apixaban is a member of DOAC.
Rivaroxaban is a member of DOAC.
## Coverage
Warfarin is covered under Formulary Tier 1.
Apixaban is covered under Formulary Tier 3.
## Dose Adjustment Table
| Drug | Condition | Adjustment |
| Apixaban | CKD stage 4 | Reduce to 2.5 mg twice daily when two of age 80 or older, weight 60 kg or less, creatinine 1.5 mg/dL or higher apply |
| Rivaroxaban | CKD stage 4 | Reduce to 15 mg once daily at CrCl 15-50 mL/min |
| Warfarin | CKD stage 4 | Start at a lower dose and monitor INR more frequently |
## Warnings
Apixaban requires dose adjustment in CKD stage 4. Do not apply dosing table rows without the warning above.
""",
        "Renal_Dosing_SOP.pdf": """# Renal Dosing Standard Operating Procedure
## Scope
Renal Dosing Policy RD-07 applies to CKD stage 4.
Renal Dosing Policy RD-07 mandates nephrology co-signature for any renally cleared drug order.
Chronic kidney disease stage 4 is coded as ICD-10 N18.4.
## Drug Specific Rules
Metformin is contraindicated in CKD stage 4.
Lisinopril requires dose adjustment in CKD stage 4.
Simvastatin requires dose adjustment in CKD stage 4.
Rivaroxaban requires dose adjustment in CKD stage 4.
| Drug | Condition | Adjustment |
| Metformin | CKD stage 4 | Contraindicated when eGFR is below 30 mL/min/1.73m2 |
| Lisinopril | CKD stage 4 | Start at 2.5 mg daily and monitor potassium and creatinine |
""",
        "PriorAuth_Policy_Manual.docx": """# Prior Authorization Policy Manual
## Anticoagulants
Apixaban requires prior authorization under PA-ANTICOAG-01.
Rivaroxaban requires prior authorization under PA-ANTICOAG-01.
PA-ANTICOAG-01 mandates documented INR instability on Warfarin before approval.
Apixaban requires step therapy with Warfarin.
## Antiplatelets
Clopidogrel requires prior authorization under PA-ANTIPLT-03.
PA-ANTIPLT-03 mandates a documented PPI interaction review before approval.
PA-ANTIPLT-03 applies to Acute coronary syndrome.
Clopidogrel is indicated for Acute coronary syndrome.
## Step Therapy
Step Therapy Policy ST-03 mandates metformin as first-line therapy.
Step Therapy Policy ST-03 applies to Type 2 diabetes.
## Procedure Billing
CPT 93000 is covered under Formulary Tier 1.
CPT 93000 is coded as electrocardiogram billing code.
""",
        "Statin_Lipid_Protocol.pdf": """# Statin and Lipid Protocol
## Indications
Simvastatin is indicated for Hyperlipidemia.
Simvastatin is a member of Statin.
Hyperlipidemia is coded as ICD-10 E78.5.
## Coverage
Simvastatin is covered under Formulary Tier 1.
## Safety
Simvastatin is contraindicated in CKD stage 4 at 80 mg doses.
Clarithromycin interacts with Simvastatin and must not be co-prescribed.
""",
        "Diabetes_Hypertension_Protocol.docx": """# Diabetes and Hypertension Protocol
## Diabetes
Metformin is indicated for Type 2 diabetes.
Type 2 diabetes is coded as ICD-10 E11.9.
Metformin is covered under Formulary Tier 1.
## Hypertension
Lisinopril is indicated for Hypertension.
Hypertension is coded as ICD-10 I10.
Lisinopril is covered under Formulary Tier 1.
## Atrial Fibrillation Coding
Atrial fibrillation is coded as ICD-10 I48.91.
""",
        "Antiplatelet_PPI_Guideline.pdf": """# Antiplatelet and PPI Guideline
## Acute Coronary Syndrome
Clopidogrel is indicated for Acute coronary syndrome.
Acute coronary syndrome is coded as ICD-10 I24.9.
Clopidogrel is covered under Formulary Tier 3.
## PPI Co-prescription
Omeprazole interacts with Clopidogrel. Prefer a PPI without CYP2C19 inhibition when co-prescribing.
Omeprazole is covered under Formulary Tier 1.
""",
        "HIPAA_DISHA_Manual.pdf": """# HIPAA and DISHA Privacy Manual
## Minimum Necessary
HIPAA Minimum Necessary Standard mandates disclosure of the minimum PHI required for the stated purpose.
## Consent
DISHA Consent Requirement mandates explicit patient consent before sharing digital health data.
DISHA Consent Requirement is governed by HIPAA Minimum Necessary Standard for operational reporting.
## Handling Rules
The AI engine never outputs names, MRNs, SSNs, phone numbers, emails or addresses. All outputs are redacted.
""",
    },
    # second tenant: proves hospital_tenant_id isolation (conflicting coverage fact)
    "other-hospital": {
        "Tenant_B_Formulary.docx": """# Other Hospital Formulary
## Coverage
Apixaban is covered under Formulary Tier 1.
Apixaban requires prior authorization under PA-ANTICOAG-01.
""",
    },
}


def write_pdf(path: Path, text: str):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=A4)
    y = 800
    for line in text.splitlines():
        import textwrap
        for seg in (textwrap.wrap(line, 95) or [""]):
            if y < 50:
                c.showPage(); y = 800
            c.setFont("Helvetica", 9)
            c.drawString(40, y, seg.encode("latin-1", "replace").decode("latin-1"))
            y -= 12
    c.save()


def write_docx(path: Path, text: str):
    import docx
    d = docx.Document()
    for line in text.splitlines():
        if line.startswith("## "):
            d.add_heading(line[3:], 2)
        elif line.startswith("# "):
            d.add_heading(line[2:], 1)
        elif line.strip():
            d.add_paragraph(line)
    d.save(str(path))


def write_fhir(path: Path):
    bundle = {
        "resourceType": "Bundle", "type": "collection", "id": "formulary-bundle-1",
        "entry": [
            {"resource": {"resourceType": "MedicationKnowledge", "id": "mk-warfarin",
                          "code": {"coding": [{"system": "RxNorm", "code": "11289", "display": "Warfarin"}]},
                          "contraindication": [{"display": "Atrial fibrillation with active major bleeding"}]}},
            {"resource": {"resourceType": "MedicationKnowledge", "id": "mk-metformin",
                          "code": {"coding": [{"system": "RxNorm", "code": "6809", "display": "Metformin"}]},
                          "contraindication": [{"display": "CKD stage 4"}]}},
            {"resource": {"resourceType": "MedicationKnowledge", "id": "mk-apixaban",
                          "code": {"coding": [{"system": "RxNorm", "code": "1364430", "display": "Apixaban"}]}}},
            {"resource": {"resourceType": "Patient", "id": "pt-9001",
                          "name": [{"text": "Patient Name: Ravi Kumar Sharma"}],
                          "identifier": [{"value": "MRN: MRN-4471829"}],
                          "telecom": [{"value": "ravi.sharma@example.com"}, {"value": "555-123-4567"}],
                          "note": "SSN 123-45-6789 DOB: 1971-03-04 Aadhaar 1234 5678 9012. Synthetic test record."}},
        ]}
    path.write_text(json.dumps(bundle, indent=2))


def main():
    for tenant, docs in DOCS.items():
        d = OUT / tenant
        d.mkdir(parents=True, exist_ok=True)
        for name, text in docs.items():
            (write_pdf if name.endswith(".pdf") else write_docx)(d / name, text)
    write_fhir(OUT / "demo-hospital" / "FHIR_Formulary_Bundle.json")
    print("sample corpus written to", OUT)


if __name__ == "__main__":
    main()
